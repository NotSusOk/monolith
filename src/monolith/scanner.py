"""Directory traversal, .gitignore matching, binary detection, and size filters."""

from __future__ import annotations

import os
import stat
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import pathspec

DEFAULT_EXCLUDE_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        "node_modules",
        ".venv",
        "venv",
        "__pycache__",
        ".pytest_cache",
        "dist",
        "build",
    }
)

DEFAULT_EXCLUDE_FILES: frozenset[str] = frozenset(
    {
        ".DS_Store",
        "package-lock.json",
        "pnpm-lock.yaml",
        "yarn.lock",
        "uv.lock",
        "poetry.lock",
    }
)

BINARY_CHECK_BYTES: int = 8192


@dataclass(frozen=True)
class ScannedFile:
    """A single valid text file selected for bundling."""

    path: Path
    relative_path: str
    size_bytes: int
    content: str = ""


@dataclass(frozen=True)
class SkippedFile:
    """A file or pruned directory excluded during scanning, along with its reason."""

    relative_path: str
    reason: str


@dataclass(frozen=True)
class ScanResult:
    """Result of scanning a target path."""

    root: Path
    files: list[ScannedFile]
    skipped: list[SkippedFile]


def load_gitignore(root: Path) -> pathspec.GitIgnoreSpec | None:
    """Load root `.gitignore` patterns using `pathspec.GitIgnoreSpec`."""
    gitignore_path = root / ".gitignore"
    if not gitignore_path.is_file():
        return None
    try:
        raw = gitignore_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    lines = raw.splitlines()
    if not any(line.strip() and not line.lstrip().startswith("#") for line in lines):
        return None
    return pathspec.GitIgnoreSpec.from_lines(lines)


def _normalize_pattern(pattern: str) -> str:
    """Normalize user-supplied glob patterns for gitignore-style matching."""
    cleaned = pattern.strip().replace("\\", "/")
    if cleaned.startswith("./"):
        cleaned = "/" + cleaned[2:]
    return cleaned


def _build_glob_spec(patterns: Sequence[str] | None) -> pathspec.GitIgnoreSpec | None:
    """Build a GitIgnoreSpec matcher from CLI `--include` or `--exclude` patterns."""
    if not patterns:
        return None
    normalized = [_normalize_pattern(p) for p in patterns if p and p.strip()]
    if not normalized:
        return None
    return pathspec.GitIgnoreSpec.from_lines(normalized)


def is_binary_bytes(data: bytes) -> bool:
    """Return True if the first 8192 bytes contain a null byte."""
    return b"\x00" in data[:BINARY_CHECK_BYTES]


def read_file_if_text(file_path: Path, *, read_content: bool = True) -> tuple[bool, str]:
    """Check binary status on first 8192 bytes and optionally decode as UTF-8.

    Returns `(is_binary, content)`.
    """
    with file_path.open("rb") as fh:
        head = fh.read(BINARY_CHECK_BYTES)
        if is_binary_bytes(head):
            return True, ""
        if not read_content:
            return False, ""
        remainder = fh.read()
    text = (head + remainder).decode("utf-8", errors="replace")
    return False, text


def _scan_single_file(
    file_path: Path,
    *,
    include_spec: pathspec.GitIgnoreSpec | None,
    exclude_spec: pathspec.GitIgnoreSpec | None,
    max_size_kb: int,
    read_content: bool,
    resolved_output: Path | None,
) -> ScanResult:
    """Scan a single explicitly targeted file."""
    root = file_path.parent
    rel_path = file_path.name
    files: list[ScannedFile] = []
    skipped: list[SkippedFile] = []
    max_size_bytes = max_size_kb * 1024

    if resolved_output is not None and file_path == resolved_output:
        skipped.append(SkippedFile(rel_path, "output file"))
        return ScanResult(root=root, files=files, skipped=skipped)

    if file_path.name in DEFAULT_EXCLUDE_FILES:
        skipped.append(SkippedFile(rel_path, "default exclude"))
        return ScanResult(root=root, files=files, skipped=skipped)

    if exclude_spec is not None and exclude_spec.match_file(rel_path):
        skipped.append(SkippedFile(rel_path, "excluded by pattern"))
        return ScanResult(root=root, files=files, skipped=skipped)

    if include_spec is not None and not include_spec.match_file(rel_path):
        skipped.append(SkippedFile(rel_path, "not matched by --include"))
        return ScanResult(root=root, files=files, skipped=skipped)

    try:
        stat_info = file_path.stat()
    except OSError as exc:
        skipped.append(SkippedFile(rel_path, f"unreadable ({exc.strerror or exc})"))
        return ScanResult(root=root, files=files, skipped=skipped)

    if stat_info.st_size > max_size_bytes:
        skipped.append(SkippedFile(rel_path, f"exceeds max size ({max_size_kb} KB)"))
        return ScanResult(root=root, files=files, skipped=skipped)

    try:
        is_bin, content = read_file_if_text(file_path, read_content=read_content)
    except OSError as exc:
        skipped.append(SkippedFile(rel_path, f"unreadable ({exc.strerror or exc})"))
        return ScanResult(root=root, files=files, skipped=skipped)

    if is_bin:
        skipped.append(SkippedFile(rel_path, "binary file"))
        return ScanResult(root=root, files=files, skipped=skipped)

    files.append(
        ScannedFile(
            path=file_path,
            relative_path=rel_path,
            size_bytes=stat_info.st_size,
            content=content,
        )
    )
    return ScanResult(root=root, files=files, skipped=skipped)


