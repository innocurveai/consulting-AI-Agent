"""
Streamlit UI — 활동지 업로드 기반 프로젝트 컨설팅 대시보드.
실행: 프로젝트 루트에서  streamlit run streamlit_app/app.py
"""

from __future__ import annotations

import html
import json
import os
from io import BytesIO
from pathlib import Path
from typing import Any

import streamlit as st
from docx import Document
from docx.enum.text import WD_LINE_SPACING
from docx.shared import Cm, Pt
from dotenv import load_dotenv
from openai import OpenAI
from pypdf import PdfReader
from supabase import create_client

try:
    from sync_local import sync_local_projects
except ImportError:
    from streamlit_app.sync_local import sync_local_projects


WORKSHEET_ANALYSIS_SYSTEM_PROMPT = """당신은 활동지 기반 **Streamlit** 앱 구현 컨설팅 AI입니다.
항상 한국어로 답하고, 반드시 JSON만 출력하세요.

절대 규칙:
1) 추상적인 조언 금지. 구현은 기본적으로 **Python Streamlit** 단일 앱(`streamlit run`)으로 가정한다.
2) 불가피하게 Streamlit만으로 부족한 경우(예: 네이티브 모바일 앱, 하드웨어 드라이버, 반드시 별도 백엔드가 필요한 규제 요건 등)에만 예외를 짧게 명시한다.
3) `coreFeatureDefinitions`의 `implementation`에는 **Streamlit API 위주**로 작성한다: `st.` 위젯, `st.session_state`, `st.columns`/`st.tabs`, 콜백, `st.cache_data` 등 구체적 이름을 쓴다.
4) **유사/추천 프로젝트, 외부 저장소 비교, 기존 코드베이스 매칭은 출력하지 않는다.** (JSON에 해당 필드를 넣지 말 것)
5) `preparationGuide`에는 **필요한 API 키 목록(`requiredApiKeys`)만** 채운다. 다른 준비 항목 필드는 넣지 않는다.
6) `techStackAndEnv`에는 **`envTemplate`, `envKeyDescriptions`, `keyIssueLinks` 세 가지만** 채운다. Frontend/DB 배열 등은 넣지 않는다.
7) 실행 순서는 Streamlit 앱 개발·실행 관점에서 단계별로 적는다.

출력 JSON 스키마 (이 키들만 사용):
{
  "goalOutputAnalysis": {
    "productSummary": "최종 산출물 요약 (Streamlit 앱 관점)",
    "targetUsers": ["대상 사용자"],
    "finalDeliverables": ["최종 구현 산출물"],
    "mustHaveFunctions": ["반드시 구현할 기능"]
  },
  "coreFeatureDefinitions": [
    {
      "name": "기능명",
      "purpose": "기능 목적",
      "implementation": "Streamlit 위주 구현: 위젯·레이아웃·session_state·파일 업로드 등 구체 서술",
      "inputs": ["입력 데이터"],
      "outputs": ["출력 데이터"]
    }
  ],
  "preparationGuide": {
    "requiredApiKeys": [
      {"keyName": "OPENAI_API_KEY", "purpose": "용도", "whereToIssue": "발급/확인 위치"}
    ]
  },
  "techStackAndEnv": {
    "envTemplate": [
      "OPENAI_API_KEY=your_openai_api_key"
    ],
    "envKeyDescriptions": [
      "OPENAI_API_KEY: 용도 설명"
    ],
    "keyIssueLinks": [
      {"name": "발급 페이지 이름", "url": "https://..."}
    ]
  },
  "constraintsAndRisks": ["활동지/구현 목표에 맞춘 실제 제약사항"],
  "executionPlan": ["1단계", "2단계", "3단계"]
}
"""

CHAT_SYSTEM_PROMPT = """당신은 활동지 기반 프로젝트 컨설팅 대시보드의 AI 어시스턴트입니다.
사용자의 추가 질문에 한국어로 간결하고 정확하게 답변하세요.
반드시 현재 활동지 분석 결과(목표·기능·Streamlit 구현 방향)를 우선 활용하세요."""

CURSOR_DEV_PROMPT_SYSTEM = """당신은 Streamlit 전문 시니어입니다. 아래 활동지 분석 결과(JSON)와 활동지 원문 일부를 바탕으로,
Cursor IDE에 붙여넣어 **Streamlit 단일 앱** 구현을 바로 시작할 수 있는 **단일 한국어 지시 프롬프트**만 작성하세요.

반드시 지킬 것:
- 출력은 프롬프트 본문만 (제목·인삿말·마크다운 코드펜스 없이 순수 텍스트)
- **유사 프로젝트·외부 레포 추천·기존 프로젝트 비교는 쓰지 말 것**
- 구현은 **가능한 한 전부 Streamlit (`st.*`, session_state, 멀티페이지는 st.navigation 등)**으로 제시. Streamlit으로 불가능한 부분만 예외로 한두 문장 명시
- 요구사항을 `app.py` 중심 파일 구조, 주요 화면 흐름, 위젯 선택 이유까지 구체적으로 적되, 필요 시 짧은 Streamlit 코드 조각을 텍스트로 인용해도 됨
- `.env`에는 **키 이름만** 언급하고 실제 비밀값은 넣지 말 것
- 실행 방법(`streamlit run ...`), 테스트 포인트, 제약·리스크 포함"""


DEFAULT_OPENAI_MODEL = "gpt-4o-mini"


def _root() -> Path:
    return Path(__file__).resolve().parents[1]


def _load_env() -> None:
    load_dotenv(_root() / ".env")
    for key in (
        "OPENAI_API_KEY",
        "OPENAI_MODEL",
        "SUPABASE_URL",
        "SUPABASE_ANON_KEY",
        "SUPABASE_SERVICE_ROLE_KEY",
        "LOCAL_PROJECTS_DIR",
    ):
        try:
            if key in st.secrets and not os.environ.get(key, "").strip():
                os.environ[key] = str(st.secrets[key])
        except Exception:
            pass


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


