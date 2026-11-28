import html
import json
import os
import re
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
import streamlit as st
from bs4 import BeautifulSoup
from dotenv import load_dotenv

# Ensure project root is on sys.path for reliable imports
ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.generator.rag_pipeline import BharatBankRAGPipeline

load_dotenv()

DOCS_DIR = "data/rbi_docs"
FEEDBACK_LOG = "data/feedback.jsonl"
SYNC_URL = "https://www.rbi.org.in/Scripts/BS_ViewMasterDirections.aspx"
SYNC_TTL_SECONDS = 6 * 3600  # Re-check RBI site at most every 6 hours

# Subtle dark architectural background image (gracefully falls back to CSS obsidian mesh if offline)
BG_IMAGE_DARK = "https://images.unsplash.com/photo-1486406146926-c627a92ad1ab?auto=format&fit=crop&w=2000&q=80"
BG_IMAGE_LIGHT = "https://images.unsplash.com/photo-1513694203232-719a280e022f?auto=format&fit=crop&w=2000&q=80"

st.set_page_config(
    page_title="BharatBank RAG · RBI Regulatory Vault",
    page_icon="🏛️",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ───────────────────────── Theme (Obsidian, Sovereign Gold & Copper — Zero Blue) ─────────────────────────
THEMES = {
    "dark": dict(
        bg="#070708",
        bg2="#0D0D10",
        panel="rgba(18, 18, 22, 0.76)",
        panel2="rgba(30, 28, 32, 0.92)",
        line="rgba(212, 175, 55, 0.20)",
        line_hover="rgba(212, 175, 55, 0.65)",
        text="#F7F4EE",
        muted="#A39E93",
        ac="#D4AF37",        # Brushed Sovereign Gold
        ac2="#E8985E",       # Warm Copper
        ok="#D4AF37",
        bad="#E06C75",
        glow="rgba(212, 175, 55, 0.16)",
        glow2="rgba(232, 152, 94, 0.12)",
        on="#0A0907",
        shadow="0 14px 40px rgba(0, 0, 0, 0.55)",
        overlay="rgba(7, 7, 8, 0.86)",
        bg_img=BG_IMAGE_DARK,
    ),
    "light": dict(
        bg="#FAF8F4",
        bg2="#F2EEE6",
        panel="rgba(255, 253, 249, 0.88)",
        panel2="#EDE7DC",
        line="rgba(154, 107, 22, 0.22)",
        line_hover="rgba(154, 107, 22, 0.65)",
        text="#171512",
        muted="#635B4E",
        ac="#9A6B16",        # Deep Antique Bronze
        ac2="#B85D19",       # Burnished Copper
        ok="#8A6214",
        bad="#B42318",
        glow="rgba(154, 107, 22, 0.12)",
        glow2="rgba(184, 93, 25, 0.08)",
        on="#FFFFFF",
        shadow="0 10px 28px rgba(23, 21, 18, 0.07)",
        overlay="rgba(250, 248, 244, 0.90)",
        bg_img=BG_IMAGE_LIGHT,
    ),
}

BASE_CSS = """
@import url('https://fonts.googleapis.com/css2?family=Cormorant+Garamond:wght@600;700&family=Plus+Jakarta+Sans:wght@400;500;600;700&display=swap');

html, body, [class*="css"], .stApp {
  font-family:'Plus Jakarta Sans',sans-serif;
  color:var(--text);
}
h1,h2,h3,h4 {
  font-family:'Cormorant Garamond',serif !important;
  letter-spacing:-.01em;
  color:var(--text);
}

/* Layered Architectural Background + Ambient Gold Glow + Subtle Grid */
.stApp {
  background-color: var(--bg);
  background-image:
    radial-gradient(700px 420px at 85% -5%, var(--glow), transparent 65%),
    radial-gradient(520px 340px at 8% 15%, var(--glow2), transparent 60%),
    linear-gradient(var(--overlay), var(--overlay)),
    url("BG_IMG_PLACEHOLDER");
  background-size: cover;
  background-position: center;
  background-attachment: fixed;
}

.stApp p, .stApp li, .stApp label, .stApp span { color:inherit; }
#MainMenu, footer, [data-testid="stToolbar"], [data-testid="stDecoration"] { display:none !important; }
header[data-testid="stHeader"] { background:transparent; }
.block-container { max-width:1060px; padding-top:1.1rem; padding-bottom:7rem; }

/* Sidebar */
[data-testid="stSidebar"] {
  background: var(--bg2);
  border-right: 1px solid var(--line);
  backdrop-filter: blur(20px);
}
.brand { display:flex; gap:12px; align-items:center; margin-bottom:.9rem; }
.logo {
  width:42px; height:42px; border-radius:12px; display:grid; place-items:center; font-size:1.25rem;
  background:linear-gradient(135deg, var(--ac), var(--ac2));
  color:var(--on);
  box-shadow:0 6px 20px var(--glow);
}
.brand b { font-family:'Cormorant Garamond',serif; font-size:1.35rem; display:block; line-height:1.05; letter-spacing:.01em; }
.brand small { color:var(--muted); font-size:.73rem; letter-spacing:.03em; }
.side-label {
  color:var(--ac); font-size:.69rem; font-weight:700; text-transform:uppercase;
  letter-spacing:.11em; margin:1.2rem 0 .45rem;
}

/* Override Streamlit default accents (sliders, toggles) to Gold */
[data-testid="stSlider"] [role="slider"] { background-color:var(--ac) !important; border-color:var(--ac) !important; }
[data-testid="stSlider"] [data-baseweb="slider"] > div > div > div { background-color:var(--ac) !important; }

/* Top bar */
.topbar {
  display:flex; justify-content:space-between; align-items:center;
  margin-bottom:.75rem; gap:.8rem; flex-wrap:wrap;
}
.crumb { color:var(--muted); font-size:.82rem; font-weight:600; letter-spacing:.04em; text-transform:uppercase; }
.pill {
  display:inline-flex; align-items:center; gap:8px; font-size:.76rem; font-weight:600;
  padding:5px 14px; border-radius:999px; color:var(--ac);
  border:1px solid var(--line);
  background:var(--panel);
  backdrop-filter:blur(14px);
}
.pill i {
  width:7px; height:7px; border-radius:50%; background:var(--ac);
  box-shadow:0 0 10px var(--ac);
  animation: pulse 2.2s infinite ease-in-out;
}
.pill.warn { color:var(--ac2); border-color:color-mix(in srgb,var(--ac2) 45%,transparent); }
.pill.warn i { background:var(--ac2); box-shadow:0 0 10px var(--ac2); }

/* Hero Glass Banner */
.hero-card {
  position:relative; overflow:hidden;
  background:var(--panel);
  backdrop-filter:blur(18px);
  border:1px solid var(--line);
  border-radius:22px;
  padding:2rem 2.2rem 1.7rem;
  margin:.4rem 0 1.25rem;
  box-shadow:var(--shadow);
}
.hero-card::before {
  content:""; position:absolute; top:0; left:0; right:0; height:2px;
  background:linear-gradient(90deg, transparent, var(--ac), var(--ac2), transparent);
}
.hero-badge {
  display:inline-block; font-size:.7rem; font-weight:700; text-transform:uppercase;
  letter-spacing:.12em; color:var(--ac); margin-bottom:.65rem;
  padding:4px 11px; border-radius:999px;
  background:var(--glow); border:1px solid var(--line);
}
.hero-card h1 {
  font-size:clamp(2.2rem, 4.6vw, 3.35rem);
  line-height:1.05; margin:0 0 .7rem; max-width:20ch;
}
.hero-card p {
  color:var(--muted); max-width:60ch; margin:0 0 1.2rem; font-size:.98rem; line-height:1.65;
}
.chips { display:flex; flex-wrap:wrap; gap:8px; }
.chip {
  font-size:.76rem; font-weight:600; border:1px solid var(--line);
  background:var(--bg2); padding:5px 13px; border-radius:999px;
  transition:border-color .2s ease, transform .2s ease;
}
.chip:hover { border-color:var(--ac); transform:translateY(-1px); }

/* Metric cards with interactive hover lift */
.stats { display:grid; grid-template-columns:repeat(3,1fr); gap:14px; margin:0 0 1.3rem; }
.stat-card {
  background:var(--panel); backdrop-filter:blur(16px);
  border:1px solid var(--line); border-radius:16px; padding:1.1rem 1.3rem;
  box-shadow:var(--shadow);
  transition:transform .2s ease, border-color .2s ease, box-shadow .2s ease;
}
.stat-card:hover {
  transform:translateY(-3px);
  border-color:var(--line_hover);
  box-shadow:0 12px 32px var(--glow);
}
.stat-card b { font-family:'Cormorant Garamond',serif; font-size:2.1rem; display:block; line-height:1.05; color:var(--ac); }
.stat-card span { color:var(--muted); font-size:.8rem; font-weight:500; }

.stat-grid { display:grid; grid-template-columns:1fr 1fr; gap:8px; }
.stat { border:1px solid var(--line); border-radius:12px; padding:10px 12px; background:var(--panel); }
.stat b { display:block; font-family:'Cormorant Garamond',serif; font-size:1.45rem; color:var(--ac); }
.stat span { font-size:.72rem; color:var(--muted); }

/* Library & section headers */
.doc { display:flex; gap:10px; align-items:center; padding:.5rem 0; font-size:.84rem; word-break:break-all; }
.tag {
  flex:none; font-size:.66rem; font-weight:700; border-radius:6px;
  padding:2px 8px; background:var(--glow); color:var(--ac);
  border:1px solid var(--line);
}
.section-title { font-family:'Cormorant Garamond',serif; font-size:1.45rem; margin:1.1rem 0 .1rem; }
.section-sub { color:var(--muted); font-size:.85rem; margin-bottom:.75rem; }

/* Buttons */
.stButton > button, .stDownloadButton > button, .stLinkButton > a {
  width:100%; text-align:left; justify-content:flex-start;
  background:var(--panel); color:var(--text); backdrop-filter:blur(14px);
  border:1px solid var(--line); border-radius:13px; padding:.68rem .95rem;
  font-size:.85rem; font-weight:600;
  transition:border-color .18s ease, background .18s ease, transform .16s ease, box-shadow .18s ease;
}
.stButton > button:hover, .stDownloadButton > button:hover, .stLinkButton > a:hover {
  border-color:var(--line_hover); background:var(--panel2); color:var(--text);
  transform:translateY(-2px); box-shadow:0 6px 20px var(--glow);
}
.stButton > button:focus-visible { outline:2px solid var(--ac); outline-offset:2px; }
.stButton > button[kind="primary"] {
  background:linear-gradient(135deg, var(--ac), var(--ac2));
  color:var(--on); border:none; font-weight:700;
}
.stButton > button[kind="primary"]:hover { filter:brightness(1.07); color:var(--on); }
.stButton > button p, .stLinkButton > a p { color:inherit; }

/* Tabs */
.stTabs [data-baseweb="tab-list"] { gap:8px; border-bottom:1px solid var(--line); }
.stTabs [data-baseweb="tab"] { color:var(--muted); padding:9px 15px; font-weight:600; }
.stTabs [aria-selected="true"] { color:var(--ac) !important; }
.stTabs [data-baseweb="tab-highlight"] { background:var(--ac) !important; }

/* Chat messages */
[data-testid="stChatMessage"] {
  background:var(--panel); backdrop-filter:blur(18px);
  border:1px solid var(--line); border-radius:18px;
  padding:1.1rem 1.35rem; margin-bottom:.9rem; box-shadow:var(--shadow);
}
[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) {
  background:linear-gradient(135deg, var(--ac), var(--ac2));
  border-color:transparent;
}
[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) * {
  color:var(--on) !important; font-weight:600;
}
[data-testid="stChatMessage"] p, [data-testid="stChatMessage"] li { line-height:1.72; }

.meta-bar {
  display:flex; align-items:center; gap:10px; flex-wrap:wrap;
  color:var(--muted); font-size:.74rem; margin:.7rem 0 .45rem;
}
.meta-pill {
  background:var(--bg2); border:1px solid var(--line);
  padding:3px 10px; border-radius:999px; font-weight:600; color:var(--ac);
}
.notice {
  border:1px solid color-mix(in srgb,var(--ac2) 45%,transparent);
  background:color-mix(in srgb,var(--ac2) 10%,transparent);
  border-radius:10px; padding:.55rem .85rem; font-size:.8rem; margin:.6rem 0;
}

/* Inputs & expanders */
[data-testid="stChatInput"] {
  border:1px solid var(--line); border-radius:18px;
  background:var(--panel); backdrop-filter:blur(18px);
}
[data-testid="stChatInput"]:focus-within {
  border-color:var(--ac); box-shadow:0 0 0 3px var(--glow);
}
[data-testid="stChatInput"] textarea { color:var(--text); }
[data-testid="stBottom"] > div { background:transparent; }
[data-testid="stExpander"] {
  border:1px solid var(--line); border-radius:13px; background:var(--bg2);
}
[data-baseweb="select"] > div, [data-baseweb="input"] {
  background:var(--panel); border-color:var(--line);
}

.disclaimer {
  color:var(--muted); font-size:.74rem; text-align:center;
  border-top:1px solid var(--line); margin-top:1.6rem; padding-top:.9rem;
}

@media (max-width:760px) { .stats { grid-template-columns:1fr; } }
@keyframes pulse {
  0%, 100% { opacity:1; transform:scale(1); }
  50% { opacity:.45; transform:scale(.85); }
}
@media (prefers-reduced-motion: no-preference) {
  .hero-card { animation:rise .55s ease both; }
  @keyframes rise { from { opacity:0; transform:translateY(10px); } }
}
"""


def inject_theme(mode: str):
    t = THEMES[mode]
    root = ":root{" + "".join(f"--{k}:{v};" for k, v in t.items() if k != "bg_img") + "}"
    css = BASE_CSS.replace("BG_IMG_PLACEHOLDER", t["bg_img"])
    st.markdown(f"<style>{root}{css}</style>", unsafe_allow_html=True)


st.session_state.setdefault("theme", "dark")
inject_theme(st.session_state.theme)

esc = html.escape

# ───────────────────────── RBI sync ─────────────────────────
def list_local_pdfs(save_dir: str = DOCS_DIR):
    if not os.path.isdir(save_dir):
        return []
    return sorted(f for f in os.listdir(save_dir) if f.lower().endswith(".pdf"))


def safe_name(name: str, i: int) -> str:
    name = re.sub(r"[^A-Za-z0-9._-]", "_", name)
    return name if name.lower().endswith(".pdf") else f"rbi_document_{i}.pdf"


def sync_rbi_pdfs(target_url: str, save_dir: str = DOCS_DIR, limit: int = 10) -> dict:
    """Download new PDFs linked from the RBI page. Never deletes existing files."""
    os.makedirs(save_dir, exist_ok=True)
    headers = {"User-Agent": "Mozilla/5.0"}
    try:
        resp = requests.get(target_url, headers=headers, timeout=15)
        resp.raise_for_status()
    except Exception as e:
        return {"new": 0, "found": 0, "error": f"Could not reach the RBI site ({type(e).__name__})."}

    soup = BeautifulSoup(resp.text, "html.parser")
    links = []
    for a in soup.find_all("a", href=True):
        if ".pdf" in a["href"].lower():
            url = urljoin(target_url, a["href"])
            if url not in links:
                links.append(url)

    existing, new = set(list_local_pdfs(save_dir)), 0
    for i, url in enumerate(links[:limit], 1):
        name = safe_name(os.path.basename(urlparse(url).path), i)
        if name in existing:
            continue
        try:
            r = requests.get(url, headers=headers, timeout=25)
            if r.status_code == 200 and r.content[:4] == b"%PDF":
                fd, tmp = tempfile.mkstemp(dir=save_dir, suffix=".part")
                with os.fdopen(fd, "wb") as fh:
                    fh.write(r.content)
                os.replace(tmp, os.path.join(save_dir, name))
                new += 1
        except Exception:
            continue
    return {"new": new, "found": len(links), "error": None if links else "No PDF links found on the RBI page."}


@st.cache_data(ttl=SYNC_TTL_SECONDS, show_spinner=False)
def cached_sync(_nonce: int):
    result = sync_rbi_pdfs(SYNC_URL)
    result["at"] = datetime.now()
    return result


if "sync_nonce" not in st.session_state:
    st.session_state.sync_nonce = 0
    st.session_state.sync_toasted = False

with st.spinner("Checking the RBI site for new circulars…"):
    sync = cached_sync(st.session_state.sync_nonce)

if not st.session_state.sync_toasted:
    st.session_state.sync_toasted = True
    if sync["error"]:
        st.toast(f"{sync['error']} Using documents already on disk.", icon="⚠️")
    elif sync["new"]:
        st.toast(f"Downloaded {sync['new']} new RBI documents", icon="📂")
    else:
        st.toast("All caught up — no new RBI circulars found.", icon="✨")

# ───────────────────────── Content ─────────────────────────
TOPICS = {
    "KYC & AML": [
        "What are the RBI KYC requirements for opening a savings account?",
        "How often should banks perform periodic KYC updation?",
        "What is Video-based Customer Identification (V-CIP)?",
        "What are the rules for reporting suspicious transactions?",
    ],
    "Loans & Credit": [
        "What are the RBI guidelines on digital lending?",
        "What is the Key Fact Statement (KFS) for loans?",
        "What are the norms for prepayment charges on floating rate loans?",
        "What are the priority sector lending targets?",
    ],
    "Asset Quality": [
        "How does RBI classify an account as an NPA?",
        "What are the provisioning norms for substandard assets?",
        "What is the framework for resolving stressed assets?",
        "What are the rules on wilful defaulters?",
    ],
    "Payments & Digital": [
        "What are the RBI rules on UPI transaction limits?",
        "What is the framework for customer liability in unauthorised transactions?",
        "What are the guidelines on card tokenisation?",
        "What are the cyber security requirements for banks?",
    ],
    "Customer Rights": [
        "How do I file a complaint under the RBI Integrated Ombudsman Scheme?",
        "What is the timeline for banks to resolve a complaint?",
        "What are the minimum balance and service charge rules?",
        "What are the rules on compensation for failed ATM transactions?",
    ],
}

FOLLOW_UPS = ["Explain this in simple terms", "Give me a practical example", "What are the exceptions?"]
STYLES = {
    "Standard": "",
    "Concise": " Answer concisely in at most 5 bullet points.",
    "Detailed": " Give a detailed, well-structured answer with clear section headings.",
    "Plain English": " Explain in simple language for someone with no banking background.",
}

# ───────────────────────── Pipeline ─────────────────────────
@st.cache_resource(show_spinner=False)
def load_rag_pipeline():
    return BharatBankRAGPipeline()


try:
    with st.spinner("Loading the RBI knowledge base…"):
        rag_engine = load_rag_pipeline()
except Exception as e:
    st.error(f"The knowledge base failed to load: {e}")
    st.info("Check that the vector store exists and GEMINI_API_KEY is set, then reload.")
    st.stop()

# ───────────────────────── State & helpers ─────────────────────────
st.session_state.setdefault("messages", [])
st.session_state.setdefault("pending", None)


def ask(text: str, regen: bool = False):
    st.session_state.pending = {"text": text, "regen": regen}


def normalize(resp):
    if isinstance(resp, dict):
        answer = resp.get("answer") or resp.get("response") or resp.get("result") or str(resp)
        sources = resp.get("sources") or resp.get("source_documents") or []
        return answer, sources
    return str(resp), []


def strip_inline_sources(text: str) -> str:
    """Ensure no raw [Source X: ...PDF] tags ever appear inside the answer text."""
    text = re.sub(r"\s*\[Source\s*\d+[^\]]*\]", "", text, flags=re.IGNORECASE)
    text = re.sub(r",\s*,+", ",", text)
    return text.strip()


def clean_source(s) -> str:
    s = str(s)
    return s.split("File:")[-1].strip(") ").strip() if "File:" in s else s


def unique_sources(sources):
    seen, out = set(), []
    for s in sources:
        c = clean_source(s)
        if c not in seen:
            seen.add(c)
            out.append(c)
    return out


def match_local_pdf(source_label: str, local_files: list[str]) -> str | None:
    """Return matching local PDF filename if the cited source exists on disk."""
    label_low = source_label.lower()
    for f in local_files:
        if f.lower() in label_low:
            return f
    return None


def export_markdown() -> str:
    lines = ["# BharatBank RAG · Chat export", f"_Exported {datetime.now():%d %b %Y, %H:%M}_", ""]
    for m in st.session_state.messages:
        who = "You" if m["role"] == "user" else "BharatBank RAG"
        lines += [f"### {who} ({m.get('ts', '')})", m["content"]]
        if m.get("sources"):
            lines += ["", "**Sources:** " + "; ".join(unique_sources(m["sources"]))]
        lines.append("")
    lines.append("---\n*AI-generated. Verify against original RBI circulars before acting.*")
    return "\n".join(lines)


def regenerate():
    msgs = st.session_state.messages
    if msgs and msgs[-1]["role"] == "assistant":
        msgs.pop()
        if msgs:
            ask(msgs[-1]["content"], regen=True)


def reset_chat():
    st.session_state.messages = []
    st.session_state.pending = None


def log_feedback(idx: int, value: int):
    msgs = st.session_state.messages
    if idx >= len(msgs):
        return
    try:
        os.makedirs(os.path.dirname(FEEDBACK_LOG), exist_ok=True)
        with open(FEEDBACK_LOG, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({
                "at": datetime.now().isoformat(timespec="seconds"),
                "question": msgs[idx - 1]["content"] if idx else "",
                "answer": msgs[idx]["content"],
                "sources": unique_sources(msgs[idx].get("sources", [])),
                "rating": "up" if value == 1 else "down",
            }, ensure_ascii=False) + "\n")
    except OSError:
        pass


def short(text: str, n: int = 36) -> str:
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"

# ───────────────────────── Sidebar ─────────────────────────
with st.sidebar:
    st.markdown(
        '<div class="brand"><div class="logo">🏛️</div><div><b>BharatBank RAG</b><small>RBI Regulatory Vault</small></div></div>',
        unsafe_allow_html=True,
    )
    st.button("＋  New session", type="primary", use_container_width=True, on_click=reset_chat)

    msgs = st.session_state.messages
    user_qs = [m["content"] for m in msgs if m["role"] == "user"]
    if user_qs:
        st.markdown('<div class="side-label">Recent queries</div>', unsafe_allow_html=True)
        for i, q in enumerate(reversed(user_qs[-4:])):
            st.button("✦  " + short(q), key=f"recent_{i}", on_click=ask, args=(q,), use_container_width=True)

    st.markdown('<div class="side-label">Engine settings</div>', unsafe_allow_html=True)
    top_k = st.slider("Documents to search", 1, 10, 4)
    style = st.selectbox("Answer style", list(STYLES))
    light = st.toggle("Alabaster light mode", value=st.session_state.theme == "light")
    new_theme = "light" if light else "dark"
    if new_theme != st.session_state.theme:
        st.session_state.theme = new_theme
        st.rerun()

    times = [m["elapsed"] for m in msgs if m.get("elapsed")]
    avg_t = f"{sum(times) / len(times):.1f}s" if times else "–"
    st.markdown('<div class="side-label">Session metrics</div>', unsafe_allow_html=True)
    st.markdown(
        f'<div class="stat-grid"><div class="stat"><b>{len(user_qs)}</b><span>Queries</span></div>'
        f'<div class="stat"><b>{avg_t}</b><span>Avg speed</span></div></div>',
        unsafe_allow_html=True,
    )

    st.markdown('<div class="side-label">Actions</div>', unsafe_allow_html=True)
    st.download_button(
        "⬇  Export transcript (.md)", data=export_markdown(),
        file_name=f"bharatbank_chat_{datetime.now():%Y%m%d_%H%M}.md", mime="text/markdown",
        disabled=not msgs, use_container_width=True,
    )
    if st.button("🔄  Check for new circulars", use_container_width=True):
        st.session_state.sync_nonce += 1
        st.session_state.sync_toasted = False
        st.rerun()

    with st.expander("🔗  Official RBI portals"):
        st.link_button("RBI Notifications Portal", "https://www.rbi.org.in/Scripts/NotificationUser.aspx", use_container_width=True)
        st.link_button("RBI Master Directions", SYNC_URL, use_container_width=True)
        st.link_button("RBI Ombudsman Scheme", "https://cms.rbi.org.in/", use_container_width=True)

    st.markdown(
        '<div class="disclaimer">Informational guidance only. Verify legal provisions on the RBI portals.</div>',
        unsafe_allow_html=True,
    )

# ───────────────────────── Top bar ─────────────────────────
local_pdfs = list_local_pdfs()
if sync["error"] and local_pdfs:
    status = f'<span class="pill warn"><i></i>Offline Vault · {len(local_pdfs)} saved circulars</span>'
elif sync["error"]:
    status = '<span class="pill warn"><i></i>No documents yet</span>'
else:
    status = f'<span class="pill"><i></i>Live Vault · {len(local_pdfs)} circulars · synced {sync["at"]:%H:%M}</span>'

in_chat = bool(st.session_state.messages or st.session_state.pending)
st.markdown(
    f'<div class="topbar"><span class="crumb">BharatBank{" / Active Session" if in_chat else " / Regulatory Vault"}</span>{status}</div>',
    unsafe_allow_html=True,
)

tab_chat, tab_lib = st.tabs(["✦  Assistant", f"📚  Document Vault ({len(local_pdfs)})"])

# ───────────────────────── Library tab ─────────────────────────
with tab_lib:
    total_mb = sum(os.path.getsize(os.path.join(DOCS_DIR, f)) for f in local_pdfs) / (1024 * 1024) if local_pdfs else 0.0
    st.markdown(
        f'<div class="stats"><div class="stat-card"><b>{len(local_pdfs)}</b><span>Indexed PDFs</span></div>'
        f'<div class="stat-card"><b>{total_mb:.1f} MB</b><span>Total vault size</span></div>'
        f'<div class="stat-card"><b>{sync["at"]:%H:%M}</b><span>Last RBI portal sync</span></div></div>',
        unsafe_allow_html=True,
    )
    st.markdown('<div class="section-title">Synced RBI circulars</div>', unsafe_allow_html=True)
    st.markdown('<div class="section-sub">Filter, download, or ask the assistant directly about any circular below.</div>', unsafe_allow_html=True)
    needle = st.text_input("Filter documents", placeholder="Search by file name…", label_visibility="collapsed")
    shown = [f for f in local_pdfs if needle.lower() in f.lower()]
    if not shown:
        st.info("No documents match. Use “Check for new circulars” in the sidebar to fetch the latest.")
    for f in shown:
        path = os.path.join(DOCS_DIR, f)
        c1, c2, c3, c4 = st.columns([5.2, 1.1, 1.5, 1.5])
        c1.markdown(f'<div class="doc"><span class="tag">PDF</span><span>{esc(f)}</span></div>', unsafe_allow_html=True)
        c2.caption(f"{os.path.getsize(path) / 1024:,.0f} KB")
        c3.button(
            "✦ Ask AI",
            key=f"ask_pdf_{f}",
            on_click=ask,
            args=(f"Summarize the key regulatory guidelines and compliance rules in {f}.",),
        )
        with open(path, "rb") as fh:
            c4.download_button("⬇ PDF", fh.read(), file_name=f, mime="application/pdf", key=f"dl_{f}")

# ───────────────────────── Chat tab ─────────────────────────
with tab_chat:
    if not in_chat:
        st.markdown(
            """
<div class="hero-card">
  <span class="hero-badge">✦ Hybrid Qdrant + BM25 · Grounded RBI Intelligence</span>
  <h1>Every RBI circular, answered in plain words.</h1>
  <p>Query Reserve Bank of India Master Directions with zero hallucinations. Every response is strictly grounded in synced regulatory circulars with one-click source verification.</p>
  <div class="chips">
    <span class="chip">📜 Master Directions</span>
    <span class="chip">🪪 KYC &amp; AML</span>
    <span class="chip">💳 Digital Lending</span>
    <span class="chip">📊 Asset Quality</span>
    <span class="chip">🛡️ Ombudsman</span>
  </div>
</div>""",
            unsafe_allow_html=True,
        )
        st.markdown(
            f'<div class="stats"><div class="stat-card"><b>{len(local_pdfs)}</b><span>Circulars in vault</span></div>'
            f'<div class="stat-card"><b>{sum(len(v) for v in TOPICS.values())}</b><span>Curated prompts</span></div>'
            f'<div class="stat-card"><b>{top_k}</b><span>Chunks per query</span></div></div>',
            unsafe_allow_html=True,
        )
        st.markdown('<div class="section-title">Explore regulatory topics</div>', unsafe_allow_html=True)
        st.markdown('<div class="section-sub">Select a starter prompt below, or type your own compliance question in the bar.</div>', unsafe_allow_html=True)
        sub = st.tabs(list(TOPICS))
        for tab, (name, questions) in zip(sub, TOPICS.items()):
            with tab:
                cols = st.columns(2)
                for i, q in enumerate(questions):
                    with cols[i % 2]:
                        st.button("↗  " + q, key=f"topic_{name}_{i}", on_click=ask, args=(q,))

    last_idx = len(st.session_state.messages) - 1
    for idx, m in enumerate(st.session_state.messages):
        with st.chat_message(m["role"], avatar="🧑‍💼" if m["role"] == "user" else "🏛️"):
            display_text = strip_inline_sources(m["content"]) if m["role"] == "assistant" else m["content"]
            st.markdown(display_text)
            if m["role"] != "assistant":
                continue

            srcs = unique_sources(m.get("sources", []))

            st.markdown(
                f'<div class="meta-bar"><span class="meta-pill">⏱ {m.get("elapsed", 0):.1f}s</span>'
                f'<span class="meta-pill">📚 {len(srcs)} sources</span>'
                f'<span>{esc(m.get("ts", ""))}</span></div>',
                unsafe_allow_html=True,
            )

            if srcs:
                with st.expander(f"📄  View Sources & Citations ({len(srcs)})", expanded=False):
                    for n, s in enumerate(srcs, 1):
                        st.markdown(f"**[{n}]** `{s}`")
                        matched = match_local_pdf(s, local_pdfs)
                        if matched:
                            pdf_path = os.path.join(DOCS_DIR, matched)
                            with open(pdf_path, "rb") as fh:
                                st.download_button(
                                    f"⬇  Download {matched}",
                                    fh.read(),
                                    file_name=matched,
                                    mime="application/pdf",
                                    key=f"cite_dl_{idx}_{n}",
                                )
                    st.caption(f"Verify directly on the [RBI Master Directions portal]({SYNC_URL}).")
            else:
                st.markdown(
                    '<div class="notice">No source documents were returned for this answer. Verify on the RBI portal.</div>',
                    unsafe_allow_html=True,
                )

            c1, c2, _ = st.columns([1, 1.4, 4])
            with c1:
                if hasattr(st, "feedback"):
                    fb = st.feedback("thumbs", key=f"fb_{idx}")
                    if fb is not None and st.session_state.get(f"fb_logged_{idx}") != fb:
                        st.session_state[f"fb_logged_{idx}"] = fb
                        log_feedback(idx, fb)
            with c2:
                if idx == last_idx:
                    st.button("↻  Regenerate", key=f"regen_{idx}", on_click=regenerate)
            if idx == last_idx:
                for col, f in zip(st.columns(len(FOLLOW_UPS)), FOLLOW_UPS):
                    with col:
                        st.button(f, key=f"fu_{idx}_{f}", on_click=ask, args=(f,))

# ───────────────────────── Chat input & execution ─────────────────────────
typed = st.chat_input("Ask about KYC rules, Capital Adequacy, Operational Risk, Primary Dealers…")
if typed:
    ask(typed.strip())

pending = st.session_state.pending
if pending:
    st.session_state.pending = None
    prompt = pending["text"]
    stamp = f"{datetime.now():%d %b, %H:%M}"

    if pending["regen"]:
        history = st.session_state.messages[:-1][-4:]
    else:
        history = st.session_state.messages[-4:]
        st.session_state.messages.append({"role": "user", "content": prompt, "ts": stamp})

    with tab_chat:
        if not pending["regen"]:
            with st.chat_message("user", avatar="🧑‍💼"):
                st.markdown(prompt)
        with st.chat_message("assistant", avatar="🏛️"):
            try:
                start = time.time()
                with st.status("Analyzing RBI Master Directions…", expanded=True) as status_box:
                    st.write(f"🔍 Searching top {top_k} regulatory chunks (Hybrid Qdrant + BM25)…")
                    history_text = "\n".join(f"{h['role'].upper()}: {h['content']}" for h in history)
                    payload = (
                        f"Recent Conversation History:\n{history_text}\n\n"
                        f"Current User Request: {prompt}{STYLES[style]}"
                    )
                    st.write("🧠 Synthesizing citation-backed compliance answer…")
                    raw = rag_engine.generate_answer(payload, top_k=top_k)
                    status_box.update(label="Answer ready", state="complete", expanded=False)

                answer, sources = normalize(raw)
                st.session_state.messages.append({
                    "role": "assistant", "content": strip_inline_sources(answer), "sources": sources,
                    "elapsed": time.time() - start, "ts": f"{datetime.now():%d %b, %H:%M}",
                })
                st.rerun()
            except Exception as e:
                st.error(f"Could not generate an answer: {e}")
                st.button("↻  Try again", key="retry", on_click=ask, args=(prompt, True))

if not st.session_state.messages:
    st.markdown(
        '<div class="disclaimer">BharatBank RAG is a research tool. Verify AI-generated answers against the original RBI circulars.</div>',
        unsafe_allow_html=True,
    )