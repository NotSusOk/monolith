"""Typer CLI entry point & Rich terminal output for monolith."""

from collections import Counter
from pathlib import Path
from typing import Annotated, Optional

import pyperclip
import typer
from rich import box
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from monolith.formatter import build_ascii_tree, bundle_markdown
from monolith.scanner import ScanResult, scan_directory
from monolith.tokenizer import TokenReport, analyze_tokens

app = typer.Typer(
    help="Collapse any codebase into a single, clean, LLM-ready Markdown block.",
    add_completion=False,
)
console = Console()


def _format_skip_summary(scan_result: ScanResult) -> str:
    """Format skipped count with a compact reason breakdown."""
    total_skipped = len(scan_result.skipped)
    if total_skipped == 0:
        return "0"
    counts = Counter(item.reason for item in scan_result.skipped)
    parts = [f"{count} {reason}" for reason, count in counts.most_common(3)]
    if len(counts) > 3:
        parts.append("…")
    return f"{total_skipped:,} [dim]({', '.join(parts)})[/dim]"


def _render_terminal_output(
    *,
    scan_result: ScanResult,
    token_report: TokenReport,
    budget: Optional[int],
    clipboard_status: str,
    clipboard_warning: Optional[str],
    output: Optional[Path],
    tree_only: bool,
    root_name: str,
) -> None:
    """Render minimalist Rich summary panel, top-5 table, and budget warning."""
    budget_exceeded = budget is not None and token_report.total_tokens > budget

    grid = Table.grid(padding=(0, 2))
    grid.add_column(style="dim", no_wrap=True)
    grid.add_column()

    packed_count = len(scan_result.files)
    file_word = "file" if packed_count == 1 else "files"

    grid.add_row("Target", f"[cyan]{scan_result.root}[/cyan]")
    if tree_only:
        grid.add_row("Mode", "[cyan]Tree only[/cyan]")
    grid.add_row("Packed", f"[bold]{packed_count:,}[/bold] {file_word}")
    grid.add_row("Skipped", _format_skip_summary(scan_result))

    if budget is not None:
        token_style = "bold red" if budget_exceeded else "bold green"
        token_line = (
            f"[{token_style}]{token_report.total_tokens:,}[/{token_style}]"
            f" / {budget:,} [dim]({token_report.encoding_name})[/dim]"
        )
    else:
        token_line = (
            f"[bold]{token_report.total_tokens:,}[/bold]"
            f" [dim]({token_report.encoding_name})[/dim]"
        )
    grid.add_row("Tokens", token_line)
    grid.add_row("Clipboard", clipboard_status)
    if output is not None:
        grid.add_row("Output", f"[green]{output}[/green]")

    console.print(
        Panel(
            grid,
            title="[bold]monolith[/bold]",
            title_align="left",
            border_style="red" if budget_exceeded else "cyan",
            box=box.ROUNDED,
            expand=False,
            padding=(0, 1),
        )
    )

    if clipboard_warning is not None:
        console.print(
            f"[yellow]Warning:[/yellow] Could not copy to clipboard ({clipboard_warning})."
        )

    if budget_exceeded and budget is not None:
        over_by = token_report.total_tokens - budget
        console.print(
            Panel(
                f"[bold white]Token budget exceeded:[/bold white] "
                f"{token_report.total_tokens:,} / {budget:,} tokens "
                f"(+{over_by:,} over limit)",
                title="[bold white]BUDGET WARNING[/bold white]",
                title_align="left",
                style="white on red",
                border_style="bright_red",
                expand=False,
                padding=(0, 1),
            )
        )

    if tree_only:
        tree_text = build_ascii_tree(
            root_name, [f.relative_path for f in scan_result.files]
        )
        console.print()
        console.print(
            Panel(
                tree_text,
                title="[bold]Directory Tree[/bold]",
                title_align="left",
                border_style="dim",
                box=box.ROUNDED,
                expand=False,
                padding=(0, 1),
            )
        )
        return

    top_files = token_report.top_files(5)
    if top_files:
        total_file_tokens = sum(item.tokens for item in token_report.file_tokens)
        table = Table(
            title="[bold]Top 5 Largest Files[/bold]",
            title_justify="left",
            box=box.SIMPLE_HEAD,
            show_edge=False,
            pad_edge=False,
        )
        table.add_column("#", style="dim", justify="right", no_wrap=True)
        table.add_column("File", style="cyan", overflow="fold")
        table.add_column("Tokens", style="bold", justify="right", no_wrap=True)
        table.add_column("Share", style="dim", justify="right", no_wrap=True)

        for idx, item in enumerate(top_files, start=1):
            share = (
                f"{(item.tokens / total_file_tokens) * 100:.1f}%"
                if total_file_tokens > 0
                else "0.0%"
            )
            table.add_row(str(idx), item.relative_path, f"{item.tokens:,}", share)

        console.print()
        console.print(table)


