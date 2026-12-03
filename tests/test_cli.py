"""End-to-end CLI and tokenizer tests for monolith."""

import re
from pathlib import Path

import pyperclip
import pytest
from typer.testing import CliRunner

from monolith import tokenizer
from monolith.cli import app

runner = CliRunner()
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def _invoke(args: list[str]) -> tuple[int, str]:
    """Invoke the CLI and return `(exit_code, plain_output)` with ANSI stripped."""
    result = runner.invoke(app, args)
    return result.exit_code, _ANSI_RE.sub("", result.output)


def _build_sample_repo(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / ".gitignore").write_text("*.log\nignored_dir/\n", encoding="utf-8")
    (root / "README.md").write_text(
        "# Sample Repo\n\n```bash\necho hello\n```\n",
        encoding="utf-8",
    )
    (root / "src").mkdir(parents=True, exist_ok=True)
    (root / "src" / "main.py").write_text(
        "def greet(name: str) -> str:\n    return f'Hello, {name}!'\n",
        encoding="utf-8",
    )
    (root / "src" / "utils.ts").write_text(
        "export const add = (a: number, b: number): number => a + b;\n",
        encoding="utf-8",
    )
    # Files/dirs that should be excluded automatically or by .gitignore
    (root / "debug.log").write_text("ignored log\n", encoding="utf-8")
    (root / "ignored_dir").mkdir()
    (root / "ignored_dir" / "secret.py").write_text("SECRET = 1\n", encoding="utf-8")
    (root / "node_modules").mkdir()
    (root / "node_modules" / "lib.js").write_text("module.exports = {};\n", encoding="utf-8")
    (root / "package-lock.json").write_text("{}\n", encoding="utf-8")
    (root / "binary.dat").write_bytes(b"\x00\x01\x02binary")
    return root


def test_cli_help() -> None:
    exit_code, output = _invoke(["--help"])
    assert exit_code == 0
    for expected in (
        "--include",
        "--exclude",
        "--max-size",
        "--budget",
        "--output",
        "--copy",
        "--no-copy",
        "--tree-only",
    ):
        assert expected in output


def test_cli_end_to_end_summary_and_output_file(tmp_path: Path) -> None:
    repo = _build_sample_repo(tmp_path / "sample_repo")
    out_file = repo / "monolith.md"

    exit_code, output = _invoke([str(repo), "--no-copy", "-o", str(out_file)])

    assert exit_code == 0
    assert "4 files" in output  # .gitignore, README.md, src/main.py, src/utils.ts
    assert "Top 5 Largest Files" in output
    assert "Skipped (--no-copy)" in output
    assert out_file.is_file()

    content = out_file.read_text(encoding="utf-8")
    assert "# Project: sample_repo" in content
    assert "## Directory Tree" in content
    assert "├── src/" in content
    assert "### `README.md`\n\n````markdown\n" in content
    assert "### `src/main.py`\n\n```python\n" in content
    assert "### `src/utils.ts`\n\n```typescript\n" in content
    assert "ignored log" not in content
    assert "SECRET = 1" not in content
    assert "package-lock.json" not in content

    # Running a second time with the same -o inside the repo must skip monolith.md itself
    second_code, second_output = _invoke([str(repo), "--no-copy", "-o", str(out_file)])
    assert second_code == 0
    assert "4 files" in second_output
    assert "### `monolith.md`" not in out_file.read_text(encoding="utf-8")


def test_cli_budget_exceeded_shows_warning_banner(tmp_path: Path) -> None:
    repo = _build_sample_repo(tmp_path / "budget_repo")

    exceeded_code, exceeded_output = _invoke([str(repo), "--no-copy", "--budget", "10"])
    assert exceeded_code == 0
    assert "BUDGET WARNING" in exceeded_output
    assert "Token budget exceeded" in exceeded_output
    assert "over limit" in exceeded_output

    within_code, within_output = _invoke([str(repo), "--no-copy", "--budget", "50000"])
    assert within_code == 0
    assert "BUDGET WARNING" not in within_output
    assert "Token budget exceeded" not in within_output


