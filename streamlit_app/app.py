"""
Streamlit UI — Supabase 프로젝트 선택 후 OpenAI로 컨설팅 스크립트 생성.
실행: 프로젝트 루트에서  streamlit run streamlit_app/app.py
"""

from __future__ import annotations

import html
import os
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv
from openai import OpenAI
from supabase import create_client

from context_builder import build_code_context
from sync_local import sync_local_projects

SYSTEM_PROMPT = """당신은 코드베이스를 바탕으로 비기술 이해관계자에게 전달하기 좋은 컨설팅/발표용 스크립트를 작성하는 시니어 컨설턴트입니다.
반드시 아래 5개의 최상위 Markdown 제목을 순서대로 포함하고, 각 섹션에 충분한 불릿/문단을 작성하세요. 다른 최상위 제목을 추가하지 마세요.

# 프로젝트 개요

# 문제 정의

# 핵심 기능

# 기술 스택

# 기대 효과

한국어로 작성합니다. 코드 블록은 최소화하고 설명 중심으로 작성합니다."""

CHAT_SYSTEM_PROMPT = """당신은 컨설팅 스크립트 생성 대시보드의 AI 어시스턴트입니다.
사용자 질문에 한국어로 간결하고 정확하게 답변하세요.
제품 사용법, 코드/프로젝트 이해, 발표 포인트 정리에 도움이 되는 답변을 제공합니다."""


def _root() -> Path:
    return Path(__file__).resolve().parents[1]


def _load_env() -> None:
    load_dotenv(_root() / ".env")


def _dark_logo_path() -> Path:
    return _root() / "logo(2).png"


