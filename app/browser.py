"""The API for the GitHub Pages demo, where Python runs inside the visitor's browser.

There is no server and no AI model, so nothing a visitor types leaves their device.
"""

import json
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from app.config import Settings
from app.service import AskRequest, Service, explain

_service = Service(Settings(gap_db=Path("/tmp/gaps.db")))  # noqa: S108 - in-memory filesystem


def _route(path: str, body: Any) -> Any:
    match path.split("/"):
        case ["api", "ask"]:
            return _service.ask(AskRequest.model_validate(body)).model_dump()
        case ["api", "policies"]:
            return _service.list_policies()
        case ["api", "calculators"]:
            return _service.list_calculators()
        case ["api", "calculators", name]:
            return _service.calculate(name, body).model_dump()
        case ["api", "gaps"]:
            return _service.gaps.report()
    raise KeyError(path)


def handle(path: str, body: str | None = None) -> str:
    """Answer one request from demo.js as JSON: either {"ok": ...} or {"error": "..."}."""
    try:
        return json.dumps({"ok": _route(path, json.loads(body) if body else None)})
    except ValidationError as e:
        return json.dumps({"error": explain(e)})
