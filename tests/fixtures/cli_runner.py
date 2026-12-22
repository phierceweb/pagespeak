"""A CLI runner for tests of what a command refuses."""

from __future__ import annotations

from typing import Any

from click.testing import Result
from typer.testing import CliRunner


class StrictRunner(CliRunner):
    """Fails the test when a command raises: a traceback exits 1, as a refusal does."""

    def invoke(self, *args: Any, **kwargs: Any) -> Result:
        result = super().invoke(*args, **kwargs)
        raised = result.exception
        assert raised is None or isinstance(raised, SystemExit), repr(raised)
        return result
