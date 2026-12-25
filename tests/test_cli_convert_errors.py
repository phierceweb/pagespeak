"""What `pagespeak convert` prints when a run stops: one line for a setting it refuses,
and no local variables in the traceback of anything else."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from PIL import Image
from typer.testing import CliRunner

from pagespeak.cli import app


def test_a_wrong_data_collection_setting_is_refused_in_one_line(
    tmp_path: Path, monkeypatch
) -> None:
    """The refusal comes before any request; the suite's network block would catch one."""
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")
    monkeypatch.setenv("OPENROUTER_DATA_COLLECTION", "maybe")
    Image.new("L", (300, 300), 200).save(tmp_path / "gear.png")
    source = tmp_path / "doc.md"
    source.write_text("# One\n\n![A gear](gear.png)\n", encoding="utf-8")

    result = CliRunner().invoke(
        app,
        ["convert", str(source), "-o", str(tmp_path / "out"), "--vision-backend", "openrouter"],
    )

    assert result.exit_code == 1, result.output
    assert isinstance(result.exception, SystemExit), result.exception
    [error] = result.output.splitlines()
    assert error.startswith("Error: OPENROUTER_DATA_COLLECTION must be 'allow' or 'deny'")


_CRASH = """
import sys
from unittest.mock import patch
from pagespeak.cli import app

def crash(*args, **kwargs):
    api_key = "sk-held-" + "in-a-local"
    raise RuntimeError("the run broke")

with patch("pagespeak.cli._convert.to_markdown", crash):
    app(["convert", sys.argv[1]])
"""


def test_a_crash_prints_no_local_variables(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("_TYPER_STANDARD_TRACEBACK", raising=False)
    source = tmp_path / "doc.md"
    source.write_text("# One\n", encoding="utf-8")
    done = subprocess.run(
        [sys.executable, "-c", _CRASH, str(source)], capture_output=True, text=True, check=False
    )
    assert app.pretty_exceptions_show_locals is False
    assert "RuntimeError" in done.stderr and "the run broke" in done.stderr
    assert "sk-held-in-a-local" not in done.stderr
