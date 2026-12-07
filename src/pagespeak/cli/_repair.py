"""Typer subcommand registration for `pagespeak repair-tables` (docs/repair-tables.md)."""

from __future__ import annotations

from pathlib import Path

import typer

from ..services._source_pdf import locate_source_pdf, recorded_source_of
from ..services._table_repair import (
    RepairRecord,
    find_collapsed_cells,
    find_split_tables,
    repair_tables_in_markdown,
)


def register(app: typer.Typer) -> None:
    """Hang the `repair-tables` subcommand off the given Typer app."""

    @app.command(
        name="repair-tables",
        help=(
            "Repair Marker-broken tables in a converted output dir by splicing "
            "in Docling's clean grid for just the broken-table page(s) — both "
            "`<br>`-collapsed mega-cells AND split multi-line-cell tables. "
            "Patches the <stem>.raw.md checkpoint; re-run "
            "`convert <dir> --from cleanup --vision-cache-only` (matching the "
            "dir's .pagespeak-run.json flags) to propagate the fix to "
            "sections/ at $0. Needs the source PDF: --source, or the one found under "
            "conversions/in/ from the run record (see docs/repair-tables.md). Read "
            "each spliced table by eye — Docling is a targeted table fix, not uniformly better."
        ),
    )
    def repair_tables_cmd(
        out_dir: Path = typer.Argument(
            ..., exists=True, file_okay=False, dir_okay=True, help="A converted output dir."
        ),
        source: Path | None = typer.Option(
            None,
            "--source",
            help="Source PDF (default: the one the run record names in conversions/in/).",
        ),
        dry_run: bool = typer.Option(
            False, "--dry-run", help="Report what would change without writing."
        ),
    ) -> None:
        raws = sorted(out_dir.glob("*.raw.md"))
        if not raws:
            typer.echo(f"no <stem>.raw.md checkpoint found under {out_dir}", err=True)
            raise typer.Exit(code=1)
        raw = raws[0]
        stem = raw.name[: -len(".raw.md")]
        text = raw.read_text(encoding="utf-8", errors="replace")

        n_collapsed = len(find_collapsed_cells(text))
        n_split = len(find_split_tables(text))
        total = n_collapsed + n_split
        if total == 0:
            typer.echo("no repairable tables found — nothing to repair")
            return

        pdf: Path | None
        if source is not None:
            pdf, reason = source, f"{source} does not exist"
        else:
            name, sha = recorded_source_of(out_dir)
            located = locate_source_pdf(stem, Path("conversions/in"), name=name, sha256=sha)
            pdf, reason = located.path, located.reason
        if pdf is None or not pdf.exists():
            typer.echo(
                f"found {total} repairable table(s) but no source PDF for '{stem}': {reason}. "
                "Pass --source <pdf> (Docling needs the page).",
                err=True,
            )
            raise typer.Exit(code=1)

        typer.echo(
            f"{n_collapsed} collapsed + {n_split} split table(s) in {raw.name}; "
            f"Docling-splicing from {pdf}…"
        )
        repaired, records = repair_tables_in_markdown(text, str(pdf))
        fixed = sum(1 for r in records if r.status == "repaired")
        _echo_records(records)

        if dry_run:
            typer.echo(f"\n[dry-run] {fixed}/{len(records)} would be repaired; raw.md not written")
            return
        if fixed == 0:
            typer.echo(
                "\nno tables repaired (no page match / Docling also collapsed) — raw.md unchanged"
            )
            return
        raw.write_text(repaired, encoding="utf-8")
        typer.echo(
            f"\nrepaired {fixed}/{len(records)} table(s) → patched {raw.name}\n"
            f"propagate to sections/ at $0:\n"
            f"  bin/run convert {out_dir} --from cleanup --vision-cache-only "
            f"(add the dir's .pagespeak-run.json split flags)"
        )


def _echo_records(records: list[RepairRecord]) -> None:
    for r in records:
        detail = f" ({r.br_count} <br>)" if r.br_count else ""
        missing = f" — Docling's table lacks: {', '.join(r.lost[:12])}" if r.lost else ""
        typer.echo(f"  line {r.line}{detail}, page {r.page}: {r.status}{missing}")
