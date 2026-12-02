"""ASCII directory tree generator and Markdown bundler."""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import PurePosixPath
from typing import Any

from monolith.scanner import ScannedFile

_FILENAME_LANGUAGE_MAP: dict[str, str] = {
    "dockerfile": "dockerfile",
    "makefile": "makefile",
    "gnumakefile": "makefile",
    "cmakelists.txt": "cmake",
    "justfile": "just",
    "gemfile": "ruby",
    "rakefile": "ruby",
    "vagrantfile": "ruby",
    "procfile": "yaml",
    ".gitignore": "gitignore",
    ".dockerignore": "gitignore",
    ".editorconfig": "ini",
    ".env": "dotenv",
}

_EXTENSION_LANGUAGE_MAP: dict[str, str] = {
    ".py": "python",
    ".pyi": "python",
    ".pyw": "python",
    ".js": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".jsx": "jsx",
    ".ts": "typescript",
    ".mts": "typescript",
    ".cts": "typescript",
    ".tsx": "tsx",
    ".json": "json",
    ".jsonc": "jsonc",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".toml": "toml",
    ".md": "markdown",
    ".markdown": "markdown",
    ".mdx": "mdx",
    ".html": "html",
    ".htm": "html",
    ".css": "css",
    ".scss": "scss",
    ".sass": "sass",
    ".less": "less",
    ".xml": "xml",
    ".svg": "xml",
    ".sh": "bash",
    ".bash": "bash",
    ".zsh": "bash",
    ".fish": "fish",
    ".ps1": "powershell",
    ".bat": "batch",
    ".cmd": "batch",
    ".sql": "sql",
    ".rs": "rust",
    ".go": "go",
    ".java": "java",
    ".kt": "kotlin",
    ".kts": "kotlin",
    ".scala": "scala",
    ".c": "c",
    ".h": "c",
    ".cpp": "cpp",
    ".cc": "cpp",
    ".cxx": "cpp",
    ".hpp": "cpp",
    ".hh": "cpp",
    ".hxx": "cpp",
    ".cs": "csharp",
    ".swift": "swift",
    ".rb": "ruby",
    ".php": "php",
    ".lua": "lua",
    ".r": "r",
    ".dart": "dart",
    ".ex": "elixir",
    ".exs": "elixir",
    ".erl": "erlang",
    ".hs": "haskell",
    ".ml": "ocaml",
    ".mli": "ocaml",
    ".zig": "zig",
    ".vue": "vue",
    ".svelte": "svelte",
    ".graphql": "graphql",
    ".gql": "graphql",
    ".proto": "protobuf",
    ".tf": "hcl",
    ".tfvars": "hcl",
    ".hcl": "hcl",
    ".dockerfile": "dockerfile",
    ".ini": "ini",
    ".cfg": "ini",
    ".conf": "ini",
    ".env": "dotenv",
    ".csv": "csv",
    ".txt": "text",
    ".diff": "diff",
    ".patch": "diff",
    ".nix": "nix",
    ".vim": "vim",
}

_BACKTICK_RUN_RE = re.compile(r"`+")


def detect_language(relative_path: str) -> str:
    """Detect the Markdown code fence language identifier from a relative path."""
    posix = PurePosixPath(relative_path)
    name_lower = posix.name.lower()

    if name_lower in _FILENAME_LANGUAGE_MAP:
        return _FILENAME_LANGUAGE_MAP[name_lower]
    if name_lower.startswith(".env."):
        return "dotenv"
    if name_lower.startswith("dockerfile."):
        return "dockerfile"

    return _EXTENSION_LANGUAGE_MAP.get(posix.suffix.lower(), "")


def choose_fence(content: str) -> str:
    """Return a backtick fence strictly longer than any backtick run in `content`."""
    runs = _BACKTICK_RUN_RE.findall(content)
    longest = max((len(run) for run in runs), default=0)
    return "`" * max(3, longest + 1)


def build_ascii_tree(root_name: str, relative_paths: Sequence[str]) -> str:
    """Build a deterministic ASCII directory tree from POSIX relative file paths."""
    tree: dict[str, Any] = {}
    for rel in sorted(relative_paths):
        parts = PurePosixPath(rel).parts
        if not parts:
            continue
        node = tree
        for part in parts[:-1]:
            child = node.get(part)
            if not isinstance(child, dict):
                child = {}
                node[part] = child
            node = child
        node.setdefault(parts[-1], None)

    clean_root = root_name.rstrip("/") or "."
    lines: list[str] = [f"{clean_root}/"]

    def _walk(node: dict[str, Any], prefix: str) -> None:
        # Directories first (alphabetical), then files (alphabetical)
        entries = sorted(
            node.items(),
            key=lambda item: (item[1] is None, item[0]),
        )
        total = len(entries)
        for index, (name, child) in enumerate(entries):
            is_last = index == total - 1
            connector = "└── " if is_last else "├── "
            if isinstance(child, dict):
                lines.append(f"{prefix}{connector}{name}/")
                extension = "    " if is_last else "│   "
                _walk(child, prefix + extension)
            else:
                lines.append(f"{prefix}{connector}{name}")

    _walk(tree, "")
    return "\n".join(lines)


def format_file_block(file: ScannedFile) -> str:
    """Render a single file as a Markdown section with a safe fenced code block."""
    lang = detect_language(file.relative_path)
    fence = choose_fence(file.content)
    header = f"### `{file.relative_path}`"

    if not file.content:
        return f"{header}\n\n{fence}{lang}\n{fence}"

    body = file.content if file.content.endswith("\n") else f"{file.content}\n"
    return f"{header}\n\n{fence}{lang}\n{body}{fence}"


def bundle_markdown(
    root_name: str,
    files: Sequence[ScannedFile],
    *,
    tree_only: bool = False,
) -> str:
    """Bundle the ASCII tree and (optionally) all file contents into Markdown."""
    tree = build_ascii_tree(root_name, [f.relative_path for f in files])
    tree_fence = choose_fence(tree)

    sections: list[str] = [
        f"# Project: {root_name}",
        f"## Directory Tree\n\n{tree_fence}text\n{tree}\n{tree_fence}",
    ]

    if not tree_only and files:
        file_blocks = "\n\n".join(format_file_block(f) for f in files)
        sections.append(f"## Files\n\n{file_blocks}")

    return "\n\n".join(sections) + "\n"
