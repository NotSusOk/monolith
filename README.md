# monolith

> Collapse any codebase into a single LLM-ready Markdown block.

Deterministic alphabetical traversal, `.gitignore` + default noise filtering, binary detection, safe dynamic Markdown fences, token budgeting (`tiktoken` `o200k_base` with offline `chars/4` fallback), and one-shot clipboard copy.

## Quick Install

Requires **Python 3.11+**.

```bash
git clone https://github.com/NotSusOk/monolith.git
cd monolith
pip install -e .
```

This installs both `monolith` and its short alias `mono`.

## Usage

```bash
# Pack the current repo and copy Markdown directly to your clipboard
mono .

# Pack only Python files and warn if total exceeds a 32k token budget
mono . -i "*.py" --budget 32000

# Preview and copy only the ASCII directory tree (no file contents)
mono . --tree-only

# Write the full Markdown bundle to a file
mono . -o context.md
```

## Options

| Flag | Type | Default | Description |
| --- | --- | --- | --- |
| `[PATH]` | `PATH` | `.` | Target directory (or file) to collapse. |
| `-i, --include` | `TEXT` | — | Glob patterns to include (repeatable, e.g. `-i "*.py" -i "*.ts"`). |
| `-e, --exclude` | `TEXT` | — | Extra glob patterns to exclude (repeatable). |
| `--max-size` | `INT` | `500` | Skip files larger than `N` KB. |
| `--budget` | `INT` | — | Optional token budget; displays a red warning banner when exceeded. |
| `-o, --output` | `PATH` | — | Write bundled Markdown to a file (automatically excluded from scans). |
| `--copy / --no-copy` | `BOOL` | `--copy` | Copy bundled Markdown to the system clipboard. |
| `--tree-only` | `BOOL` | `False` | Output only the ASCII directory tree without file contents. |

## Example Terminal Output

```text
╭─ monolith ──────────────────────────────────╮
│ Target     /Users/admin/Downloads/monolith  │
│ Packed     11 files                         │
│ Skipped    4 (4 default exclude)            │
│ Tokens     7,892 / 50,000 (o200k_base)      │
│ Clipboard  Copied                           │
╰─────────────────────────────────────────────╯

Top 5 Largest Files
#   File                        Tokens   Share
──────────────────────────────────────────────
1   src/monolith/scanner.py      2,534   33.0%
2   src/monolith/cli.py          2,205   28.7%
3   src/monolith/formatter.py    1,447   18.9%
4   src/monolith/tokenizer.py      784   10.2%
5   README.md                      240    3.1%
```

When `--budget` is exceeded, a red `BUDGET WARNING` banner appears directly below the summary panel.

## Built-in Safeguards

- **Default excludes:** Always ignores `.git/`, `node_modules/`, `.venv/`, `venv/`, `__pycache__/`, `.pytest_cache/`, `dist/`, `build/`, `.DS_Store`, and common lockfiles (`package-lock.json`, `pnpm-lock.yaml`, `yarn.lock`, `uv.lock`, `poetry.lock`).
- **Gitignore-aware:** Respects root `.gitignore` rules via `pathspec`.
- **Binary & encoding safety:** Skips files containing `\x00` in the first 8,192 bytes and decodes text as UTF-8 with `errors="replace"`.
- **Safe Markdown fences:** Automatically expands code fence backticks (e.g. ```` ```` ````) when a file contains triple backticks.
- **Headless-safe clipboard:** Prints a warning instead of crashing when clipboard access is unavailable.

## Development

```bash
pip install -e ".[dev]"
pytest -v
```
