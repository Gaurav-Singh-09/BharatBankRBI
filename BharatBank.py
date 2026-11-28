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

st.set_page_config(
    page_title="BharatBank RAG · RBI Regulatory Assistant",
    page_icon="🏦",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ───────────────────────── Theme ─────────────────────────
THEMES = {
    "dark": dict(
        bg="#080B18", bg2="#0D1226", panel="rgba(19, 26, 56, 0.78)", panel2="#1A2247",
        line="#242E59", text="#EEF0FF", muted="#98A3D1", ac="#8B9BFF", ac2="#FFB454",
        ok="#5EEAD4", bad="#FF8A8A", glow="rgba(139,155,255,0.18)", glow2="rgba(255,180,84,0.10)",
        on="#080B18", shadow="0 8px 28px rgba(0,0,0,0.35)",
    ),
    "light": dict(
        bg="#F2F4FB", bg2="#E6EAF6", panel="rgba(255, 255, 255, 0.92)", panel2="#EAEEF8",
        line="#CDD4E6", text="#0B0F29", muted="#4A537A", ac="#3B4CE2", ac2="#C26100",
        ok="#0B6E61", bad="#B42318", glow="rgba(59,76,226,0.11)", glow2="rgba(194,97,0,0.08)",
        on="#FFFFFF", shadow="0 8px 24px rgba(11,15,41,0.06)",
    ),
}

BASE_CSS = """
@import url('https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,500;9..144,600&family=Manrope:wght@400;500;600;700&display=swap');

html, body, [class*="css"], .stApp { font-family:'Manrope',sans-serif; color:var(--text); }
h1,h2,h3,h4 { font-family:'Fraunces',serif !important; letter-spacing:-.015em; color:var(--text); }
.stApp {
  background:
    radial-gradient(750px 380px at 88% -6%, var(--glow), transparent 60%),
    radial-gradient(500px 320px at 10% 10%, var(--glow2), transparent 55%),
    var(--bg);
}
.stApp p, .stApp li, .stApp label, .stApp span { color:inherit; }
#MainMenu, footer, [data-testid="stToolbar"], [data-testid="stDecoration"] { display:none !important; }
header[data-testid="stHeader"] { background:transparent; }
.block-container { max-width:1040px; padding-top:1.1rem; padding-bottom:7rem; }

/* Sidebar */
[data-testid="stSidebar"] { background:var(--bg2); border-right:1px solid var(--line); }
.brand { display:flex; gap:11px; align-items:center; margin-bottom:.8rem; }
.logo {
  width:40px; height:40px; border-radius:12px; display:grid; place-items:center; font-size:1.25rem;
  background:linear-gradient(135deg,var(--ac),var(--ac2)); color:var(--on);
  box-shadow:0 4px 14px var(--glow);
}
.brand b { font-family:'Fraunces',serif; font-size:1.18rem; display:block; line-height:1.1; }
.brand small { color:var(--muted); font-size:.74rem; }
.side-label {
  color:var(--muted); font-size:.72rem; font-weight:700; text-transform:uppercase;
  letter-spacing:.06em; margin:1.15rem 0 .45rem;
}

/* Top bar */
.topbar {
  display:flex; justify-content:space-between; align-items:center;
  margin-bottom:.6rem; gap:.8rem; flex-wrap:wrap;
}
.crumb { color:var(--muted); font-size:.84rem; font-weight:500; }
.pill {
  display:inline-flex; align-items:center; gap:8px; font-size:.77rem; font-weight:600;
  padding:5px 13px; border-radius:999px; color:var(--ok);
  border:1px solid color-mix(in srgb,var(--ok) 35%,transparent);
  background:color-mix(in srgb,var(--ok) 9%,transparent);
  backdrop-filter:blur(10px);
}
.pill i { width:7px; height:7px; border-radius:50%; background:currentColor; box-shadow:0 0 8px currentColor; }
.pill.warn {
  color:var(--ac2);
  border-color:color-mix(in srgb,var(--ac2) 35%,transparent);
  background:color-mix(in srgb,var(--ac2) 9%,transparent);
}

/* Hero */
.hero { padding:1.2rem 0 .3rem; }
.hero h1 { font-size:clamp(2.1rem,4.4vw,3.05rem); line-height:1.08; margin:0 0 .65rem; max-width:19ch; }
.hero p { color:var(--muted); max-width:62ch; margin:0 0 1rem; font-size:1rem; line-height:1.6; }
.chips { display:flex; flex-wrap:wrap; gap:8px; }
.chip {
  font-size:.78rem; font-weight:600; border:1px solid var(--line);
  background:var(--panel); backdrop-filter:blur(10px);
  padding:5px 13px; border-radius:999px;
}

/* Metric cards */
.stats { display:grid; grid-template-columns:repeat(3,1fr); gap:12px; margin:1.15rem 0; }
.stat-card {
  background:var(--panel); backdrop-filter:blur(12px);
  border:1px solid var(--line); border-radius:16px; padding:1rem 1.2rem;
  box-shadow:var(--shadow);
}
.stat-card b { font-family:'Fraunces',serif; font-size:1.85rem; display:block; line-height:1.1; color:var(--text); }
.stat-card span { color:var(--muted); font-size:.8rem; }
.stat-grid { display:grid; grid-template-columns:1fr 1fr; gap:8px; }
.stat { border:1px solid var(--line); border-radius:12px; padding:10px 12px; background:var(--panel); }
.stat b { display:block; font-family:'Fraunces',serif; font-size:1.3rem; color:var(--ac); }
.stat span { font-size:.73rem; color:var(--muted); }

/* Library & section headers */
.doc { display:flex; gap:10px; align-items:center; padding:.5rem 0; font-size:.84rem; word-break:break-all; }
.tag {
  flex:none; font-size:.66rem; font-weight:700; border-radius:6px;
  padding:2px 7px; background:var(--glow); color:var(--ac); border:1px solid color-mix(in srgb,var(--ac) 30%,transparent);
}
.section-title { font-family:'Fraunces',serif; font-size:1.18rem; margin:1.15rem 0 .15rem; }
.section-sub { color:var(--muted); font-size:.86rem; margin-bottom:.65rem; }

/* Buttons */
.stButton > button, .stDownloadButton > button, .stLinkButton > a {
  width:100%; text-align:left; justify-content:flex-start;
  background:var(--panel); color:var(--text); backdrop-filter:blur(10px);
  border:1px solid var(--line); border-radius:12px; padding:.62rem .92rem;
  font-size:.86rem; font-weight:600;
  transition:border-color .16s ease, background .16s ease, transform .14s ease, box-shadow .16s ease;
}
.stButton > button:hover, .stDownloadButton > button:hover, .stLinkButton > a:hover {
  border-color:var(--ac); background:var(--panel2); color:var(--text);
  transform:translateY(-1px); box-shadow:0 4px 14px var(--glow);
}
.stButton > button:focus-visible { outline:2px solid var(--ac); outline-offset:2px; }
.stButton > button[kind="primary"] {
  background:linear-gradient(135deg, var(--ac), color-mix(in srgb, var(--ac) 82%, var(--ac2)));
  color:var(--on); border:none; font-weight:700;
}
.stButton > button[kind="primary"]:hover { filter:brightness(1.06); color:var(--on); }
.stButton > button p, .stLinkButton > a p { color:inherit; }

/* Tabs */
.stTabs [data-baseweb="tab-list"] { gap:6px; border-bottom:1px solid var(--line); }
.stTabs [data-baseweb="tab"] { color:var(--muted); padding:8px 14px; font-weight:600; }
.stTabs [aria-selected="true"] { color:var(--ac) !important; }
.stTabs [data-baseweb="tab-highlight"] { background:var(--ac); }

/* Chat messages */
[data-testid="stChatMessage"] {
  background:var(--panel); backdrop-filter:blur(12px);
  border:1px solid var(--line); border-radius:18px;
  padding:1.05rem 1.25rem; margin-bottom:.85rem; box-shadow:var(--shadow);
}
[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) {
  background:var(--ac); border-color:var(--ac);
}
[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) * {
  color:var(--on) !important; font-weight:600;
}
[data-testid="stChatMessage"] p, [data-testid="stChatMessage"] li { line-height:1.7; }

.meta-bar {
  display:flex; align-items:center; gap:10px; flex-wrap:wrap;
  color:var(--muted); font-size:.75rem; margin-top:.65rem;
}
.meta-pill {
  background:var(--bg2); border:1px solid var(--line);
  padding:2px 9px; border-radius:999px; font-weight:600;
}

/* Citation cards */
.cites { display:grid; grid-template-columns:repeat(auto-fill,minmax(230px,1fr)); gap:8px; margin:.85rem 0 .45rem; }
.cite {
  border:1px solid var(--line); border-left:3px solid var(--ac2);
  background:var(--bg2); border-radius:10px; padding:.52rem .78rem;
  font-size:.78rem; word-break:break-word;
}
.cite b { color:var(--ac2); margin-right:6px; }
.notice {
  border:1px solid color-mix(in srgb,var(--ac2) 40%,transparent);
  background:color-mix(in srgb,var(--ac2) 8%,transparent);
  border-radius:10px; padding:.55rem .85rem; font-size:.8rem; margin:.6rem 0;
}

/* Inputs & expanders */
[data-testid="stChatInput"] {
  border:1px solid var(--line); border-radius:18px;
  background:var(--panel); backdrop-filter:blur(12px);
}
[data-testid="stChatInput"]:focus-within { border-color:var(--ac); box-shadow:0 0 0 4px var(--glow); }
[data-testid="stChatInput"] textarea { color:var(--text); }
[data-testid="stBottom"] > div { background:transparent; }
[data-testid="stExpander"] { border:1px solid var(--line); border-radius:12px; background:var(--panel); }
[data-baseweb="select"] > div, [data-baseweb="input"] { background:var(--panel); border-color:var(--line); }

.disclaimer {
  color:var(--muted); font-size:.75rem; text-align:center;
  border-top:1px solid var(--line); margin-top:1.6rem; padding-top:.9rem;
}
@media (max-width:760px) { .stats { grid-template-columns:1fr; } }
@media (prefers-reduced-motion: no-preference) {
  .hero h1 { animation:rise .55s ease both; }
  @keyframes rise { from { opacity:0; transform:translateY(8px); } }
}
"""


def inject_theme(mode: str):
    root = ":root{" + "".join(f"--{k}:{v};" for k, v in THEMES[mode].items()) + "}"
    st.markdown(f"<style>{root}{BASE_CSS}</style>", unsafe_allow_html=True)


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


def short(text: str, n: int = 38) -> str:
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"

# ───────────────────────── Sidebar ─────────────────────────
with st.sidebar:
    st.markdown(
        '<div class="brand"><div class="logo">🏦</div><div><b>BharatBank RAG</b><small>RBI compliance assistant</small></div></div>',
        unsafe_allow_html=True,
    )
    st.button("＋  New chat", type="primary", use_container_width=True, on_click=reset_chat)

    msgs = st.session_state.messages
    user_qs = [m["content"] for m in msgs if m["role"] == "user"]
    if user_qs:
        st.markdown('<div class="side-label">Recent questions</div>', unsafe_allow_html=True)
        for i, q in enumerate(reversed(user_qs[-4:])):
            st.button("💬  " + short(q), key=f"recent_{i}", on_click=ask, args=(q,), use_container_width=True)

    st.markdown('<div class="side-label">Answer settings</div>', unsafe_allow_html=True)
    top_k = st.slider("Documents to search", 1, 10, 4)
    style = st.selectbox("Answer style", list(STYLES))
    light = st.toggle("Light theme", value=st.session_state.theme == "light")
    new_theme = "light" if light else "dark"
    if new_theme != st.session_state.theme:
        st.session_state.theme = new_theme
        st.rerun()

    times = [m["elapsed"] for m in msgs if m.get("elapsed")]
    avg_t = f"{sum(times) / len(times):.1f}s" if times else "–"
    st.markdown('<div class="side-label">Session metrics</div>', unsafe_allow_html=True)
    st.markdown(
        f'<div class="stat-grid"><div class="stat"><b>{len(user_qs)}</b><span>Questions</span></div>'
        f'<div class="stat"><b>{avg_t}</b><span>Avg speed</span></div></div>',
        unsafe_allow_html=True,
    )

    st.markdown('<div class="side-label">Actions</div>', unsafe_allow_html=True)
    st.download_button(
        "⬇  Export chat (.md)", data=export_markdown(),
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
    status = f'<span class="pill warn"><i></i>Offline · {len(local_pdfs)} saved documents</span>'
elif sync["error"]:
    status = '<span class="pill warn"><i></i>No documents yet</span>'
else:
    status = f'<span class="pill"><i></i>{len(local_pdfs)} documents · synced {sync["at"]:%H:%M}</span>'

in_chat = bool(st.session_state.messages or st.session_state.pending)
st.markdown(
    f'<div class="topbar"><span class="crumb">BharatBank{" / Active session" if in_chat else " / Workspace"}</span>{status}</div>',
    unsafe_allow_html=True,
)

tab_chat, tab_lib = st.tabs(["💬  Assistant", f"📚  Document library ({len(local_pdfs)})"])

# ───────────────────────── Library tab ─────────────────────────
with tab_lib:
    total_mb = sum(os.path.getsize(os.path.join(DOCS_DIR, f)) for f in local_pdfs) / (1024 * 1024) if local_pdfs else 0.0
    st.markdown(
        f'<div class="stats"><div class="stat-card"><b>{len(local_pdfs)}</b><span>Indexed PDFs</span></div>'
        f'<div class="stat-card"><b>{total_mb:.1f} MB</b><span>Total corpus size</span></div>'
        f'<div class="stat-card"><b>{sync["at"]:%H:%M}</b><span>Last RBI portal check</span></div></div>',
        unsafe_allow_html=True,
    )
    st.markdown('<div class="section-title">Synced RBI circulars</div>', unsafe_allow_html=True)
    st.markdown('<div class="section-sub">Filter and download local PDFs. Re-run ingestion to index newly fetched circulars.</div>', unsafe_allow_html=True)
    needle = st.text_input("Filter documents", placeholder="Search by file name…", label_visibility="collapsed")
    shown = [f for f in local_pdfs if needle.lower() in f.lower()]
    if not shown:
        st.info("No documents match. Use “Check for new circulars” in the sidebar to fetch the latest.")
    for f in shown:
        path = os.path.join(DOCS_DIR, f)
        c1, c2, c3 = st.columns([6, 1.3, 1.6])
        c1.markdown(f'<div class="doc"><span class="tag">PDF</span><span>{esc(f)}</span></div>', unsafe_allow_html=True)
        c2.caption(f"{os.path.getsize(path) / 1024:,.0f} KB")
        with open(path, "rb") as fh:
            c3.download_button("Download", fh.read(), file_name=f, mime="application/pdf", key=f"dl_{f}")

# ───────────────────────── Chat tab ─────────────────────────
with tab_chat:
    if not in_chat:
        st.markdown(
            """
<div class="hero">
<h1>Every RBI circular, answered in plain words.</h1>
<p>Ask any banking compliance question and get citation-backed answers drawn directly from Master Directions synced from the RBI portal.</p>
<div class="chips">
<span class="chip">📜 Master Directions</span><span class="chip">🪪 KYC &amp; AML</span><span class="chip">💳 Digital Lending</span>
<span class="chip">📊 Asset Quality</span><span class="chip">🛡️ Ombudsman</span>
</div>
</div>""",
            unsafe_allow_html=True,
        )
        st.markdown(
            f'<div class="stats"><div class="stat-card"><b>{len(local_pdfs)}</b><span>Documents on disk</span></div>'
            f'<div class="stat-card"><b>{sum(len(v) for v in TOPICS.values())}</b><span>Starter questions</span></div>'
            f'<div class="stat-card"><b>{top_k}</b><span>Chunks searched per query</span></div></div>',
            unsafe_allow_html=True,
        )
        st.markdown('<div class="section-title">Popular questions</div>', unsafe_allow_html=True)
        st.markdown('<div class="section-sub">Pick a category below, or type your own compliance question in the chat bar.</div>', unsafe_allow_html=True)
        sub = st.tabs(list(TOPICS))
        for tab, (name, questions) in zip(sub, TOPICS.items()):
            with tab:
                cols = st.columns(2)
                for i, q in enumerate(questions):
                    with cols[i % 2]:
                        st.button("↗  " + q, key=f"topic_{name}_{i}", on_click=ask, args=(q,))

    last_idx = len(st.session_state.messages) - 1
    for idx, m in enumerate(st.session_state.messages):
        with st.chat_message(m["role"], avatar="🧑‍💼" if m["role"] == "user" else "🏦"):
            st.markdown(m["content"])
            if m["role"] != "assistant":
                continue

            srcs = unique_sources(m.get("sources", []))
            if srcs:
                cards = "".join(f'<div class="cite"><b>[{n}]</b>{esc(s)}</div>' for n, s in enumerate(srcs, 1))
                st.markdown(f'<div class="cites">{cards}</div>', unsafe_allow_html=True)
                with st.expander(f"Where to verify ({len(srcs)} sources)"):
                    st.markdown(f"Cross-check on the [RBI Master Directions portal]({SYNC_URL}) or download the matched local PDFs below:")
                    for s_idx, s in enumerate(srcs):
                        matched = match_local_pdf(s, local_pdfs)
                        if matched:
                            pdf_path = os.path.join(DOCS_DIR, matched)
                            with open(pdf_path, "rb") as fh:
                                st.download_button(
                                    f"📄  Download {matched}",
                                    fh.read(),
                                    file_name=matched,
                                    mime="application/pdf",
                                    key=f"cite_dl_{idx}_{s_idx}",
                                )
            else:
                st.markdown(
                    '<div class="notice">No source documents were returned for this answer. Treat it with caution and verify on the RBI portal.</div>',
                    unsafe_allow_html=True,
                )

            st.markdown(
                f'<div class="meta-bar"><span class="meta-pill">⏱ {m.get("elapsed", 0):.1f}s</span>'
                f'<span class="meta-pill">📚 {len(srcs)} sources</span>'
                f'<span>{esc(m.get("ts", ""))}</span></div>',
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
typed = st.chat_input("Ask about KYC rules, NPAs, digital lending, UPI limits…")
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
        with st.chat_message("assistant", avatar="🏦"):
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
                    "role": "assistant", "content": answer, "sources": sources,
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