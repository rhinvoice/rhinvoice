"""FastAPI application factory."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import APIRouter, FastAPI, status
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException

from rhinvoice.api.errors import register_error_handlers
from rhinvoice.api.idempotency import IdempotencyMiddleware
from rhinvoice.api.middleware import BodyLimitMiddleware, SecurityMiddleware
from rhinvoice.api.rate_limit import ClientLimits
from rhinvoice.api.routers import (
    articles,
    auth,
    backup,
    company,
    currencies,
    customers,
    demo,
    documents,
    dunning,
    e_invoices,
    exports,
    imports,
    mail,
    numbering,
    onboarding,
    print_layout,
    recurring,
    reference,
    support,
    tax_rates,
    texts,
    units,
    updates,
)
from rhinvoice.api.schemas import ApiModel
from rhinvoice.infrastructure.db.uow import database_is_reachable

if TYPE_CHECKING:
    from pathlib import Path

    from fastapi.routing import APIRoute

    from rhinvoice.api.container import Container

API_ROUTERS: tuple[APIRouter, ...] = (
    auth.router,
    backup.router,
    company.router,
    currencies.router,
    customers.router,
    articles.router,
    demo.router,
    numbering.router,
    onboarding.router,
    print_layout.router,
    tax_rates.router,
    units.router,
    documents.router,
    dunning.router,
    e_invoices.router,
    exports.router,
    imports.router,
    mail.router,
    recurring.router,
    reference.router,
    support.router,
    texts.router,
    updates.router,
)


class Health(ApiModel):
    status: str
    database: str


def operation_id(route: APIRoute) -> str:
    """Stable, readable operation ids such as ``auth_login`` for the generated client."""
    prefix = str(route.tags[0]) if route.tags else "default"
    return f"{prefix}_{route.name}"


def create_app(container: Container) -> FastAPI:
    app = FastAPI(
        title="Rhinvoice",
        version="0.8.0",
        summary="Self-hosted invoicing for CH, LI, DE and AT",
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
        generate_unique_id_function=operation_id,
    )
    app.state.container = container
    settings = container.settings
    # Innermost: the body it holds to identify a request was counted by BodyLimitMiddleware.
    app.add_middleware(IdempotencyMiddleware, container=container)
    # Inside SecurityMiddleware (added later), so that its 413 carries the security headers.
    app.add_middleware(BodyLimitMiddleware, demo=settings.demo)
    app.add_middleware(
        SecurityMiddleware,
        demo=settings.demo,
        resetting=container.demo_reset.is_set,
        limits=ClientLimits.default(demo=settings.demo),
        local_port=settings.local_port,
    )
    register_error_handlers(app)

    @app.get(
        "/api/health",
        tags=["system"],
        response_model=Health,
        responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"model": Health}},
    )
    def health() -> JSONResponse:
        """Liveness and readiness: the app is up and the database answers."""
        database_ok = database_is_reachable(container.engine)
        body = Health(
            status="ok" if database_ok else "degraded",
            database="ok" if database_ok else "unreachable",
        )
        return JSONResponse(
            status_code=status.HTTP_200_OK if database_ok else status.HTTP_503_SERVICE_UNAVAILABLE,
            content=body.model_dump(),
        )

    for router in API_ROUTERS:
        app.include_router(router)

    static_dir = settings.static_dir
    if static_dir is not None:
        _mount_frontend(app, static_dir)
    return app


def _mount_frontend(app: FastAPI, static_dir: Path) -> None:
    """Serve the built single page app; unknown paths fall back to index.html."""
    index = static_dir / "index.html"
    app.mount("/assets", StaticFiles(directory=static_dir / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        if path == "api" or path.startswith("api/"):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")
        candidate = (static_dir / path).resolve()
        if path and candidate.is_file() and candidate.is_relative_to(static_dir.resolve()):
            return FileResponse(candidate)
        return FileResponse(index, headers={"Cache-Control": "no-cache"})