def test_cli_tree_only_mode(tmp_path: Path) -> None:
    repo = _build_sample_repo(tmp_path / "tree_repo")
    out_file = tmp_path / "tree.md"

    exit_code, output = _invoke(
        [str(repo), "--tree-only", "--no-copy", "-o", str(out_file)]
    )

    assert exit_code == 0
    assert "Tree only" in output
    assert "Directory Tree" in output
    assert "Top 5 Largest Files" not in output

    md = out_file.read_text(encoding="utf-8")
    assert "## Directory Tree" in md
    assert "## Files" not in md
    assert "def greet" not in md


def test_cli_include_exclude_and_max_size(tmp_path: Path) -> None:
    repo = _build_sample_repo(tmp_path / "filter_repo")
    (repo / "src" / "huge.py").write_text("a = 1\n" * 1000, encoding="utf-8")
    out_file = tmp_path / "filtered.md"

    exit_code, _ = _invoke(
        [
            str(repo),
            "--no-copy",
            "-i",
            "*.py",
            "-i",
            "*.ts",
            "-e",
            "*.ts",
            "--max-size",
            "1",
            "-o",
            str(out_file),
        ]
    )

    assert exit_code == 0
    md = out_file.read_text(encoding="utf-8")
    assert "### `src/main.py`" in md
    assert "### `src/utils.ts`" not in md
    assert "### `src/huge.py`" not in md
    assert "### `README.md`" not in md


def test_cli_clipboard_copy_success_and_headless_safety(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _build_sample_repo(tmp_path / "clip_repo")

    copied: list[str] = []
    monkeypatch.setattr(pyperclip, "copy", lambda text: copied.append(text))

    ok_code, ok_output = _invoke([str(repo), "--copy"])
    assert ok_code == 0
    assert "Copied" in ok_output
    assert len(copied) == 1
    assert "# Project: clip_repo" in copied[0]

    def _fail_copy(_text: str) -> None:
        raise pyperclip.PyperclipException("No clipboard mechanism available")

    monkeypatch.setattr(pyperclip, "copy", _fail_copy)

    headless_code, headless_output = _invoke([str(repo), "--copy"])
    assert headless_code == 0
    assert "Unavailable" in headless_output
    assert "Warning:" in headless_output
    assert "No clipboard mechanism available" in headless_output


def test_tokenizer_offline_fallback_and_tiktoken_path(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tokenizer.reset_encoding_cache()

    def _offline_error(_name: str) -> None:
        raise ConnectionError("offline")

    monkeypatch.setattr(tokenizer.tiktoken, "get_encoding", _offline_error)
    assert tokenizer.count_tokens("abcd" * 10) == 10

    tokenizer.reset_encoding_cache()

    class _FakeEncoding:
        def encode(self, text: str, *, disallowed_special: tuple[str, ...] = ()) -> list[int]:
            assert disallowed_special == ()
            return [1] * len(text.split())

    monkeypatch.setattr(tokenizer.tiktoken, "get_encoding", lambda _name: _FakeEncoding())
    assert tokenizer.count_tokens("hello <|endoftext|> world") == 3

    tokenizer.reset_encoding_cache()


def test_cli_invalid_arguments_exit_nonzero(tmp_path: Path) -> None:
    missing_code, missing_output = _invoke([str(tmp_path / "missing"), "--no-copy"])
    assert missing_code == 1
    assert "Error:" in missing_output

    neg_size_code, neg_size_output = _invoke(
        [str(tmp_path), "--max-size", "-1", "--no-copy"]
    )
    assert neg_size_code == 1
    assert "--max-size" in neg_size_output

    neg_budget_code, neg_budget_output = _invoke(
        [str(tmp_path), "--budget", "-5", "--no-copy"]
    )
    assert neg_budget_code == 1
    assert "--budget" in neg_budget_output
