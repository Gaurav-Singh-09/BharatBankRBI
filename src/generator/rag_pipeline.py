import os
import re
import sys
import time
from pathlib import Path
from google import genai
from dotenv import load_dotenv

# Ensure the project root directory is in sys.path so 'src' imports resolve cleanly
ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.retrieval.hybrid_retriever import RBIHybridRetriever

load_dotenv()


class BharatBankRAGPipeline:
    def __init__(self):
        print("Initializing BharatBank RAG Hybrid Retriever...")
        self.retriever = RBIHybridRetriever()

        print("Configuring Google GenAI Client...")
        api_key = os.getenv("GEMINI_API_KEY")
        if not api_key:
            raise ValueError("GEMINI_API_KEY not found in environment variables or .env file.")

        self.client = genai.Client(api_key=api_key)

        # Cascading fallback list of active Gemini models (tried in order)
        self.fallback_models = [
            "gemini-4-hydrogen",      # 1st choice: Fast, grounded, low hallucination
            "gemini-3.8-flash",       # 2nd choice: Reliable general enterprise model
            "gemini-3.5-flash-lite",  # 3rd choice: High-throughput, ultra-fast fallback
            "gemini-3.6-flash"        # 4th choice: Balanced backup
        ]

    def _clean_response_text(self, text: str) -> str:
        """Removes any accidental inline [Source ...] tags or raw PDF hash citations."""
        # Strip patterns like [Source 1: 29MD8B47...PDF, Page 66]
        text = re.sub(r"\s*\[Source\s*\d+[^\]]*\]", "", text, flags=re.IGNORECASE)
        # Strip stray empty brackets or leftover double commas/spaces before punctuation
        text = re.sub(r",\s*,+", ",", text)
        text = re.sub(r"\s+([.,;:])", r"\1", text)
        return text.strip()

    def generate_answer(self, user_query: str, top_k: int = 4) -> dict:
        """Retrieves relevant RBI chunks and cascades through fallback models to generate a clean answer."""

        actual_request = user_query
        if "Current User Request:" in user_query:
            actual_request = user_query.split("Current User Request:")[-1].strip()

        followup_phrases = [
            "Explain this in simple terms",
            "Give me a practical example",
            "What are the exceptions?",
            "I still didn't get it"
        ]
        is_followup = any(phrase.lower() in actual_request.lower() for phrase in followup_phrases)

        # Search using the previous user question from history if a follow-up button was clicked
        search_query = actual_request
        if is_followup and "USER:" in user_query:
            user_lines = [
                line.replace("USER:", "").strip()
                for line in user_query.splitlines()
                if line.startswith("USER:")
            ]
            if user_lines:
                search_query = user_lines[-1]

        print(f"\nSearching documents for query: '{search_query}'...")
        retrieved_chunks = self.retriever.hybrid_search(search_query, top_k=top_k)

        if not retrieved_chunks:
            retrieved_chunks = self.retriever.hybrid_search("RBI Master Directions KYC loans compliance", top_k=top_k)

        context_blocks = []
        source_citations = []

        for i, chunk in enumerate(retrieved_chunks, 1):
            file_name = chunk.get("file_name", "RBI Document")
            page_no = chunk.get("page_number", "1")
            doc_title = chunk.get("document_title", file_name)

            # Keep full citation metadata for the UI dropdown at the bottom
            citation_label = f"Source {i}: {doc_title} (File: {file_name}, Page: {page_no})"
            source_citations.append(citation_label)

            # Pass only clean document text to the LLM so it doesn't echo raw PDF filenames
            block = f"Document Excerpt {i}:\n{chunk['chunk_text']}\n"
            context_blocks.append(block)

        combined_context = "\n-----------------------------------\n".join(context_blocks)

        if is_followup or "simple" in actual_request.lower() or "example" in actual_request.lower():
            behavioral_instruction = (
                "CRITICAL INSTRUCTION: The user requested a simple explanation or practical example.\n"
                "- Break down the RBI regulations into clear, everyday plain English using short bullet points and practical examples.\n"
                "- STRICT RULE: Do NOT include inline citations, bracketed source tags, or raw .PDF filenames anywhere in your response."
            )
        else:
            behavioral_instruction = (
                "Your task is to provide a **clean, well-structured, and easy-to-read answer** to the user's question, drawing *only* from the provided RBI context below.\n"
                "- Use clear markdown headings, bold key terms, and concise bullet points.\n"
                "- If the provided excerpts do not contain information about the user's topic, state that clearly instead of listing unrelated circulars.\n"
                "- STRICT RULE: Do NOT include inline citations, bracketed source tags (such as [Source 1: ...]), or raw .PDF filenames anywhere in your answer. Sources are displayed separately in the UI dropdown."
            )

        prompt = f"""You are 'BharatBank RAG', an expert AI regulatory compliance officer specializing in Reserve Bank of India (RBI) circulars, master directions, and banking policies.

{behavioral_instruction}

---
CONTEXT EXCERPTS:
{combined_context}
---

{user_query}

ANSWER:
"""

        response_text = None
        last_error = ""

        # Try each model in the fallback list sequentially
        for idx, model_name in enumerate(self.fallback_models, 1):
            try:
                print(f"Attempt {idx}/{len(self.fallback_models)}: Generating answer using {model_name}...")
                response = self.client.models.generate_content(
                    model=model_name,
                    contents=prompt
                )
                if response and response.text:
                    response_text = self._clean_response_text(response.text)
                    print(f"Success with {model_name}!")
                    break
            except Exception as e:
                last_error = str(e)
                print(f"Model {model_name} failed ({last_error}). Switching to next fallback model...")
                time.sleep(0.5)

        if not response_text:
            print("All cloud models exhausted. Engaging Local RAG Fallback Mode...")
            response_text = f"""### 🛡️ BharatBank RAG (Secure Local Context Synthesis)

*Note: All live Gemini endpoints are temporarily busy ({last_error}). However, your **Hybrid Retrieval Engine successfully extracted the matching RBI regulatory records** below:*

#### **Core Regulatory Findings:**
"""
            for block in context_blocks[:2]:
                response_text += f"\n* {block}\n"

            response_text += "\n\n*Please click 'Regenerate' in a moment to view the full AI synthesis.*"

        return {
            "answer": response_text,
            "sources": source_citations
        }


if __name__ == "__main__":
    rag = BharatBankRAGPipeline()
    result = rag.generate_answer("What are the latest RBI guidelines regarding KYC?")
    print(result["answer"])