def scan_directory(
    root: Path,
    *,
    include: Sequence[str] | None = None,
    exclude: Sequence[str] | None = None,
    max_size_kb: int = 500,
    read_content: bool = True,
    exclude_output_path: Path | None = None,
) -> ScanResult:
    """Traverse `root` in alphabetical order, applying all filters.

    Returns valid text files and skipped entries with their skip reasons.
    """
    resolved_root = root.resolve()
    if not resolved_root.exists():
        raise FileNotFoundError(f"Path does not exist: {root}")

    include_spec = _build_glob_spec(include)
    exclude_spec = _build_glob_spec(exclude)
    resolved_output = exclude_output_path.resolve() if exclude_output_path is not None else None

    if resolved_root.is_file():
        return _scan_single_file(
            resolved_root,
            include_spec=include_spec,
            exclude_spec=exclude_spec,
            max_size_kb=max_size_kb,
            read_content=read_content,
            resolved_output=resolved_output,
        )

    gitignore_spec = load_gitignore(resolved_root)
    max_size_bytes = max_size_kb * 1024

    files: list[ScannedFile] = []
    skipped: list[SkippedFile] = []

    for dirpath, dirnames, filenames in os.walk(
        resolved_root,
        topdown=True,
        followlinks=False,
    ):
        current_dir = Path(dirpath)
        dirnames.sort()
        filenames.sort()

        kept_dirs: list[str] = []
        for dname in dirnames:
            dir_path = current_dir / dname
            rel_dir = dir_path.relative_to(resolved_root).as_posix()
            rel_dir_slash = f"{rel_dir}/"

            if dname in DEFAULT_EXCLUDE_DIRS:
                skipped.append(SkippedFile(rel_dir_slash, "default exclude"))
                continue

            if gitignore_spec is not None and gitignore_spec.match_file(rel_dir_slash):
                skipped.append(SkippedFile(rel_dir_slash, "gitignored"))
                continue

            if exclude_spec is not None and exclude_spec.match_file(rel_dir_slash):
                skipped.append(SkippedFile(rel_dir_slash, "excluded by pattern"))
                continue

            kept_dirs.append(dname)

        dirnames[:] = kept_dirs

        for fname in filenames:
            file_path = current_dir / fname
            rel_path = file_path.relative_to(resolved_root).as_posix()

            if resolved_output is not None and file_path == resolved_output:
                skipped.append(SkippedFile(rel_path, "output file"))
                continue

            if fname in DEFAULT_EXCLUDE_FILES:
                skipped.append(SkippedFile(rel_path, "default exclude"))
                continue

            if gitignore_spec is not None and gitignore_spec.match_file(rel_path):
                skipped.append(SkippedFile(rel_path, "gitignored"))
                continue

            if exclude_spec is not None and exclude_spec.match_file(rel_path):
                skipped.append(SkippedFile(rel_path, "excluded by pattern"))
                continue

            if include_spec is not None and not include_spec.match_file(rel_path):
                skipped.append(SkippedFile(rel_path, "not matched by --include"))
                continue

            try:
                stat_info = file_path.stat()
            except OSError as exc:
                skipped.append(SkippedFile(rel_path, f"unreadable ({exc.strerror or exc})"))
                continue

            if not stat.S_ISREG(stat_info.st_mode):
                skipped.append(SkippedFile(rel_path, "not a regular file"))
                continue

            size_bytes = stat_info.st_size
            if size_bytes > max_size_bytes:
                skipped.append(
                    SkippedFile(rel_path, f"exceeds max size ({max_size_kb} KB)")
                )
                continue

            try:
                is_bin, content = read_file_if_text(file_path, read_content=read_content)
            except OSError as exc:
                skipped.append(SkippedFile(rel_path, f"unreadable ({exc.strerror or exc})"))
                continue

            if is_bin:
                skipped.append(SkippedFile(rel_path, "binary file"))
                continue

            files.append(
                ScannedFile(
                    path=file_path,
                    relative_path=rel_path,
                    size_bytes=size_bytes,
                    content=content,
                )
            )

    files.sort(key=lambda f: f.relative_path)
    skipped.sort(key=lambda s: s.relative_path)

    return ScanResult(root=resolved_root, files=files, skipped=skipped)
