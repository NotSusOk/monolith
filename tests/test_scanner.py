"""Unit tests for monolith.scanner."""

from pathlib import Path

import pytest

from monolith.scanner import (
    BINARY_CHECK_BYTES,
    DEFAULT_EXCLUDE_DIRS,
    DEFAULT_EXCLUDE_FILES,
    scan_directory,
)


def _write_text(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _write_bytes(path: Path, data: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def test_alphabetical_deterministic_order(tmp_path: Path) -> None:
    _write_text(tmp_path / "z_last.py", "z = 1\n")
    _write_text(tmp_path / "a_first.py", "a = 1\n")
    _write_text(tmp_path / "pkg" / "b.py", "b = 2\n")
    _write_text(tmp_path / "pkg" / "a.py", "a = 2\n")

    result = scan_directory(tmp_path)

    assert [f.relative_path for f in result.files] == [
        "a_first.py",
        "pkg/a.py",
        "pkg/b.py",
        "z_last.py",
    ]


def test_default_excludes_dirs_and_files(tmp_path: Path) -> None:
    _write_text(tmp_path / "main.py", "print('ok')\n")

    for dirname in DEFAULT_EXCLUDE_DIRS:
        _write_text(tmp_path / dirname / "ignored.txt", "should not be packed")

    for filename in DEFAULT_EXCLUDE_FILES:
        _write_text(tmp_path / filename, "lock or system file")

    result = scan_directory(tmp_path)

    assert [f.relative_path for f in result.files] == ["main.py"]

    skipped_map = {s.relative_path: s.reason for s in result.skipped}
    for dirname in DEFAULT_EXCLUDE_DIRS:
        assert skipped_map.get(f"{dirname}/") == "default exclude"
    for filename in DEFAULT_EXCLUDE_FILES:
        assert skipped_map.get(filename) == "default exclude"


def test_gitignore_support(tmp_path: Path) -> None:
    _write_text(
        tmp_path / ".gitignore",
        "\n".join(
            [
                "# Ignore logs and secret files",
                "*.log",
                "!keep.log",
                "generated/",
                "secrets.env",
            ]
        )
        + "\n",
    )
    _write_text(tmp_path / "app.py", "print('hello')\n")
    _write_text(tmp_path / "debug.log", "noise\n")
    _write_text(tmp_path / "keep.log", "important\n")
    _write_text(tmp_path / "secrets.env", "API_KEY=123\n")
    _write_text(tmp_path / "generated" / "out.py", "x = 1\n")

    result = scan_directory(tmp_path)

    packed = [f.relative_path for f in result.files]
    assert ".gitignore" in packed
    assert "app.py" in packed
    assert "keep.log" in packed
    assert "debug.log" not in packed
    assert "secrets.env" not in packed
    assert "generated/out.py" not in packed

    skipped_map = {s.relative_path: s.reason for s in result.skipped}
    assert skipped_map["debug.log"] == "gitignored"
    assert skipped_map["secrets.env"] == "gitignored"
    assert skipped_map["generated/"] == "gitignored"


def test_include_and_exclude_patterns(tmp_path: Path) -> None:
    _write_text(tmp_path / "src" / "app.py", "x = 1\n")
    _write_text(tmp_path / "src" / "web.ts", "export const y = 2;\n")
    _write_text(tmp_path / "src" / "web.test.ts", "test()\n")
    _write_text(tmp_path / "README.md", "# Docs\n")
    _write_text(tmp_path / "docs" / "guide.py", "# excluded dir\n")

    result = scan_directory(
        tmp_path,
        include=["*.py", "*.ts"],
        exclude=["*.test.ts", "docs/"],
    )

    assert [f.relative_path for f in result.files] == [
        "src/app.py",
        "src/web.ts",
    ]

    skipped_map = {s.relative_path: s.reason for s in result.skipped}
    assert skipped_map["README.md"] == "not matched by --include"
    assert skipped_map["src/web.test.ts"] == "excluded by pattern"
    assert skipped_map["docs/"] == "excluded by pattern"


def test_binary_file_detection(tmp_path: Path) -> None:
    _write_text(tmp_path / "plain.txt", "hello world\n")
    _write_bytes(tmp_path / "image.png", b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
    # Null byte at the last byte of the 8192-byte inspection window
    _write_bytes(
        tmp_path / "edge_binary.dat",
        b"a" * (BINARY_CHECK_BYTES - 1) + b"\x00tail",
    )
    # Null byte strictly after the 8192-byte window is not treated as binary
    _write_bytes(
        tmp_path / "after_window.txt",
        b"a" * BINARY_CHECK_BYTES + b"\x00after",
    )

    result = scan_directory(tmp_path)

    packed = [f.relative_path for f in result.files]
    assert packed == ["after_window.txt", "plain.txt"]

    skipped_map = {s.relative_path: s.reason for s in result.skipped}
    assert skipped_map["image.png"] == "binary file"
    assert skipped_map["edge_binary.dat"] == "binary file"


def test_max_size_filter(tmp_path: Path) -> None:
    _write_text(tmp_path / "small.txt", "ok\n")
    _write_bytes(tmp_path / "exact_limit.txt", b"x" * (2 * 1024))
    _write_bytes(tmp_path / "too_large.txt", b"x" * (2 * 1024 + 1))

    result = scan_directory(tmp_path, max_size_kb=2)

    assert [f.relative_path for f in result.files] == [
        "exact_limit.txt",
        "small.txt",
    ]
    skipped_map = {s.relative_path: s.reason for s in result.skipped}
    assert skipped_map["too_large.txt"] == "exceeds max size (2 KB)"


def test_malformed_utf8_decoded_safely(tmp_path: Path) -> None:
    _write_bytes(tmp_path / "latin.txt", b"caf\xe9 \xff\xfe ok\n")

    result = scan_directory(tmp_path)

    assert len(result.files) == 1
    assert "\ufffd" in result.files[0].content
    assert "ok\n" in result.files[0].content


def test_exclude_output_file_path(tmp_path: Path) -> None:
    _write_text(tmp_path / "app.py", "print(1)\n")
    out_file = _write_text(tmp_path / "monolith.md", "# old output\n")

    result = scan_directory(tmp_path, exclude_output_path=out_file)

    assert [f.relative_path for f in result.files] == ["app.py"]
    skipped_map = {s.relative_path: s.reason for s in result.skipped}
    assert skipped_map["monolith.md"] == "output file"


def test_nonexistent_path_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        scan_directory(tmp_path / "does-not-exist")
