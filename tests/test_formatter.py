"""Unit tests for monolith.formatter."""

from pathlib import Path

import pytest

from monolith.formatter import (
    build_ascii_tree,
    bundle_markdown,
    choose_fence,
    detect_language,
    format_file_block,
)
from monolith.scanner import ScannedFile


def _make_file(rel: str, content: str) -> ScannedFile:
    return ScannedFile(
        path=Path(rel),
        relative_path=rel,
        size_bytes=len(content.encode("utf-8")),
        content=content,
    )


def test_build_ascii_tree_nested_structure() -> None:
    tree = build_ascii_tree(
        "demo",
        [
            "tests/test_app.py",
            "src/pkg/cli.py",
            "README.md",
            "src/pkg/__init__.py",
            "pyproject.toml",
        ],
    )

    expected = "\n".join(
        [
            "demo/",
            "├── src/",
            "│   └── pkg/",
            "│       ├── __init__.py",
            "│       └── cli.py",
            "├── tests/",
            "│   └── test_app.py",
            "├── README.md",
            "└── pyproject.toml",
        ]
    )
    assert tree == expected


def test_build_ascii_tree_empty() -> None:
    assert build_ascii_tree("empty_repo", []) == "empty_repo/"


@pytest.mark.parametrize(
    ("rel_path", "expected_lang"),
    [
        ("src/app.py", "python"),
        ("web/index.ts", "typescript"),
        ("web/App.tsx", "tsx"),
        ("config/ci.yml", "yaml"),
        ("pyproject.toml", "toml"),
        ("README.md", "markdown"),
        ("Dockerfile", "dockerfile"),
        ("Dockerfile.prod", "dockerfile"),
        ("Makefile", "makefile"),
        (".env.local", "dotenv"),
        ("notes.unknownext", ""),
    ],
)
def test_detect_language(rel_path: str, expected_lang: str) -> None:
    assert detect_language(rel_path) == expected_lang


def test_choose_fence_handles_nested_backticks() -> None:
    assert choose_fence("plain text") == "```"
    assert choose_fence("inline `code` and ``double``") == "```"
    assert choose_fence("```python\nprint(1)\n```") == "````"
    assert choose_fence("````markdown\n```py\n````") == "`````"


def test_format_file_block_expands_fence_for_triple_backticks() -> None:
    md_content = "# Example\n\n```python\nprint('hi')\n```\n"
    block = format_file_block(_make_file("docs/guide.md", md_content))

    assert block.startswith("### `docs/guide.md`\n\n````markdown\n")
    assert block.endswith("\n````")
    assert "```python\nprint('hi')\n```" in block


def test_format_file_block_without_trailing_newline_and_empty() -> None:
    no_nl = format_file_block(_make_file("a.py", "x = 1"))
    assert no_nl == "### `a.py`\n\n```python\nx = 1\n```"

    empty = format_file_block(_make_file("empty.py", ""))
    assert empty == "### `empty.py`\n\n```python\n```"


def test_bundle_markdown_full_output() -> None:
    files = [
        _make_file("README.md", "# Title\n\n```bash\necho hi\n```\n"),
        _make_file("src/app.py", "def main():\n    return 42\n"),
    ]

    output = bundle_markdown("myproj", files, tree_only=False)

    assert "# Project: myproj" in output
    assert "## Directory Tree" in output
    assert "myproj/\n├── src/\n│   └── app.py\n└── README.md" in output
    assert "## Files" in output
    assert "### `README.md`\n\n````markdown\n" in output
    assert "### `src/app.py`\n\n```python\ndef main():\n    return 42\n```" in output


def test_bundle_markdown_tree_only_omits_file_contents() -> None:
    files = [
        _make_file("src/app.py", "SECRET_CONTENT = 'must not appear'\n"),
        _make_file("README.md", "# Should not appear\n"),
    ]

    output = bundle_markdown("myproj", files, tree_only=True)

    assert "# Project: myproj" in output
    assert "## Directory Tree" in output
    assert "├── src/" in output
    assert "└── README.md" in output
    assert "## Files" not in output
    assert "SECRET_CONTENT" not in output
    assert "# Should not appear" not in output
