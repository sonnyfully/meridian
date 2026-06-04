"""FastAPI application entrypoint for the Meridian backend."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Response, status
from fastapi.middleware.cors import CORSMiddleware

from pm_options_api.deps import ApiSettings, create_runtime
from pm_options_api.routes.contracts import router as contracts_router
from pm_options_api.routes.events import router as events_router
from pm_options_api.routes.options import router as options_router
from pm_options_api.routes.paper_trading import router as paper_router
from pm_options_api.routes.simulation import router as simulation_router
from pm_options_api.routes.vol_surface import router as vol_surface_router
from pm_options_api.ws.alerts import router as alerts_ws_router
from pm_options_api.ws.paper_book import router as paper_book_ws_router
from pm_options_api.ws.paper_events import router as paper_ws_router
from pm_options_api.ws.price_stream import router as ws_router


def create_app(
    settings: ApiSettings | None = None,
    *,
    engine=None,
) -> FastAPI:
    runtime = create_runtime(settings=settings, engine=engine)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.runtime = runtime
        await runtime.market_service.start()
        try:
            yield
        finally:
            await runtime.market_service.stop()

    app = FastAPI(title="Meridian API", version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(runtime.settings.cors_origins),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/healthz")
    async def healthz() -> dict[str, bool]:
        return {"ok": True}

    @app.get("/readyz")
    async def readyz(response: Response) -> dict[str, bool]:
        if runtime.market_service.ready:
            return {"ok": True}
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"ok": False}

    app.include_router(contracts_router)
    app.include_router(options_router)
    app.include_router(vol_surface_router)
    app.include_router(events_router)
    app.include_router(simulation_router)
    app.include_router(paper_router)
    app.include_router(ws_router)
    app.include_router(alerts_ws_router)
    app.include_router(paper_book_ws_router)
    app.include_router(paper_ws_router)
    return app


app = create_app()
