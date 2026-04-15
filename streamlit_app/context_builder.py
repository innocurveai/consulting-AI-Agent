"""Node 서버의 context.ts와 동일한 상한·트리 규칙."""

from __future__ import annotations

from typing import TypedDict


class FileRow(TypedDict):
    path: str
    content: str


class ContextStats(TypedDict):
    fileCount: int
    includedFiles: int
    truncatedFiles: int
    omittedFiles: int


class BuiltContext(TypedDict):
    fileTree: str
    codeSection: str
    stats: ContextStats


MAX_CONTEXT_CHARS = 90_000
MAX_SINGLE_FILE_CHARS = 18_000


def _sort_by_path(files: list[FileRow]) -> list[FileRow]:
    return sorted(files, key=lambda f: f["path"])


def build_file_tree_lines(paths: list[str]) -> str:
    sorted_paths = sorted(paths)
    root: dict = {}
    for p in sorted_paths:
        parts = [x for x in p.split("/") if x]
        cur = root
        for part in parts:
            if part not in cur:
                cur[part] = {}
            cur = cur[part]
    lines: list[str] = []

    def walk(node: dict, prefix: str) -> None:
        for k in sorted(node.keys()):
            lines.append(f"{prefix}{k}")
            walk(node[k], f"{prefix}  ")

    walk(root, "")
    return "\n".join(lines)


def build_code_context(files: list[FileRow]) -> BuiltContext:
    sorted_files = _sort_by_path(files)
    paths = [f["path"] for f in sorted_files]
    file_tree = build_file_tree_lines(paths)

    budget = MAX_CONTEXT_CHARS - len(file_tree) - 2000
    if budget < 0:
        budget = 0

    parts: list[str] = []
    included = 0
    truncated = 0
    omitted = 0

    for f in sorted_files:
        body = f["content"].replace("\x00", "")
        if len(body) > MAX_SINGLE_FILE_CHARS:
            body = body[:MAX_SINGLE_FILE_CHARS]
            truncated += 1
        block = f"\n\n### {f['path']}\n```\n{body}\n```"
        if len(block) > budget:
            omitted += 1
            continue
        parts.append(block)
        budget -= len(block)
        included += 1

    return {
        "fileTree": file_tree,
        "codeSection": "\n".join(parts),
        "stats": {
            "fileCount": len(sorted_files),
            "includedFiles": included,
            "truncatedFiles": truncated,
            "omittedFiles": omitted,
        },
    }
