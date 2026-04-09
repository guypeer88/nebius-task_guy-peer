from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api import router
from app.config import Settings
from app.fallback import FallbackSummarizer
from app.github_client import GitHubClient
from app.models import RepositoryValidationError, UpstreamAPIError
from app.nebius_client import NebiusSummarizer
from app.prompt_builder import PromptBuilder
from app.sanitizer import OutputSanitizer


def configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s level=%(levelname)s logger=%(name)s msg=%(message)s",
    )


def create_app(
    settings: Settings | None = None,
    github_client: GitHubClient | None = None,
    summarizer: NebiusSummarizer | None = None,
) -> FastAPI:
    configure_logging()
    app = FastAPI(title="Nebius Academy Summarizer", version="1.0.0")

    runtime_settings = settings or Settings.from_env()
    app.state.settings = runtime_settings

    sanitizer = OutputSanitizer()
    fallback = FallbackSummarizer()
    prompt_builder = PromptBuilder()

    app.state.github_client = github_client or GitHubClient(runtime_settings)
    app.state.summarizer = summarizer or NebiusSummarizer(
        settings=runtime_settings,
        sanitizer=sanitizer,
        fallback=fallback,
        prompt_builder=prompt_builder,
    )

    app.include_router(router)

    @app.get("/healthz")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.exception_handler(RepositoryValidationError)
    async def repository_validation_error_handler(_: Request, exc: RepositoryValidationError) -> JSONResponse:
        return JSONResponse(status_code=400, content={"status": "error", "message": str(exc)})

    @app.exception_handler(UpstreamAPIError)
    async def upstream_error_handler(_: Request, exc: UpstreamAPIError) -> JSONResponse:
        return JSONResponse(status_code=502, content={"status": "error", "message": str(exc)})

    @app.exception_handler(Exception)
    async def unexpected_error_handler(_: Request, exc: Exception) -> JSONResponse:
        logging.getLogger("app.main").exception("Unhandled server exception: %s", exc)
        return JSONResponse(status_code=500, content={"status": "error", "message": "Internal server error."})

    return app


app = create_app()