@app.command()
def main(
    path: Annotated[
        Path,
        typer.Argument(
            help="Path to the target codebase directory.",
        ),
    ] = Path("."),
    include: Annotated[
        Optional[list[str]],
        typer.Option(
            "-i",
            "--include",
            help="Glob patterns to include (repeatable, e.g. -i '*.py' -i '*.ts').",
        ),
    ] = None,
    exclude: Annotated[
        Optional[list[str]],
        typer.Option(
            "-e",
            "--exclude",
            help="Extra glob patterns to exclude (repeatable).",
        ),
    ] = None,
    max_size: Annotated[
        int,
        typer.Option(
            "--max-size",
            help="Skip files larger than N KB.",
        ),
    ] = 500,
    budget: Annotated[
        Optional[int],
        typer.Option(
            "--budget",
            help="Optional token budget; show a red warning banner if total exceeds budget.",
        ),
    ] = None,
    output: Annotated[
        Optional[Path],
        typer.Option(
            "-o",
            "--output",
            help="Write Markdown output to a file (e.g. monolith.md).",
        ),
    ] = None,
    copy: Annotated[
        bool,
        typer.Option(
            "--copy/--no-copy",
            help="Copy output to clipboard.",
        ),
    ] = True,
    tree_only: Annotated[
        bool,
        typer.Option(
            "--tree-only",
            help="Output only the directory tree without file contents.",
        ),
    ] = False,
) -> None:
    """Collapse a codebase into a single, clean, LLM-ready Markdown block."""
    if max_size < 0:
        console.print("[bold red]Error:[/bold red] --max-size must be >= 0.")
        raise typer.Exit(code=1)

    if budget is not None and budget < 0:
        console.print("[bold red]Error:[/bold red] --budget must be >= 0.")
        raise typer.Exit(code=1)

    try:
        scan_result = scan_directory(
            path,
            include=include,
            exclude=exclude,
            max_size_kb=max_size,
            read_content=not tree_only,
            exclude_output_path=output,
        )
    except FileNotFoundError as exc:
        console.print(f"[bold red]Error:[/bold red] {exc}")
        raise typer.Exit(code=1) from exc

    root_name = scan_result.root.name or str(scan_result.root)
    markdown = bundle_markdown(root_name, scan_result.files, tree_only=tree_only)
    token_report = analyze_tokens(
        markdown,
        scan_result.files,
        count_files=not tree_only,
    )

    if output is not None:
        try:
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(markdown, encoding="utf-8")
        except OSError as exc:
            console.print(
                f"[bold red]Error:[/bold red] Could not write output file '{output}': {exc}"
            )
            raise typer.Exit(code=1) from exc

    clipboard_warning: Optional[str] = None
    if copy:
        try:
            pyperclip.copy(markdown)
            clipboard_status = "[green]Copied[/green]"
        except Exception as exc:
            clipboard_status = "[yellow]Unavailable[/yellow]"
            clipboard_warning = str(exc)
    else:
        clipboard_status = "[dim]Skipped (--no-copy)[/dim]"

    _render_terminal_output(
        scan_result=scan_result,
        token_report=token_report,
        budget=budget,
        clipboard_status=clipboard_status,
        clipboard_warning=clipboard_warning,
        output=output,
        tree_only=tree_only,
        root_name=root_name,
    )


if __name__ == "__main__":
    app()