def _inject_theme_css() -> None:
    """다크 모드 고정 스타일."""
    st.markdown(
        """
        <style>
        [data-testid="stAppViewContainer"] {
            background: linear-gradient(180deg, #0f172a 0%, #020617 100%) !important;
            color-scheme: dark;
        }
        section[data-testid="stSidebar"] > div {
            background: rgba(15, 23, 42, 0.92) !important;
            border-right: 1px solid rgba(148, 163, 184, 0.15) !important;
            padding-top: 0.12rem !important;
        }
        section[data-testid="stSidebar"] {
            width: 18rem !important;
            min-width: 18rem !important;
            max-width: 18rem !important;
        }
        [data-testid="stSidebarCollapsedControl"] {
            left: 18rem !important;
        }
        [data-testid="stSidebarUserContent"] {
            padding-left: 0.7rem !important;
            padding-right: 0.7rem !important;
        }
        section[data-testid="stSidebar"],
        section[data-testid="stSidebar"] p,
        section[data-testid="stSidebar"] span,
        section[data-testid="stSidebar"] label,
        section[data-testid="stSidebar"] .stMarkdown,
        section[data-testid="stSidebar"] h1,
        section[data-testid="stSidebar"] h2,
        section[data-testid="stSidebar"] h3 {
            color: #e2e8f0 !important;
        }
        section[data-testid="stMain"],
        section[data-testid="stMain"] p,
        section[data-testid="stMain"] span,
        section[data-testid="stMain"] label,
        section[data-testid="stMain"] .stMarkdown,
        section[data-testid="stMain"] h1,
        section[data-testid="stMain"] h2,
        section[data-testid="stMain"] h3,
        section[data-testid="stMain"] h4,
        section[data-testid="stMain"] li {
            color: #e2e8f0 !important;
        }
        section[data-testid="stMain"] [data-testid="stCaptionContainer"] {
            color: #94a3b8 !important;
        }
        [data-testid="stHeader"] {
            background: transparent !important;
            color: #e2e8f0 !important;
        }
        div[data-testid="stToolbar"] {
            background: transparent !important;
        }
        section[data-testid="stSidebar"] [data-baseweb="select"] span,
        section[data-testid="stSidebar"] [data-baseweb="select"] div {
            color: #e2e8f0 !important;
        }
        section[data-testid="stSidebar"] [data-testid="stImage"] {
            margin-top: 0 !important;
            margin-bottom: 0.02rem !important;
        }
        section[data-testid="stSidebar"] [data-testid="stImage"] img {
            margin-top: 0 !important;
            margin-bottom: 0 !important;
        }
        section[data-testid="stSidebar"] [data-testid="stImage"] + div[data-testid="stVerticalBlock"] {
            margin-top: 0 !important;
            padding-top: 0 !important;
        }
        section[data-testid="stSidebar"] [data-testid="stButton"] button {
            font-size: 1.02rem !important;
            line-height: 1.25 !important;
            white-space: nowrap !important;
            word-break: keep-all !important;
            padding-top: 0.5rem !important;
            padding-bottom: 0.5rem !important;
        }
        /* 미리보기 마크다운 헤드라인 크기 축소 */
        section[data-testid="stMain"] [data-testid="stMarkdownContainer"] h1 {
            font-size: 2.1rem !important;
            line-height: 1.2 !important;
            margin: 0.7rem 0 0.55rem !important;
        }
        section[data-testid="stMain"] [data-testid="stMarkdownContainer"] h2 {
            font-size: 1.65rem !important;
            line-height: 1.25 !important;
            margin: 0.65rem 0 0.45rem !important;
        }
        section[data-testid="stMain"] [data-testid="stMarkdownContainer"] h3 {
            font-size: 1.35rem !important;
            line-height: 1.3 !important;
            margin: 0.55rem 0 0.4rem !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


@st.cache_resource
def supabase_client():
    _load_env()
    url = os.environ.get("SUPABASE_URL", "").strip()
    key = (
        os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
        or os.environ.get("SUPABASE_ANON_KEY", "").strip()
    )
    if not url or not key:
        return None
    return create_client(url, key)


def fetch_projects():
    sb = supabase_client()
    if sb is None:
        return []
    r = sb.table("projects").select("id, name, created_at").order("name").execute()
    return r.data or []


def local_project_names() -> set[str]:
    """UI에 표시할 로컬 프로젝트 폴더명 집합."""
    root = _root() / "local-projects"
    if not root.is_dir():
        return set()
    names: set[str] = set()
    for p in root.iterdir():
        if p.is_dir() and not p.name.startswith("."):
            names.add(p.name)
    return names


def generate_script(project_id: str, project_name: str) -> str:
    _load_env()
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY가 .env 에 없습니다.")

    sb = supabase_client()
    if sb is None:
        raise RuntimeError("Supabase 환경 변수를 확인하세요.")

    files_r = (
        sb.table("project_files")
        .select("path, content")
        .eq("project_id", project_id)
        .order("path")
        .execute()
    )
    rows = [{"path": str(f["path"]), "content": str(f["content"])} for f in (files_r.data or [])]
    ctx = build_code_context(rows)

    user_content = f"""프로젝트 이름: {project_name}

다음은 저장소의 파일 트리입니다:

```
{ctx["fileTree"]}
```

다음은 일부 파일 내용입니다(용량 상한으로 일부만 포함될 수 있음).
통계: 전체 파일 {ctx["stats"]["fileCount"]}개, 본문 포함 {ctx["stats"]["includedFiles"]}개, 단일 파일 잘림 {ctx["stats"]["truncatedFiles"]}개, 용량으로 제외 {ctx["stats"]["omittedFiles"]}개.

{ctx["codeSection"]}

위 정보를 바탕으로 템플릿에 맞는 마크다운 스크립트만 출력하세요."""

    client = OpenAI(api_key=api_key, timeout=60.0, max_retries=1)
    model = os.environ.get("OPENAI_MODEL", "gpt-4o-mini").strip()
    completion = client.chat.completions.create(
        model=model,
        temperature=0.4,
        max_tokens=4096,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_content},
        ],
    )
    text = (completion.choices[0].message.content or "").strip()
    if not text:
        raise RuntimeError("모델 응답이 비어 있습니다.")
    return text


def chat_reply(user_input: str) -> str:
    _load_env()
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY가 .env 에 없습니다.")

    history = st.session_state.get("chat_messages", [])
    # 최근 대화만 포함해 지연과 비용을 제한
    recent_history = history[-12:] if isinstance(history, list) else []

    messages = [{"role": "system", "content": CHAT_SYSTEM_PROMPT}]
    for m in recent_history:
        role = m.get("role")
        content = m.get("content")
        if role in {"user", "assistant"} and isinstance(content, str):
            messages.append({"role": role, "content": content})
    messages.append({"role": "user", "content": user_input})

    client = OpenAI(api_key=api_key, timeout=60.0, max_retries=1)
    completion = client.chat.completions.create(
        model="gpt-4o-mini",
        temperature=0.4,
        max_tokens=1200,
        messages=messages,
    )
    answer = (completion.choices[0].message.content or "").strip()
    if not answer:
        raise RuntimeError("모델 응답이 비어 있습니다.")
    return answer


@st.dialog("💬 채팅", width="small")
def _chat_dialog() -> None:
    """첨부 레퍼런스 느낌의 상담 채팅 UI."""
    if "chat_messages" not in st.session_state:
        st.session_state["chat_messages"] = [
            {
                "role": "assistant",
                "content": "안녕하세요! 이노커브AI 상담센터입니다. 무엇을 도와드릴까요?",
            }
        ]

    st.markdown(
        """
        <style>
        [data-testid="stDialog"] > div[role="dialog"] {
            background: #ffffff !important;
            border-radius: 0.95rem !important;
            min-height: 56vh !important;
            max-height: 62vh !important;
        }
        [data-testid="stDialog"] [data-testid="stVerticalBlock"] {
            display: flex !important;
            flex-direction: column !important;
            min-height: 50vh !important;
        }
        [data-testid="stDialog"] button[aria-label="Close"] {
            display: none !important;
        }
        .chat-topbar {
            margin: -0.35rem -0.5rem 0.65rem;
            padding: 0.8rem 0.95rem;
            border-bottom: 1px solid rgba(226, 232, 240, 0.95);
            display: flex;
            align-items: center;
            justify-content: space-between;
            background: #ffffff;
        }
        .chat-logo {
            font-size: 1.9rem;
            font-weight: 800;
            letter-spacing: 0.01em;
            color: #3b82f6;
        }
        .chat-actions {
            display: flex;
            gap: 0.34rem;
        }
        .chat-assist-card {
            margin: 0.2rem 0 0.42rem;
            background: #f8fbff;
            border: 1px solid rgba(191, 219, 254, 0.55);
            border-radius: 0.8rem;
            padding: 0.72rem 0.85rem;
        }
        .chat-assist-title {
            font-size: 1.01rem;
            font-weight: 700;
            color: #1e3a8a;
            margin-bottom: 0.08rem;
        }
        .chat-assist-status {
            color: #2563eb;
            font-size: 0.82rem;
            font-weight: 600;
        }
        .chat-thread {
            flex: 1 1 auto;
            min-height: 0;
            overflow-y: auto;
            display: flex;
            flex-direction: column;
            gap: 0.55rem;
            padding: 0.15rem 0.2rem 0.2rem;
            max-height: 28vh;
        }
        .chat-row {
            display: flex;
            width: 100%;
        }
        .chat-row.assistant { justify-content: flex-start; }
        .chat-row.user { justify-content: flex-end; }
        .chat-bubble {
            max-width: 82%;
            border-radius: 1rem;
            padding: 0.74rem 0.9rem;
            line-height: 1.45;
            font-size: 0.99rem;
            white-space: pre-wrap;
            word-break: break-word;
        }
        .chat-row.assistant .chat-bubble {
            background: #ffffff;
            border: 1px solid rgba(226, 232, 240, 0.95);
            color: #334155;
            box-shadow: 0 6px 16px rgba(15, 23, 42, 0.06);
        }
        .chat-row.user .chat-bubble {
            background: linear-gradient(135deg, #60a5fa, #3b82f6);
            color: #ffffff;
            border: 1px solid rgba(96, 165, 250, 0.55);
        }
        [data-testid="stDialog"] [data-testid="stChatInput"] {
            position: sticky !important;
            bottom: 0 !important;
            z-index: 5 !important;
            margin-top: auto !important;
            padding-top: 0.45rem !important;
            background: linear-gradient(180deg, rgba(255, 255, 255, 0), rgba(255, 255, 255, 0.98) 32%) !important;
        }
        [data-testid="stDialog"] [data-testid="stChatInput"] > div {
            border-radius: 999px !important;
            border: 1px solid rgba(226, 232, 240, 0.95) !important;
            background: #f8fafc !important;
            box-shadow: 0 6px 16px rgba(15, 23, 42, 0.06) !important;
        }
        [data-testid="stDialog"] [data-testid="stChatInput"] textarea {
            height: 54px !important;
            min-height: 54px !important;
            max-height: 54px !important;
            line-height: 54px !important;
            padding-top: 0 !important;
            padding-bottom: 0 !important;
            color: #334155 !important;
            background: transparent !important;
        }
        [data-testid="stDialog"] [data-testid="stChatInput"] textarea::placeholder {
            line-height: 54px !important;
            color: #94a3b8 !important;
        }
        [data-testid="stDialog"] [data-testid="stChatInput"] button {
            width: 2.25rem !important;
            height: 2.25rem !important;
            border-radius: 999px !important;
            border: none !important;
            background: linear-gradient(135deg, #bfdbfe, #93c5fd) !important;
            color: #1d4ed8 !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    top_left, top_right = st.columns([0.82, 0.18], gap="small")
    with top_left:
        st.markdown('<div class="chat-logo">INNOCURVEAI</div>', unsafe_allow_html=True)
    with top_right:
        c1, c2 = st.columns(2, gap="small")
        with c1:
            if st.button("↻", key="chat_reset_btn", help="대화 초기화"):
                st.session_state["chat_messages"] = [
                    {
                        "role": "assistant",
                        "content": "안녕하세요! 이노커브AI 상담센터입니다. 무엇을 도와드릴까요?",
                    }
                ]
                st.rerun()
        with c2:
            if st.button("✕", key="chat_close_btn", help="닫기"):
                st.session_state["chat_open"] = False
                st.rerun()

    st.markdown(
        """
        <div class="chat-assist-card">
            <div class="chat-assist-title">저장소 어시스턴트</div>
            <div class="chat-assist-status">● 온라인 & 인덱싱 중</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    rendered: list[str] = ['<div class="chat-thread">']
    for msg in st.session_state["chat_messages"]:
        role = msg.get("role", "assistant")
        content = str(msg.get("content", ""))
        safe_content = html.escape(content).replace("\n", "<br>")
        if role == "user":
            rendered.append(f'<div class="chat-row user"><div class="chat-bubble">{safe_content}</div></div>')
        else:
            rendered.append(f'<div class="chat-row assistant"><div class="chat-bubble">{safe_content}</div></div>')
    rendered.append("</div>")
    st.markdown("".join(rendered), unsafe_allow_html=True)

    user_text = st.chat_input("궁금한 점을 물어보세요...", key="chat_input")
    if user_text:
        st.session_state["chat_messages"].append({"role": "user", "content": user_text})
        with st.spinner("답변 생성 중…"):
            try:
                answer = chat_reply(user_text)
            except Exception as e:
                answer = f"오류가 발생했습니다: {e}"
        st.session_state["chat_messages"].append({"role": "assistant", "content": answer})
        st.rerun()


def main() -> None:
    st.set_page_config(page_title="컨설팅 스크립트 생성", layout="wide")
    _load_env()
    _inject_theme_css()

    st.markdown(
        """
        <style>
        div[data-testid="stVerticalBlock"] > div:has(.hero) {
            margin-top: 0 !important;
        }
        .block-container {
            padding-top: 0.2rem !important;
            padding-left: 2rem !important;
            padding-right: 2rem !important;
            max-width: 100% !important;
        }
        .hero {
            position: relative;
            overflow: hidden;
            background:
                radial-gradient(circle at 14% 24%, rgba(59, 130, 246, 0.38), transparent 32%),
                radial-gradient(circle at 84% 16%, rgba(147, 197, 253, 0.2), transparent 30%),
                radial-gradient(circle at 64% 86%, rgba(56, 189, 248, 0.16), transparent 36%),
                linear-gradient(120deg, #031a6d 0%, #072ea8 52%, #031a6d 100%);
            color: #f8fafc;
            padding: 1.55rem 1.7rem;
            border-radius: 0.7rem;
            margin-bottom: 1.15rem;
            border: 1px solid rgba(148, 197, 255, 0.24);
            box-shadow:
                0 16px 36px rgba(3, 26, 109, 0.42),
                inset 0 1px 0 rgba(255, 255, 255, 0.1);
            width: 100%;
        }
        .hero::before {
            content: "";
            position: absolute;
            inset: -28% -8%;
            background-image:
                linear-gradient(rgba(148, 197, 255, 0.14) 1px, transparent 1px),
                linear-gradient(90deg, rgba(148, 197, 255, 0.14) 1px, transparent 1px);
            background-size: 48px 48px, 48px 48px;
            transform: perspective(580px) rotateX(58deg) translateY(42%);
            pointer-events: none;
            opacity: 0.62;
        }
        .hero::after {
            content: "";
            position: absolute;
            inset: 0;
            background:
                radial-gradient(circle at 20% 78%, rgba(125, 211, 252, 0.34) 0 2px, transparent 3px),
                radial-gradient(circle at 36% 70%, rgba(191, 219, 254, 0.28) 0 2px, transparent 3px),
                radial-gradient(circle at 55% 65%, rgba(125, 211, 252, 0.3) 0 2px, transparent 3px),
                radial-gradient(circle at 74% 61%, rgba(191, 219, 254, 0.26) 0 2px, transparent 3px),
                radial-gradient(circle at 87% 56%, rgba(125, 211, 252, 0.26) 0 2px, transparent 3px);
            pointer-events: none;
            opacity: 0.9;
        }
        .hero-content {
            position: relative;
            z-index: 2;
        }
        .hero-kicker {
            letter-spacing: 0.11em;
            text-transform: uppercase;
            font-size: 0.72rem;
            color: rgba(219, 234, 254, 0.95);
            margin-bottom: 0.38rem;
            font-weight: 600;
        }
        .hero h1 {
            margin: 0;
            font-size: 1.95rem;
            font-weight: 700;
            line-height: 1.15;
        }
        .hero p {
            margin: 0.72rem 0 0;
            color: rgba(226, 232, 240, 0.95);
            font-size: 0.96rem;
            max-width: 58ch;
        }
        .hero-chip {
            display: inline-block;
            margin-top: 0.88rem;
            padding: 0.28rem 0.62rem;
            border-radius: 999px;
            font-size: 0.72rem;
            font-weight: 600;
            color: #dbeafe;
            background: rgba(15, 23, 42, 0.38);
            border: 1px solid rgba(191, 219, 254, 0.32);
            backdrop-filter: blur(2px);
        }
        /* 채팅 모달 높이 확장 */
        [data-testid="stDialog"] > div[role="dialog"] {
            min-height: 70vh !important;
            max-height: 76vh !important;
        }
        [data-testid="stDialog"] [data-testid="stVerticalBlock"] {
            min-height: 58vh !important;
            height: 100% !important;
            display: flex !important;
            flex-direction: column !important;
        }
        /* 채팅 입력창 하단 고정 느낌 + 다크 톤 */
        [data-testid="stDialog"] [data-testid="stChatInput"] {
            position: sticky !important;
            bottom: 0 !important;
            z-index: 4 !important;
            margin-top: auto !important;
            padding-top: 0.45rem !important;
            background: linear-gradient(180deg, rgba(2, 6, 23, 0), rgba(2, 6, 23, 0.94) 28%) !important;
        }
        [data-testid="stDialog"] button[aria-label="Close"] {
            display: none !important;
        }
        [data-testid="stDialog"] [data-testid="stChatInput"] > div {
            display: flex !important;
            align-items: center !important;
            background: rgba(15, 23, 42, 0.94) !important;
            border: 1px solid rgba(148, 163, 184, 0.32) !important;
            border-radius: 999px !important;
            box-shadow: 0 8px 18px rgba(2, 6, 23, 0.38) !important;
        }
        [data-testid="stDialog"] [data-testid="stChatInput"] textarea {
            height: 54px !important;
            min-height: 54px !important;
            max-height: 54px !important;
            padding-top: 0 !important;
            padding-bottom: 0 !important;
            line-height: 54px !important;
            font-size: 1.01rem !important;
            color: #e2e8f0 !important;
            overflow: hidden !important;
            background: transparent !important;
        }
        [data-testid="stDialog"] [data-testid="stChatInput"] textarea::placeholder {
            line-height: 54px !important;
            color: #94a3b8 !important;
        }
        [data-testid="stDialog"] [data-testid="stChatInput"] button {
            background: linear-gradient(135deg, #3b82f6, #1d4ed8) !important;
            color: #eff6ff !important;
            border-radius: 999px !important;
            width: 2.2rem !important;
            height: 2.2rem !important;
            border: none !important;
            align-self: center !important;
            margin-top: 0 !important;
            margin-bottom: 0 !important;
        }
        .brand-row { align-items: center; }
        div.st-key-chat_fab {
            position: fixed !important;
            bottom: 1.25rem !important;
            right: 1.25rem !important;
            z-index: 1000000 !important;
            width: auto !important;
            min-width: unset !important;
        }
        div.st-key-chat_fab button {
            border-radius: 999px !important;
            width: 3.35rem !important;
            height: 3.35rem !important;
            min-height: 3.35rem !important;
            font-size: 1.35rem !important;
            line-height: 1 !important;
            padding: 0 !important;
            box-shadow: 0 6px 20px rgba(2, 132, 199, 0.45);
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    if supabase_client() is None:
        st.error("프로젝트 루트에 `.env`를 두고 `SUPABASE_URL`, `SUPABASE_ANON_KEY`(또는 SERVICE_ROLE)를 설정하세요.")
        st.stop()

    with st.sidebar:
        logo_path = _dark_logo_path()
        if logo_path.is_file():
            st.image(str(logo_path), use_container_width=True)
        else:
            st.caption("로고 없음: `logo(2).png`")
        st.divider()
        st.markdown("##### 프로젝트")
        db_projects = fetch_projects()
        local_names = local_project_names()
        projects = [p for p in db_projects if str(p.get("name", "")) in local_names]
        if not projects:
            if local_names:
                st.warning("DB에 로컬 폴더와 일치하는 프로젝트가 없습니다. 동기화를 실행하세요.")
            else:
                st.warning("`local-projects/`에 폴더를 만든 뒤 동기화하세요.")
            selected = None
        else:
            labels = [p["name"] for p in projects]
            idx = st.selectbox(
                "선택",
                range(len(labels)),
                format_func=lambda i: labels[i],
                label_visibility="collapsed",
                key="project_select_idx",
            )
            selected = projects[idx]

        st.divider()
        if st.button("로컬 폴더 → Supabase 동기화", use_container_width=True):
            try:
                for line in sync_local_projects():
                    st.text(line)
                st.success("동기화 완료.")
                st.cache_resource.clear()
                st.rerun()
            except Exception as e:
                st.error(str(e))

    # 프로젝트 바뀌면 이전 결과 초기화
    if selected:
        cur_id = str(selected["id"])
        if st.session_state.get("_last_project_id") != cur_id:
            st.session_state["last_md"] = None
            st.session_state["_last_project_id"] = cur_id
    else:
        st.session_state["_last_project_id"] = None

    st.markdown(
        """
        <div class="hero">
            <div class="hero-content">
                <div class="hero-kicker">AI Consulting Platform</div>
                <h1>AI 컨설팅 스크립트 생성</h1>
                <p>Supabase에 올린 코드를 분석해 발표·컨설팅용 마크다운 스크립트를<br>생성하고, 프로젝트 핵심 기능을 빠르게 공유할 수 있습니다.</p>
                <span class="hero-chip">Connected Network Intelligence</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.markdown("### 스크립트 생성")
    st.caption("프로젝트 코드를 읽고, PRD 템플릿 구조의 마크다운 초안을 만듭니다.")

    if not selected:
        st.info("왼쪽 사이드바에서 프로젝트를 선택하거나, 로컬 폴더를 동기화하세요.")
    else:
        pname = str(selected["name"])
        st.markdown(f"**선택:** `{pname}`")

        gen = st.button(
            "스크립트 생성",
            type="primary",
            use_container_width=True,
            key="btn_generate_script",
        )
        if gen:
            with st.spinner("코드를 분석하고 스크립트를 작성하는 중…"):
                try:
                    md_new = generate_script(str(selected["id"]), pname)
                    st.session_state["last_md"] = md_new
                    st.session_state["last_name"] = pname
                    st.success("생성이 완료되었습니다.")
                except Exception as e:
                    st.session_state["last_md"] = None
                    st.error(str(e))

        md = st.session_state.get("last_md")
        safe = "".join(c if c.isalnum() or c in "._-" else "_" for c in pname)
        st.download_button(
            "Markdown 다운로드",
            data=(md or "").encode("utf-8"),
            file_name=f"consulting-script-{safe}.md",
            mime="text/markdown",
            use_container_width=True,
            disabled=not md,
            key="btn_download_md",
        )

        if md:
            st.markdown("##### 미리보기")
            st.markdown(md)
        elif selected:
            st.markdown("---")
            st.caption("위에서 **스크립트 생성**을 누르면 여기에 결과가 표시됩니다.")

    if "chat_open" not in st.session_state:
        st.session_state["chat_open"] = False

    # FAB — 스크립트 DOM 뒤에 두어 레이어가 위로 오도록
    if st.button("💬", key="chat_fab", help="채팅 열기"):
        st.session_state["chat_open"] = True

    if st.session_state.get("chat_open"):
        _chat_dialog()


main()
