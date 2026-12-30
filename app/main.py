"""HTTP API and static frontend."""

import hmac
import logging
import os
import time
from collections import defaultdict, deque
from collections.abc import Awaitable, Callable
from threading import Lock
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from app.assistant import Answer
from app.config import ROOT, Settings, load_settings
from app.gaps import Gap
from app.service import AskRequest, CalculatorResponse, Service, explain


class RateLimiter:
    """Sliding one-minute window per client address, held in this process."""

    def __init__(self, per_minute: int) -> None:
        self._limit = per_minute
        self._calls: defaultdict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def allow(self, client: str) -> bool:
        now = time.monotonic()
        with self._lock:
            if len(self._calls) > 10_000:
                for key in [k for k, v in self._calls.items() if v[-1] < now - 60]:
                    del self._calls[key]
            calls = self._calls[client]
            while calls and calls[0] < now - 60:
                calls.popleft()
            if len(calls) >= self._limit:
                return False
            calls.append(now)
            return True


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    service = Service(settings)
    limiter = RateLimiter(settings.rate_limit_per_minute)

    app = FastAPI(title="HR Policy Copilot", docs_url="/api/docs", openapi_url="/api/openapi.json")

    @app.middleware("http")
    async def security_headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        # FastAPI's own docs page loads its scripts from a CDN.
        if request.url.path != "/api/docs":
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
            )
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    def limit(request: Request) -> None:
        if not limiter.allow(request.client.host if request.client else "unknown"):
            raise HTTPException(429, "Too many questions. Try again in a minute.")

    def hr_only(authorization: Annotated[str, Header()] = "") -> None:
        if not settings.hr_admin_token:
            raise HTTPException(503, "Set HR_ADMIN_TOKEN on the server to use this report.")
        expected = f"Bearer {settings.hr_admin_token}"
        if not hmac.compare_digest(authorization.encode(), expected.encode()):
            raise HTTPException(401, "That access token is not right.")

    @app.get("/healthz")
    def health() -> dict[str, str]:
        return {
            "status": "ok",
            "provider": settings.llm_provider,
            "model": settings.llm_model,
            "version": os.getenv("RENDER_GIT_COMMIT", "")[:7] or "local",
        }

    @app.post("/api/ask", dependencies=[Depends(limit)])
    def ask(body: AskRequest) -> Answer:
        return service.ask(body)

    @app.get("/api/policies")
    def policies() -> list[dict[str, Any]]:
        return service.list_policies()

    @app.get("/api/calculators")
    def calculators() -> list[dict[str, Any]]:
        return service.list_calculators()

    @app.post("/api/calculators/{name}")
    def calculate(name: str, arguments: dict[str, Any]) -> CalculatorResponse:
        try:
            return service.calculate(name, arguments)
        except KeyError as e:
            raise HTTPException(404, "There is no calculator with that name.") from e
        except ValidationError as e:
            raise HTTPException(422, explain(e)) from e

    @app.get("/api/gaps", dependencies=[Depends(limit), Depends(hr_only)])
    def gap_report() -> list[Gap]:
        return service.gaps.report()

    app.mount("/", StaticFiles(directory=ROOT / "frontend", html=True), name="frontend")
    return app