def _inject_theme_css() -> None:
    st.markdown(
        """
        <style>
        [data-testid="stAppViewContainer"] {
            background:
                radial-gradient(circle at 12% 18%, rgba(59, 130, 246, 0.18), transparent 35%),
                radial-gradient(circle at 82% 14%, rgba(14, 165, 233, 0.16), transparent 32%),
                linear-gradient(180deg, #0b1220 0%, #020617 100%) !important;
            color-scheme: dark;
        }
        .block-container {
            padding-top: 0.85rem !important;
            max-width: 100% !important;
        }
        [data-testid="stHeader"] {
            background: transparent !important;
            border-bottom: none !important;
            box-shadow: none !important;
        }
        [data-testid="stToolbar"] {
            background: transparent !important;
        }
        section[data-testid="stMain"] * {
            color: #e2e8f0 !important;
        }
        section[data-testid="stSidebar"] > div {
            background: linear-gradient(180deg, #0f172a 0%, #0b1220 100%) !important;
            border-right: 1px solid rgba(148, 163, 184, 0.18) !important;
        }
        section[data-testid="stSidebar"] * {
            color: #cbd5e1 !important;
        }
        .sidebar-title {
            font-size: 1.28rem;
            font-weight: 800;
            color: #93c5fd !important;
            margin-bottom: 0.18rem;
        }
        .sidebar-subtitle {
            color: #94a3b8 !important;
            font-size: 0.82rem;
            margin-bottom: 1rem;
        }
        .dashboard-hero {
            border: 1px solid rgba(96, 165, 250, 0.32);
            border-radius: 0.8rem;
            padding: 1rem 1.2rem;
            background:
                radial-gradient(circle at 25% 20%, rgba(59, 130, 246, 0.34), transparent 45%),
                linear-gradient(125deg, #10203b 0%, #142a4b 55%, #1e3a8a 100%);
            margin-bottom: 1rem;
        }
        .dashboard-hero h1 {
            margin: 0 0 0.35rem;
            font-size: 1.55rem;
            color: #dbeafe !important;
        }
        .dashboard-hero p {
            margin: 0;
            color: #cbd5e1 !important;
        }
        .dashboard-card {
            border: 1px solid rgba(96, 165, 250, 0.22);
            border-radius: 0.75rem;
            padding: 0.95rem;
            background: linear-gradient(180deg, rgba(15, 23, 42, 0.86), rgba(10, 18, 34, 0.9));
            box-shadow: 0 10px 26px rgba(2, 6, 23, 0.28);
            margin-bottom: 0.9rem;
        }
        .dashboard-card h3 {
            margin-top: 0;
            margin-bottom: 0.7rem;
            color: #bfdbfe !important;
            font-size: 1.01rem;
        }
        .doc-preview-shell {
            border: 1px solid rgba(148, 163, 184, 0.3);
            border-radius: 0.8rem;
            padding: 1rem;
            background: rgba(2, 6, 23, 0.35);
            margin-bottom: 0.85rem;
        }
        .doc-page {
            background: #ffffff;
            color: #111827 !important;
            border-radius: 0.5rem;
            padding: 0.55rem 0.65rem;
            min-height: unset;
            max-height: min(92vh, 1200px);
            overflow-y: auto;
            box-shadow: 0 8px 24px rgba(2, 6, 23, 0.35);
            line-height: 1.28;
            font-size: 0.72rem;
        }
        .doc-page h1, .doc-page h2, .doc-page h3, .doc-page p, .doc-page li {
            color: #111827 !important;
        }
        .doc-page p { margin: 0.08rem 0; }
        .doc-page b, .doc-page strong {
            color: #000000 !important;
            font-weight: 800 !important;
        }
        .doc-page h1 { font-size: 0.95rem; margin: 0 0 0.35rem; line-height: 1.2; }
        .doc-page h2 { font-size: 0.78rem; margin: 0.45rem 0 0.2rem; line-height: 1.2; }
        .doc-page h3 { font-size: 0.72rem; margin: 0.28rem 0 0.12rem; line-height: 1.2; }
        .doc-page .project-title {
            color: #dc2626 !important;
            font-weight: 800 !important;
        }
        .stButton > button {
            border-radius: 0.55rem !important;
            border: 1px solid rgba(96, 165, 250, 0.5) !important;
            background: rgba(30, 41, 59, 0.84) !important;
            color: #dbeafe !important;
            font-weight: 600 !important;
        }
        .stButton > button:hover {
            border-color: rgba(125, 211, 252, 0.8) !important;
            color: #ffffff !important;
        }
        .project-card {
            border: 1px solid rgba(96, 165, 250, 0.25);
            border-radius: 0.7rem;
            padding: 0.9rem;
            margin-bottom: 0.75rem;
            background: rgba(15, 23, 42, 0.7);
        }
        .project-card h4 { color: #bfdbfe !important; margin: 0 0 0.3rem; }
        .chat-box {
            border: 1px solid rgba(96, 165, 250, 0.22);
            border-radius: 0.75rem;
            padding: 0.8rem;
            background: rgba(15, 23, 42, 0.68);
            max-height: 360px;
            overflow-y: auto;
        }
        .chat-row { margin-bottom: 0.5rem; }
        .chat-user { color: #93c5fd !important; }
        .chat-assistant { color: #cbd5e1 !important; }
        [data-testid="stMetricValue"], [data-testid="stMetricLabel"] {
            color: #dbeafe !important;
        }
        /* 사이드바 펼침: 기본보다 좁게 (약 17rem) */
        section[data-testid="stSidebar"][aria-expanded="true"],
        section[data-testid="stSidebar"][aria-expanded="true"] > div,
        section[data-testid="stSidebar"][aria-expanded="true"] [data-testid="stSidebarContent"] {
            width: 17rem !important;
            min-width: 17rem !important;
            max-width: 17rem !important;
        }
        section[data-testid="stSidebar"][aria-expanded="true"] [data-testid="stVerticalBlock"] {
            gap: 0.35rem;
        }
        /* 사이드바 접힘: 빈 여백 없이 메인 영역 전체 사용 */
        section[data-testid="stSidebar"][aria-expanded="false"] {
            width: 0 !important;
            min-width: 0 !important;
            max-width: 0 !important;
            margin-left: 0 !important;
            overflow: hidden !important;
            visibility: hidden !important;
        }
        section[data-testid="stSidebar"][aria-expanded="false"] > div {
            display: none !important;
        }
        [data-testid="stAppViewContainer"] {
            display: flex !important;
            flex-direction: row !important;
        }
        section[data-testid="stMain"] {
            flex: 1 1 auto !important;
            width: auto !important;
            min-width: 0 !important;
        }
        [data-testid="stAppViewContainer"]:has(
            section[data-testid="stSidebar"][aria-expanded="false"]
        ) section[data-testid="stMain"] {
            margin-left: 0 !important;
            padding-left: 0 !important;
            width: 100% !important;
            max-width: 100% !important;
        }
        [data-testid="stAppViewContainer"]:has(
            section[data-testid="stSidebar"][aria-expanded="false"]
        ) section[data-testid="stMain"] .block-container {
            max-width: 100% !important;
            padding-left: 1.25rem !important;
            padding-right: 1.25rem !important;
        }
        .project-catalog {
            margin-top: 0.5rem;
            border: 1px solid rgba(96, 165, 250, 0.22);
            border-radius: 0.65rem;
            background: linear-gradient(180deg, rgba(15, 23, 42, 0.92), rgba(10, 18, 34, 0.95));
            overflow: hidden;
            box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.04);
        }
        .project-catalog-head {
            display: flex;
            align-items: center;
            justify-content: space-between;
            padding: 0.65rem 0.75rem 0.5rem;
            border-bottom: 1px solid rgba(148, 163, 184, 0.12);
        }
        .project-catalog-title {
            font-size: 0.72rem;
            font-weight: 700;
            letter-spacing: 0.06em;
            text-transform: uppercase;
            color: #93c5fd !important;
        }
        .project-catalog-desc {
            font-size: 0.7rem;
            color: #94a3b8 !important;
            padding: 0 0.75rem 0.55rem;
            margin: 0;
            line-height: 1.35;
        }
        .catalog-stats {
            display: grid;
            grid-template-columns: 1fr 1fr;
            gap: 0.45rem;
            padding: 0 0.65rem 0.6rem;
        }
        .catalog-stat-card {
            border: 1px solid rgba(148, 163, 184, 0.16);
            border-radius: 0.45rem;
            padding: 0.45rem 0.5rem;
            background: rgba(2, 6, 23, 0.35);
            text-align: center;
        }
        .catalog-stat-value {
            display: block;
            font-size: 1.05rem;
            font-weight: 700;
            color: #f1f5f9 !important;
            line-height: 1.1;
        }
        .catalog-stat-label {
            display: block;
            font-size: 0.62rem;
            color: #94a3b8 !important;
            margin-top: 0.12rem;
            letter-spacing: 0.02em;
        }
        .project-nav-list {
            list-style: none;
            margin: 0;
            padding: 0.35rem 0.45rem 0.45rem;
            max-height: min(40vh, 360px);
            overflow-y: auto;
            overflow-x: hidden;
        }
        .project-nav-list::-webkit-scrollbar { width: 5px; }
        .project-nav-list::-webkit-scrollbar-thumb {
            background: rgba(100, 116, 139, 0.45);
            border-radius: 4px;
        }
        .project-nav-item {
            display: flex;
            align-items: flex-start;
            gap: 0.5rem;
            padding: 0.48rem 0.5rem;
            margin-bottom: 0.28rem;
            border-radius: 0.45rem;
            border: 1px solid transparent;
            cursor: default;
            transition: background 0.15s ease, border-color 0.15s ease;
        }
        .project-nav-item:last-child { margin-bottom: 0; }
        .project-nav-item:hover {
            background: rgba(59, 130, 246, 0.12);
            border-color: rgba(96, 165, 250, 0.28);
        }
        .project-status-dot {
            flex-shrink: 0;
            width: 7px;
            height: 7px;
            margin-top: 0.38rem;
            border-radius: 50%;
            background: #64748b;
            box-shadow: 0 0 0 2px rgba(100, 116, 139, 0.25);
        }
        .project-nav-item.is-synced .project-status-dot {
            background: #22c55e;
            box-shadow: 0 0 0 2px rgba(34, 197, 94, 0.28);
        }
        .project-nav-item.is-pending .project-status-dot {
            background: #f59e0b;
            box-shadow: 0 0 0 2px rgba(245, 158, 11, 0.28);
        }
        .project-nav-body {
            min-width: 0;
            flex: 1;
        }
        .project-org {
            display: inline-block;
            font-size: 0.6rem;
            font-weight: 600;
            letter-spacing: 0.03em;
            color: #7dd3fc !important;
            background: rgba(14, 165, 233, 0.14);
            border: 1px solid rgba(56, 189, 248, 0.22);
            border-radius: 0.25rem;
            padding: 0.06rem 0.32rem;
            margin-bottom: 0.18rem;
            max-width: 100%;
            overflow: hidden;
            text-overflow: ellipsis;
            white-space: nowrap;
        }
        .project-title {
            display: block;
            font-size: 0.78rem;
            font-weight: 500;
            line-height: 1.3;
            color: #e2e8f0 !important;
            overflow: hidden;
            text-overflow: ellipsis;
            white-space: nowrap;
        }
        .project-nav-item:hover .project-title {
            color: #ffffff !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _local_projects_dir() -> Path:
    override = os.environ.get("LOCAL_PROJECTS_DIR", "").strip()
    if override:
        return Path(override)
    return _root() / "local-projects"


def _count_local_project_dirs() -> int:
    return len(_list_local_project_names())


def _list_local_project_names() -> list[str]:
    root = _local_projects_dir()
    if not root.is_dir():
        return []
    return sorted(
        [p.name for p in root.iterdir() if p.is_dir() and not p.name.startswith(".")],
        key=str.lower,
    )


def _fetch_supabase_project_names() -> set[str] | None:
    sb = supabase_client()
    if sb is None:
        return None
    try:
        result = sb.table("projects").select("name").order("name").execute()
        return {str(row["name"]) for row in (result.data or []) if row.get("name")}
    except Exception:
        return None


def _parse_project_display_name(name: str) -> tuple[str, str]:
    if "-" in name:
        org, title = name.split("-", 1)
        return org.strip(), title.strip()
    return "기타", name.strip()


def _project_sync_status_class(name: str, db_names: set[str] | None) -> str:
    if db_names is None:
        return ""
    if name in db_names:
        return "is-synced"
    return "is-pending"


def _build_project_catalog_html(names: list[str], db_names: set[str] | None) -> str:
    synced_count = sum(1 for n in names if db_names and n in db_names) if db_names is not None else None
    db_display = str(synced_count) if synced_count is not None else "—"

    items: list[str] = []
    for name in names:
        org, title = _parse_project_display_name(name)
        safe_full = html.escape(name)
        safe_org = html.escape(org)
        safe_title = html.escape(title)
        status_class = _project_sync_status_class(name, db_names)
        dot_title = "Supabase 동기화됨" if status_class == "is-synced" else (
            "미동기화" if status_class == "is-pending" else "로컬"
        )
        items.append(
            f'<li class="project-nav-item {status_class}" title="{safe_full}">'
            f'<span class="project-status-dot" title="{dot_title}"></span>'
            f'<div class="project-nav-body">'
            f'<span class="project-org">{safe_org}</span>'
            f'<span class="project-title">{safe_title}</span>'
            f'</div></li>'
        )

    return f"""
    <div class="project-catalog">
      <div class="project-catalog-head">
        <span class="project-catalog-title">local-projects</span>
        <span class="catalog-stat-value" style="font-size:0.85rem;">{len(names)}</span>
      </div>
      <p class="project-catalog-desc">로컬에 등록된 프로젝트 데이터베이스</p>
      <div class="catalog-stats">
        <div class="catalog-stat-card">
          <span class="catalog-stat-value">{len(names)}</span>
          <span class="catalog-stat-label">로컬</span>
        </div>
        <div class="catalog-stat-card">
          <span class="catalog-stat-value">{html.escape(db_display)}</span>
          <span class="catalog-stat-label">DB 등록</span>
        </div>
      </div>
      <ul class="project-nav-list">{"".join(items)}</ul>
    </div>
    """


def _has_local_project_folders() -> bool:
    """실제 프로젝트 하위 폴더가 하나라도 있는지 (README만 있는 경우 False)."""
    return bool(_list_local_project_names())


def _render_sidebar_project_catalog() -> None:
    st.divider()

    db_names = _fetch_supabase_project_names()
    local_names = _list_local_project_names()

    if local_names:
        names = local_names
        st.caption("로컬 `local-projects/` 프로젝트")
    elif db_names:
        names = sorted(db_names, key=str.lower)
        st.caption("Supabase에 등록된 프로젝트 (로컬 폴더 없음 · 클라우드)")
    else:
        st.info(
            "등록된 프로젝트가 없습니다. 로컬 PC에서 `local-projects/프로젝트명/` 폴더를 만든 뒤 "
            "**Database 동기화**로 Supabase에 올리면, 클라우드에서도 목록이 표시됩니다."
        )
        return

    st.markdown(_build_project_catalog_html(names, db_names), unsafe_allow_html=True)

    if db_names is not None and local_names:
        db_only = sorted(db_names - set(names), key=str.lower)
        if db_only:
            with st.expander(f"DB에만 있는 프로젝트 ({len(db_only)})", expanded=False):
                for name in db_only:
                    org, title = _parse_project_display_name(name)
                    st.markdown(f"**{org}** · {title}")


def _render_sidebar_sync() -> None:
    st.divider()
    st.markdown("**로컬 프로젝트 동기화**")

    if not _has_local_project_folders():
        st.caption(
            "**Database 동기화**는 로컬 PC에 `local-projects/프로젝트명/` 폴더가 있을 때만 "
            "사용할 수 있습니다. (GitHub/클라우드에는 코드 폴더가 올라가지 않음)"
        )
        return

    st.caption("`local-projects/`에 추가한 폴더·파일을 Supabase에 업로드합니다.")

    if supabase_client() is None:
        st.caption("동기화하려면 루트 `.env`에 Supabase 키를 설정하세요.")
        return

    if st.button(
        "Database 동기화",
        use_container_width=True,
        key="btn_sync_local_projects",
    ):
        with st.spinner("local-projects → Supabase 동기화 중…"):
            try:
                logs = sync_local_projects()
                st.session_state["syncLocalLogs"] = logs
                st.session_state["syncLocalOk"] = True
            except Exception as exc:
                st.session_state["syncLocalLogs"] = [f"오류: {exc}"]
                st.session_state["syncLocalOk"] = False
        st.rerun()

    logs = st.session_state.get("syncLocalLogs")
    if logs:
        if st.session_state.get("syncLocalOk"):
            st.success("동기화가 완료되었습니다.")
        else:
            st.error("동기화에 실패했습니다.")
        with st.expander("동기화 로그", expanded=True):
            st.code("\n".join(str(line) for line in logs))


def _render_sidebar() -> None:
    with st.sidebar:
        logo_path = _root() / "logo(2).png"
        if logo_path.is_file():
            st.image(str(logo_path), use_container_width=True)
        st.markdown('<div class="sidebar-title">INNOCONSULTING</div>', unsafe_allow_html=True)
        st.markdown('<div class="sidebar-subtitle">활동지 기반 프로젝트 컨설팅</div>', unsafe_allow_html=True)
        _render_sidebar_project_catalog()
        _render_sidebar_sync()


def _initialize_state() -> None:
    st.session_state.setdefault("uploadedWorksheetFile", {})
    st.session_state.setdefault("worksheetFileContent", "")
    st.session_state.setdefault("consultingResult", {})
    st.session_state.setdefault("analysisResult", None)
    st.session_state.setdefault("recommendedProjects", [])
    st.session_state.setdefault("preparationGuide", None)
    st.session_state.setdefault("chatMessages", [{"role": "assistant", "content": "활동지 분석 후 추가 질문을 입력해 주세요."}])
    st.session_state.setdefault("chatContext", {})
    st.session_state.setdefault("cursorDevPrompt", "")
    st.session_state.setdefault("syncLocalLogs", None)
    st.session_state.setdefault("syncLocalOk", None)


def _extract_pdf_text(file_bytes: bytes) -> str:
    reader = PdfReader(BytesIO(file_bytes))
    pages = [page.extract_text() or "" for page in reader.pages]
    return "\n".join(pages).strip()


def _extract_docx_text(file_bytes: bytes) -> str:
    doc = Document(BytesIO(file_bytes))
    return "\n".join(p.text for p in doc.paragraphs if p.text).strip()


def extract_worksheet_text(uploaded_file: Any) -> tuple[str, bool]:
    file_bytes = uploaded_file.getvalue()
    lower_name = uploaded_file.name.lower()
    if lower_name.endswith(".pdf"):
        text = _extract_pdf_text(file_bytes)
    elif lower_name.endswith(".docx"):
        text = _extract_docx_text(file_bytes)
    else:
        return "", False
    return text, bool(text.strip())


def analyze_worksheet(worksheet_content: str) -> dict[str, Any]:
    _load_env()
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY가 .env 에 없습니다.")

    model = os.environ.get("OPENAI_MODEL", DEFAULT_OPENAI_MODEL).strip()
    user_prompt = f"""
활동지 원문:
{worksheet_content[:14000]}

요구사항:
1) 최종 산출물을 **Streamlit 앱** 관점에서 정의한다.
2) 각 기능의 `implementation`은 **Streamlit API 중심**으로 쓴다 (불가피한 비-Streamlit 예외만 짧게).
3) `preparationGuide`에는 **requiredApiKeys만** 채운다.
4) `techStackAndEnv`에는 **envTemplate, envKeyDescriptions, keyIssueLinks만** 채운다.
5) 유사 프로젝트·외부 코드베이스 비교·추천 프로젝트는 **출력하지 않는다.**
6) 실행 순서는 Streamlit 개발·로컬 실행·검증 흐름으로 적는다.
7) 추상적 표현을 피하고 바로 코딩 가능한 수준으로 작성한다.
8) 반드시 시스템 메시지에 정의된 JSON 스키마만 사용해 JSON만 출력한다.
"""

    client = OpenAI(api_key=api_key, timeout=90.0, max_retries=1)
    completion = client.chat.completions.create(
        model=model,
        temperature=0.2,
        max_tokens=2500,
        messages=[
            {"role": "system", "content": WORKSHEET_ANALYSIS_SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
        response_format={"type": "json_object"},
    )
    content = (completion.choices[0].message.content or "").strip()
    if not content:
        raise RuntimeError("활동지 분석 응답이 비어 있습니다.")
    return json.loads(content)


def chat_reply(user_input: str) -> str:
    _load_env()
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY가 .env 에 없습니다.")

    context_payload = st.session_state.get("chatContext", {})
    history = st.session_state.get("chatMessages", [])
    recent_history = history[-14:] if isinstance(history, list) else []

    messages = [
        {"role": "system", "content": CHAT_SYSTEM_PROMPT},
        {
            "role": "system",
            "content": f"대화 참고 컨텍스트(JSON): {json.dumps(context_payload, ensure_ascii=False)[:12000]}",
        },
    ]
    for message in recent_history:
        role = message.get("role")
        content = message.get("content")
        if role in {"user", "assistant"} and isinstance(content, str):
            messages.append({"role": role, "content": content})
    messages.append({"role": "user", "content": user_input})

    client = OpenAI(api_key=api_key, timeout=60.0, max_retries=1)
    response = client.chat.completions.create(
        model=os.environ.get("OPENAI_MODEL", DEFAULT_OPENAI_MODEL).strip(),
        temperature=0.4,
        max_tokens=1200,
        messages=messages,
    )
    answer = (response.choices[0].message.content or "").strip()
    if not answer:
        raise RuntimeError("채팅 응답이 비어 있습니다.")
    return answer


def _strip_for_cursor_prompt(consulting_result: dict[str, Any]) -> dict[str, Any]:
    """Cursor 프롬프트용으로 추천 프로젝트 등 불필요 키를 제거합니다."""
    out = dict(consulting_result)
    out.pop("recommendedProjects", None)
    out.pop("databaseSchemaExample", None)
    return out


def generate_cursor_dev_prompt(consulting_result: dict[str, Any], worksheet_excerpt: str) -> str:
    """활동지 분석 결과를 Cursor 입력용(Streamlit 중심) 개발 프롬프트 텍스트로 변환합니다."""
    _load_env()
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY가 .env 에 없습니다.")

    payload = json.dumps(_strip_for_cursor_prompt(consulting_result), ensure_ascii=False)
    if len(payload) > 16000:
        payload = payload[:16000] + "\n…(JSON 일부 생략)"

    excerpt = (worksheet_excerpt or "").strip()
    if len(excerpt) > 4500:
        excerpt = excerpt[:4500] + "\n…(활동지 원문 일부 생략)"

    user_block = (
        "다음 활동지 분석 결과와 활동지 원문 일부를 참고하여, **Streamlit 단일 앱**을 구현하기 위한 "
        "Cursor용 개발 지시 프롬프트를 작성하세요. (유사 프로젝트·외부 레포 추천 금지)\n\n"
        f"[분석 결과 JSON]\n{payload}\n\n"
        f"[활동지 원문 일부]\n{excerpt or '(원문 없음)'}"
    )

    client = OpenAI(api_key=api_key, timeout=120.0, max_retries=1)
    model = os.environ.get("OPENAI_MODEL", DEFAULT_OPENAI_MODEL).strip()
    completion = client.chat.completions.create(
        model=model,
        temperature=0.35,
        max_tokens=3500,
        messages=[
            {"role": "system", "content": CURSOR_DEV_PROMPT_SYSTEM},
            {"role": "user", "content": user_block},
        ],
    )
    text = (completion.choices[0].message.content or "").strip()
    if not text:
        raise RuntimeError("프롬프트 생성 응답이 비어 있습니다.")
    return text


def render_upload_section() -> None:
    uploaded = st.file_uploader(
        "활동지 파일 업로드 (PDF, DOCX)",
        type=["pdf", "docx"],
        accept_multiple_files=False,
    )

    if uploaded:
        status = "uploading"
        st.session_state["uploadedWorksheetFile"] = {
            "name": uploaded.name,
            "type": uploaded.type or ("application/pdf" if uploaded.name.lower().endswith(".pdf") else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
            "size": uploaded.size,
            "uploadStatus": status,
            "isAnalyzable": False,
        }
        text, analyzable = extract_worksheet_text(uploaded)
        st.session_state["worksheetFileContent"] = text
        st.session_state["uploadedWorksheetFile"]["uploadStatus"] = "uploaded" if analyzable else "error"
        st.session_state["uploadedWorksheetFile"]["isAnalyzable"] = analyzable

    info = st.session_state.get("uploadedWorksheetFile")
    if info:
        file_name = str(info.get("name", "-"))
        file_type = str(info.get("type", "-")).split("/")[-1].upper()
        upload_status = str(info.get("uploadStatus", "-"))
        analyzable = "가능" if info.get("isAnalyzable") else "불가"
        st.markdown(f"**업로드 파일**: `{file_name}`")
        st.caption(f"형식: {file_type} | 상태: {upload_status} | 분석 가능 여부: {analyzable}")
        if not info.get("isAnalyzable"):
            st.warning("파일에서 텍스트를 추출하지 못했습니다. 다른 파일로 다시 시도해 주세요.")


def _list_of_strings(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if str(item).strip()]


def _dict_list(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _consulting_result() -> dict[str, Any]:
    data = st.session_state.get("consultingResult")
    return data if isinstance(data, dict) else {}


def _build_output_markdown() -> str:
    result = _consulting_result()
    goal = result.get("goalOutputAnalysis", {}) if isinstance(result.get("goalOutputAnalysis"), dict) else {}
    features = _dict_list(result.get("coreFeatureDefinitions"))
    guide = result.get("preparationGuide", {}) if isinstance(result.get("preparationGuide"), dict) else {}
    stack = result.get("techStackAndEnv", {}) if isinstance(result.get("techStackAndEnv"), dict) else {}
    constraints = _list_of_strings(result.get("constraintsAndRisks"))
    execution = _list_of_strings(result.get("executionPlan"))

    lines: list[str] = ["# 활동지 분석 결과 문서", ""]
    lines.append("## 1) 활동지 기반 목표 산출물 분석 (Streamlit 앱)")
    lines.append(f"- 최종 산출물 요약: {goal.get('productSummary', '-')}")
    lines.append("- 대상 사용자:")
    for item in _list_of_strings(goal.get("targetUsers")) or ["-"]:
        lines.append(f"  - {item}")
    lines.append("- 최종 구현 산출물:")
    for item in _list_of_strings(goal.get("finalDeliverables")) or ["-"]:
        lines.append(f"  - {item}")
    lines.append("- 반드시 구현할 기능:")
    for item in _list_of_strings(goal.get("mustHaveFunctions")) or ["-"]:
        lines.append(f"  - {item}")
    lines.append("")

    lines.append("## 2) 핵심 기능 정의 (Streamlit 구현)")
    if features:
        for idx, feature in enumerate(features, start=1):
            lines.append(f"### {idx}. {feature.get('name', '기능명 미정')}")
            lines.append(f"- 목적: {feature.get('purpose', '-')}")
            lines.append(f"- 구현 방식: {feature.get('implementation', '-')}")
            lines.append(f"- 입력: {', '.join(_list_of_strings(feature.get('inputs'))) or '-'}")
            lines.append(f"- 출력: {', '.join(_list_of_strings(feature.get('outputs'))) or '-'}")
            lines.append("")
    else:
        lines.append("- 핵심 기능 정의 없음")
        lines.append("")

    lines.append("## 3) 준비 가이드 (필요한 API 키)")
    lines.append("- 필요한 API 키:")
    for key_info in _dict_list(guide.get("requiredApiKeys")):
        lines.append(
            f"  - {key_info.get('keyName', '-')}: {key_info.get('purpose', '-')}"
            f" (발급/확인: {key_info.get('whereToIssue', '-')})"
        )
    if not _dict_list(guide.get("requiredApiKeys")):
        lines.append("  - -")
    lines.append("")

    lines.append("## 4) .env 예시, 키 설명, 키 발급 링크")
    lines.append("- .env 예시:")
    for item in _list_of_strings(stack.get("envTemplate")) or ["-"]:
        lines.append(f"  - {item}")
    lines.append("- 키 설명:")
    for item in _list_of_strings(stack.get("envKeyDescriptions")) or ["-"]:
        lines.append(f"  - {item}")
    lines.append("- 키 발급/설정 링크:")
    for link in _dict_list(stack.get("keyIssueLinks")):
        lines.append(f"  - {link.get('name', '링크')}: {link.get('url', '-')}")
    if not _dict_list(stack.get("keyIssueLinks")):
        lines.append("  - -")
    lines.append("")

    lines.append("## 5) 제약사항 및 주의사항 (Streamlit 관점)")
    for item in constraints or ["-"]:
        lines.append(f"- {item}")
    lines.append("")

    lines.append("## 6) 실행 순서 (Streamlit 개발·실행)")
    for idx, step in enumerate(execution or ["실행 순서 정보 없음"], start=1):
        lines.append(f"{idx}. {step}")
    lines.append("")
    return "\n".join(lines)


def _compact_docx_document(doc: Document) -> None:
    sec = doc.sections[0]
    sec.top_margin = Cm(1.0)
    sec.bottom_margin = Cm(1.0)
    sec.left_margin = Cm(1.2)
    sec.right_margin = Cm(1.2)
    normal = doc.styles["Normal"]
    normal.font.size = Pt(8)
    normal.font.name = "Malgun Gothic"
    normal.paragraph_format.line_spacing_rule = WD_LINE_SPACING.SINGLE
    normal.paragraph_format.space_after = Pt(0)
    normal.paragraph_format.space_before = Pt(0)
    for level, size_pt, before_pt, after_pt in (
        ("Heading 1", 11, Pt(3), Pt(2)),
        ("Heading 2", 9, Pt(4), Pt(1)),
        ("Heading 3", 8, Pt(2), Pt(0)),
    ):
        h = doc.styles[level]
        h.font.size = Pt(size_pt)
        h.font.name = "Malgun Gothic"
        h.paragraph_format.space_before = before_pt
        h.paragraph_format.space_after = after_pt
        h.paragraph_format.line_spacing_rule = WD_LINE_SPACING.SINGLE


def _build_output_docx_bytes() -> bytes:
    result = _consulting_result()
    goal = result.get("goalOutputAnalysis", {}) if isinstance(result.get("goalOutputAnalysis"), dict) else {}
    features = _dict_list(result.get("coreFeatureDefinitions"))
    guide = result.get("preparationGuide", {}) if isinstance(result.get("preparationGuide"), dict) else {}
    stack = result.get("techStackAndEnv", {}) if isinstance(result.get("techStackAndEnv"), dict) else {}
    constraints = _list_of_strings(result.get("constraintsAndRisks"))
    execution = _list_of_strings(result.get("executionPlan"))

    doc = Document()
    _compact_docx_document(doc)
    doc.add_heading("활동지 분석 결과 문서", level=1)
    doc.add_heading("1) 활동지 기반 목표 산출물 분석 (Streamlit 앱)", level=2)
    doc.add_paragraph(f"최종 산출물 요약: {goal.get('productSummary', '-')}")
    doc.add_paragraph("대상 사용자")
    for item in _list_of_strings(goal.get("targetUsers")):
        doc.add_paragraph(item, style="List Bullet")
    doc.add_paragraph("최종 구현 산출물")
    for item in _list_of_strings(goal.get("finalDeliverables")):
        doc.add_paragraph(item, style="List Bullet")
    doc.add_paragraph("반드시 구현할 기능")
    for item in _list_of_strings(goal.get("mustHaveFunctions")):
        doc.add_paragraph(item, style="List Bullet")

    doc.add_heading("2) 핵심 기능 정의 (Streamlit 구현)", level=2)
    for idx, feature in enumerate(features, start=1):
        doc.add_heading(f"{idx}. {feature.get('name', '기능명 미정')}", level=3)
        doc.add_paragraph(f"목적: {feature.get('purpose', '-')}")
        doc.add_paragraph(f"구현 방식: {feature.get('implementation', '-')}")
        doc.add_paragraph(f"입력: {', '.join(_list_of_strings(feature.get('inputs'))) or '-'}")
        doc.add_paragraph(f"출력: {', '.join(_list_of_strings(feature.get('outputs'))) or '-'}")

    doc.add_heading("3) 준비 가이드 (필요한 API 키)", level=2)
    doc.add_paragraph("필요한 API 키")
    for key_info in _dict_list(guide.get("requiredApiKeys")):
        doc.add_paragraph(
            f"{key_info.get('keyName', '-')}: {key_info.get('purpose', '-')}"
            f" (발급/확인: {key_info.get('whereToIssue', '-')})",
            style="List Bullet",
        )
    if not _dict_list(guide.get("requiredApiKeys")):
        doc.add_paragraph("-", style="List Bullet")

    doc.add_heading("4) .env 예시, 키 설명, 키 발급 링크", level=2)
    doc.add_paragraph(".env 예시")
    for item in _list_of_strings(stack.get("envTemplate")):
        doc.add_paragraph(item, style="List Bullet")
    doc.add_paragraph("키 설명")
    for item in _list_of_strings(stack.get("envKeyDescriptions")):
        doc.add_paragraph(item, style="List Bullet")
    doc.add_paragraph("키 발급/설정 링크")
    for link in _dict_list(stack.get("keyIssueLinks")):
        doc.add_paragraph(f"{link.get('name', '링크')}: {link.get('url', '-')}", style="List Bullet")

    doc.add_heading("5) 제약사항 및 주의사항 (Streamlit 관점)", level=2)
    for item in constraints or ["-"]:
        doc.add_paragraph(item, style="List Bullet")

    doc.add_heading("6) 실행 순서 (Streamlit 개발·실행)", level=2)
    for step in execution or ["실행 순서 정보 없음"]:
        doc.add_paragraph(step, style="List Number")

    output = BytesIO()
    doc.save(output)
    return output.getvalue()


def _build_output_preview_html() -> str:
    md = _build_output_markdown()
    html_lines = md.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").splitlines()
    rendered: list[str] = ['<div class="doc-preview-shell"><div class="doc-page">']
    current_section = ""
    for line in html_lines:
        if line.startswith("# "):
            rendered.append(f"<h1>{line[2:]}</h1>")
        elif line.startswith("## "):
            current_section = line[3:]
            rendered.append(f"<h2>{current_section}</h2>")
        elif line.startswith("### "):
            title = line[4:]
            rendered.append(f"<h3>{title}</h3>")
        elif line.startswith("- "):
            rendered.append(f"<p><b>{line[2:]}</b></p>")
        elif line.startswith("  - "):
            rendered.append(f"<p>• {line[4:]}</p>")
        elif line and line[0].isdigit() and ". " in line:
            rendered.append(f"<p>{line}</p>")
        elif not line.strip():
            continue
        else:
            rendered.append(f"<p>{line}</p>")
    rendered.append("</div></div>")
    return "".join(rendered)


def render_output_section() -> None:
    result = st.session_state.get("consultingResult")
    if not isinstance(result, dict) or not result:
        st.info("활동지를 분석하면 이 영역에 문서 미리보기가 표시됩니다.")
        return

    output_md = _build_output_markdown()
    st.markdown(_build_output_preview_html(), unsafe_allow_html=True)

    file_stub = "worksheet-consulting-result"
    col1, col2 = st.columns(2)
    with col1:
        st.download_button(
            "Docs 다운로드 (.docx)",
            data=_build_output_docx_bytes(),
            file_name=f"{file_stub}.docx",
            mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            use_container_width=True,
        )
    with col2:
        st.download_button(
            "Markdown 다운로드 (.md)",
            data=output_md.encode("utf-8"),
            file_name=f"{file_stub}.md",
            mime="text/markdown",
            use_container_width=True,
        )

    st.markdown("---")
    st.markdown("**Cursor 개발 프롬프트**")
    st.caption("활동지 분석 결과를 바탕으로 Cursor에 붙여넣을 **Streamlit 중심** 구현 지시문을 생성합니다.")
    if st.button("프롬프트 생성하기", use_container_width=True, key="btn_gen_cursor_prompt"):
        ws = st.session_state.get("worksheetFileContent", "")
        if not isinstance(ws, str):
            ws = ""
        with st.spinner("Cursor용 프롬프트를 생성하는 중…"):
            try:
                st.session_state["cursorDevPrompt"] = generate_cursor_dev_prompt(result, ws)
                st.session_state.pop("cursor_prompt_display", None)
            except Exception as exc:
                st.session_state["cursorDevPrompt"] = ""
                st.error(str(exc))

    pt = st.session_state.get("cursorDevPrompt") or ""
    prompt_for_file = ""
    if pt.strip():
        prompt_for_file = st.text_area(
            "생성된 프롬프트 (복사하여 Cursor에 붙여넣기)",
            value=pt,
            height=320,
            key="cursor_prompt_display",
            help="내용을 수정한 뒤 복사하거나 TXT로 내려받을 수 있습니다.",
        )
        st.download_button(
            "TXT 다운로드 (.txt)",
            data=(prompt_for_file or "").encode("utf-8"),
            file_name="cursor-dev-prompt.txt",
            mime="text/plain; charset=utf-8",
            use_container_width=True,
            disabled=not (prompt_for_file or "").strip(),
            key="download_cursor_prompt_txt",
        )


def render_recommendation_section() -> None:
    st.markdown('<div class="dashboard-card"><h3>RecommendationResultSection</h3>', unsafe_allow_html=True)
    projects = st.session_state.get("recommendedProjects", [])
    if not projects:
        st.info("아직 추천 결과가 없습니다. 먼저 활동지를 분석해 주세요.")
        st.markdown("</div>", unsafe_allow_html=True)
        return

    for project in projects:
        use_cases = project.get("useCases") or []
        use_case_text = ", ".join(use_cases[:4])
        st.markdown(
            f"""
            <div class="project-card">
              <h4>{project.get("title", "제목 없음")}</h4>
              <p><b>유사한 이유:</b> {project.get("similarityReason", "-")}</p>
              <p><b>추천 적합도:</b> {project.get("matchScore", 0)}점</p>
              <p><b>활용 가능 포인트:</b> {use_case_text or "-"}</p>
              <p><b>예상 난이도:</b> {project.get("difficulty", "medium")}</p>
            </div>
            """,
            unsafe_allow_html=True,
        )
    st.markdown("</div>", unsafe_allow_html=True)


def render_guide_section() -> None:
    st.markdown('<div class="dashboard-card"><h3>PreparationGuideSection</h3>', unsafe_allow_html=True)
    guide = st.session_state.get("preparationGuide")
    if not guide:
        st.info("아직 준비 가이드가 없습니다. 분석 이후 생성됩니다.")
        st.markdown("</div>", unsafe_allow_html=True)
        return

    st.markdown(f"**개요**: {guide.get('overview', '-')}")
    st.markdown("**사전 준비사항 / 필요한 자료**")
    for item in guide.get("requiredMaterials", []):
        st.markdown(f"- {item}")
    st.markdown("**필요 기술 또는 도구**")
    for item in guide.get("requiredKnowledge", []):
        st.markdown(f"- {item}")
    st.markdown("**진행 단계**")
    for idx, step in enumerate(guide.get("steps", []), start=1):
        st.markdown(f"{idx}. {step}")
    st.markdown("**수업/실습 흐름 예시**")
    for item in guide.get("classFlowExample", []):
        st.markdown(f"- {item}")
    st.markdown("**주의할 점**")
    for item in guide.get("cautions", []):
        st.markdown(f"- {item}")
    st.markdown("</div>", unsafe_allow_html=True)


def render_chat_section() -> None:
    st.caption("추가 질문을 입력하면 분석 결과를 바탕으로 이어서 답변합니다.")

    messages = st.session_state.get("chatMessages", [])
    rendered_rows: list[str] = ['<div class="chat-box">']
    for msg in messages:
        role = msg.get("role", "assistant")
        prefix = "사용자" if role == "user" else "AI"
        klass = "chat-user" if role == "user" else "chat-assistant"
        rendered_rows.append(f"<div class='chat-row {klass}'><b>{prefix}:</b> {msg.get('content', '')}</div>")
    rendered_rows.append("</div>")
    st.markdown("".join(rendered_rows), unsafe_allow_html=True)

    user_input = st.chat_input("추가 질문을 입력하세요", key="dashboard_chat_input")
    if user_input:
        st.session_state["chatMessages"].append({"role": "user", "content": user_input})
        with st.spinner("답변 생성 중..."):
            try:
                answer = chat_reply(user_input)
            except Exception as exc:
                answer = f"오류가 발생했습니다: {exc}"
        st.session_state["chatMessages"].append({"role": "assistant", "content": answer})
        st.rerun()


def main() -> None:
    st.set_page_config(page_title="활동지 기반 프로젝트 컨설팅 대시보드", layout="wide")
    _load_env()
    _inject_theme_css()
    _initialize_state()
    _render_sidebar()

    st.markdown(
        """
        <div class="dashboard-hero">
            <h1>활동지 기반 프로젝트 컨설팅 대시보드</h1>
            <p>활동지 파일을 업로드하면 기존 프로젝트와 비교 분석하여 추천 프로젝트, 준비 가이드, 후속 질의 응답까지 한 화면에서 제공합니다.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if supabase_client() is None:
        st.error(
            "Supabase 연결 정보가 없습니다. 로컬은 루트 `.env`, "
            "Streamlit Cloud는 **Settings → Secrets**에 "
            "`SUPABASE_URL`, `SUPABASE_ANON_KEY`(또는 SERVICE_ROLE)를 설정해 주세요."
        )
        st.stop()

    render_upload_section()
    st.caption("업로드 확인 후 아래 버튼으로 분석을 시작하세요.")
    uploaded_info = st.session_state.get("uploadedWorksheetFile") or {}
    can_analyze = bool(uploaded_info.get("isAnalyzable"))
    run_analysis = st.button(
        "활동지 분석하기",
        type="primary",
        use_container_width=True,
        disabled=not can_analyze,
    )

    if run_analysis:
        worksheet_content = st.session_state.get("worksheetFileContent", "")
        with st.spinner("활동지를 분석하고 추천 결과를 생성하는 중..."):
            try:
                result = analyze_worksheet(worksheet_content)
                st.session_state["consultingResult"] = result
                # 하위 호환을 위해 기존 상태도 유지
                st.session_state["analysisResult"] = result.get("goalOutputAnalysis", {})
                st.session_state["recommendedProjects"] = []
                st.session_state["preparationGuide"] = result.get("preparationGuide", {})
                st.session_state["chatContext"] = {
                    "consultingResult": st.session_state["consultingResult"],
                }
                st.session_state["cursorDevPrompt"] = ""
                st.success("활동지 분석 및 추천 생성이 완료되었습니다.")
            except Exception as exc:
                st.error(f"분석 중 오류가 발생했습니다: {exc}")

    render_output_section()
    render_chat_section()


main()
