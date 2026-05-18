"""local-projects/ 하위 폴더 → Supabase 동기화 (기존 sync-local-projects.ts 이식)."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv
from supabase import create_client

SKIP_DIRS = frozenset(
    {
        "node_modules",
        ".git",
        "dist",
        "build",
        ".next",
        "coverage",
        ".turbo",
        "out",
    }
)

# 동기화 제외: 비밀값·로컬 DB 덤프 등 (컨설팅 텍스트와 무관하거나 유출 위험)
SKIP_FILE_NAMES = frozenset(
    {
        ".env",
        ".env.local",
        ".env.development",
        ".env.production",
        ".env.development.local",
        ".env.production.local",
        ".env.test",
    }
)

SKIP_EXT = frozenset(
    {
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".webp",
        ".ico",
        ".pdf",
        ".zip",
        ".7z",
        ".rar",
        ".exe",
        ".dll",
        ".woff",
        ".woff2",
        ".ttf",
        ".eot",
        ".mp4",
        ".mp3",
        ".lock",
        ".sqlite",
        ".sqlite3",
        ".db",
    }
)

MAX_FILE_BYTES = 512 * 1024


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _load_env() -> None:
    load_dotenv(_repo_root() / ".env")


def _supabase():
    _load_env()
    url = os.environ.get("SUPABASE_URL", "").strip()
    key = (
        os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
        or os.environ.get("SUPABASE_ANON_KEY", "").strip()
    )
    if not url or not key:
        raise RuntimeError("SUPABASE_URL 과 SUPABASE_ANON_KEY(또는 SERVICE_ROLE)가 .env 에 필요합니다.")
    return create_client(url, key)


def _local_projects_root() -> Path:
    override = os.environ.get("LOCAL_PROJECTS_DIR", "").strip()
    if override:
        return Path(override)
    return _repo_root() / "local-projects"


def _read_text_file(path: Path) -> str | None:
    """UTF-8 우선, 한글 Windows(cp949)·euc-kr 등으로 저장된 파일도 읽기."""
    try:
        data = path.read_bytes()
    except OSError:
        return None
    for enc in ("utf-8", "utf-8-sig", "cp949", "euc-kr"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _sanitize_for_postgres_text(s: str) -> str:
    """PostgreSQL `text`는 U+0000(NUL)을 저장할 수 없음(22P05)."""
    return s.replace("\x00", "") if "\x00" in s else s


def _walk_files(project_dir: Path) -> list[Path]:
    out: list[Path] = []

    def walk(d: Path) -> None:
        for name in sorted(os.listdir(d)):
            if name in SKIP_DIRS:
                continue
            p = d / name
            if p.is_dir():
                if name.startswith("."):
                    continue
                walk(p)
            elif p.is_file():
                if p.name in SKIP_FILE_NAMES:
                    continue
                low = p.name.lower()
                if low.startswith(".env.") and not low.startswith(".env.example"):
                    continue
                if p.stat().st_size > MAX_FILE_BYTES:
                    continue
                ext = p.suffix.lower()
                if ext in SKIP_EXT:
                    continue
                out.append(p)

    walk(project_dir)
    return out


def _get_or_create_project_id(sb, name: str) -> str:
    r = sb.table("projects").select("id").eq("name", name).limit(1).execute()
    if r.data and len(r.data) > 0:
        return str(r.data[0]["id"])
    # supabase-py 2.x: insert() 뒤에는 .select() 체인 불가 — execute() 응답에 삽입 행이 옴
    ins = sb.table("projects").insert({"name": name}).execute()
    if ins.data and len(ins.data) > 0:
        return str(ins.data[0]["id"])
    r2 = sb.table("projects").select("id").eq("name", name).limit(1).execute()
    if r2.data and len(r2.data) > 0:
        return str(r2.data[0]["id"])
    raise RuntimeError("프로젝트 생성 실패")


def sync_local_projects() -> list[str]:
    """
    동기화 로그 메시지 리스트 반환.
    """
    sb = _supabase()
    root = _local_projects_root()
    if not root.is_dir():
        raise FileNotFoundError(f"폴더가 없습니다: {root}")

    logs: list[str] = []
    dirs = sorted(
        [p for p in root.iterdir() if p.is_dir() and not p.name.startswith(".")],
        key=lambda p: p.name.lower(),
    )
    if not dirs:
        logs.append(f"프로젝트 하위 폴더가 없습니다: {root}")
        return logs

    for project_dir in dirs:
        name = project_dir.name
        logs.append(f"→ 프로젝트: {name}")
        project_id = _get_or_create_project_id(sb, name)
        abs_files = _walk_files(project_dir)
        rel_paths: set[str] = set()
        rows: list[dict] = []
        nul_stripped: list[str] = []

        for abs_path in abs_files:
            try:
                rel = abs_path.relative_to(project_dir).as_posix()
            except ValueError:
                continue
            rel_paths.add(rel)
            content = _read_text_file(abs_path)
            if content is None:
                continue
            if "\x00" in content:
                nul_stripped.append(rel)
            content = _sanitize_for_postgres_text(content)
            rows.append({"project_id": project_id, "path": rel, "content": content})

        if nul_stripped:
            preview = ", ".join(nul_stripped[:8])
            more = f" 외 {len(nul_stripped) - 8}개" if len(nul_stripped) > 8 else ""
            logs.append(f"  NUL(0x00) 제거: {preview}{more}")

        batch = 40
        for i in range(0, len(rows), batch):
            chunk = rows[i : i + batch]
            sb.table("project_files").upsert(chunk, on_conflict="project_id,path").execute()

        logs.append(f"  업로드(또는 갱신): {len(rows)}개 파일")

        listed = sb.table("project_files").select("path").eq("project_id", project_id).execute()
        db_paths = {str(x["path"]) for x in (listed.data or [])}
        to_delete = list(db_paths - rel_paths)
        if to_delete:
            sb.table("project_files").delete().eq("project_id", project_id).in_("path", to_delete).execute()
            logs.append(f"  DB에서 삭제: {len(to_delete)}개 (로컬에 없음)")

    logs.append("완료.")
    return logs


if __name__ == "__main__":
    for line in sync_local_projects():
        print(line)
