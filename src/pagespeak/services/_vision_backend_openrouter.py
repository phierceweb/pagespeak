"""OpenRouter vision backend: `analyze(image) -> Diagram` through OpenRouter's
chat-completions endpoint. Imports nothing from `_vision_backends`, which re-exports it."""

from __future__ import annotations

import base64
import os
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..models._models import Diagram
from ..utils._prompts import DIAGRAM_PROMPT_VERSION, render_diagram_prompt
from ._vision_media import _media_type
from ._vision_parse import _build_diagram

if TYPE_CHECKING:
    from pw_core.clients.openrouter import OpenRouterClient


class OpenRouterVisionBackend:
    """Calls OpenRouter's chat-completions endpoint through pw-core's `OpenRouterClient`.
    Auth: `OPENROUTER_API_KEY`, or `api_key=`."""

    # A cheap fallback for when the YAML is absent or unreadable; the YAML sets the real model.
    DEFAULT_MODEL = "anthropic/claude-haiku-5.5"

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str | None = None,
        base_url: str | None = None,
        client: OpenRouterClient | None = None,
    ) -> None:
        # `model=` > YAML > `DEFAULT_MODEL`, an OpenRouter slug: an Anthropic-shaped
        # one would 404 there.
        if model is not None:
            self._model = model
        else:
            from pw_core.llm.router import get_agent_config
            from pw_foundation.exceptions import ConfigurationError

            try:
                cfg = get_agent_config("vision", backend="openrouter")
                self._model = cfg.get("model") or self.DEFAULT_MODEL
            except ConfigurationError:
                self._model = self.DEFAULT_MODEL
        if client is None:
            resolved_key = api_key or os.environ.get("OPENROUTER_API_KEY")
            if not resolved_key:
                raise RuntimeError(
                    "OpenRouter backend requires an API key. Set "
                    "OPENROUTER_API_KEY or pass `api_key=` to the constructor."
                )
            from pw_core.clients.openrouter import OpenRouterClient as _OpenRouterClient

            # pw-core retries only a request never sent (a connect
            # failure or timeout), 429 and 5xx.
            kwargs: dict[str, Any] = {"api_key": resolved_key, "retry": 1}
            if base_url is not None:
                kwargs["base_url"] = base_url
            client = _OpenRouterClient(**kwargs)
        self._client = client

    def preflight_check(self) -> None:
        """Check auth and connectivity with a `GET /models` (no vision call); raises
        `OpenRouterError`. `gather_diagrams()` calls it once per pass."""
        self._client.preflight()

    def analyze(
        self,
        image_path: Path,
        *,
        phash: str | None = None,
        original_alt: str | None = None,
    ) -> Diagram:
        encoded = base64.standard_b64encode(image_path.read_bytes()).decode("ascii")
        media = _media_type(image_path)
        prompt = render_diagram_prompt(original_alt)
        messages: list[dict[str, Any]] = [
            {
                "role": "user",
                "content": [
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:{media};base64,{encoded}"},
                    },
                    {"type": "text", "text": prompt},
                ],
            }
        ]
        # Through `invoke_agent`, so the call is tracked.
        from .._agent_runtime import invoke_agent

        result = invoke_agent(
            "vision",
            messages=messages,
            prompt_version=DIAGRAM_PROMPT_VERSION,
            system_prompt_text=prompt,
            model_override=self._model,
            backend_override="openrouter",
            client_override=self._client,
            metadata={"image_basename": image_path.name, "image_phash": phash},
        )
        return _build_diagram(image_path, result.content, run_id=result.run_id, usage=result.usage)
