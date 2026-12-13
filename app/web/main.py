"""La app web: FastAPI con plantillas Jinja2 y HTMX (incluido en static/vendor, sin CDN).

`create_app` recibe el Store, la cola y el contador de intentos ya hechos (las pruebas los inyectan). Lo que
no viene inyectado lo abre el lifespan: el Store de Postgres y un pool de arq en Redis, que también lleva el
contador de intentos por IP. Las rutas viven en un módulo por área (el admin en `app.web.admin`, el reporte del
cliente en `app.web.report`, el sitio público en `app.web.public`, el estudio en `app.web.study`, el tablero de
feedback en `app.web.feedback` y su captcha en `app.web.altcha`) y comparten los ayudantes de `app.web.common`.
"""
from __future__ import annotations

import logging
import mimetypes
from collections.abc import AsyncIterator, Mapping
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path

import jinja2
from arq import create_pool
from arq.connections import RedisSettings
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware

from app.config import Settings, get_settings
from app.queue import ArqQueue, Queue
from app.report import pct
from app.store import Store
from app.web.admin import admin_router, auth_router
from app.web.altcha import altcha_router
from app.web.common import render
from app.web.feedback import IDEA_STATUS_LABELS, feedback_router
from app.web.formatting import pct_interval, pts, pts_interval, pvalue, rho, verdict
from app.web.public import public_router
from app.web.report import report_router
from app.web.security import Hits, MemoryHits, NoStoreAdmin, RedisHits, csrf_token
from app.web.study import study_router

WEB_DIR = Path(__file__).parent
log = logging.getLogger(__name__)
# Las fuentes del sitio (static/fonts) son woff2. Python 3.12, el de la imagen, no siempre conoce el tipo: sin esto
# StaticFiles las mandaría como text/plain o application/octet-stream.
mimetypes.add_type("font/woff2", ".woff2")

STATUS_LABELS = {"queued": "Queued", "running": "Running", "done": "Done", "error": "Error",
                 "paused_budget": "Paused: spending cap"}
# Las páginas de error dicen el código y uno de estos mensajes fijos; nunca datos de la petición ni detalles.
ERROR_MESSAGES = {400: "The request was not valid.", 401: "Log in to continue.",
                  403: "This form expired. Reload the page and try again.", 404: "Not found.",
                  429: "Too many attempts. Wait a minute and try again."}


def _error_page(request: Request, status_code: int, headers: Mapping[str, str] | None = None) -> Response:
    message = ERROR_MESSAGES.get(status_code, "Something went wrong.")
    return render(request, "error.html", {"status_code": status_code, "message": message}, status_code=status_code,
                  headers=headers)


async def _http_error(request: Request, exc: StarletteHTTPException) -> Response:
    """Errores HTTP en HTML, con las cabeceras de la excepción (Retry-After, HX-Redirect, Location)."""
    if exc.status_code < 400:  # el 303 de require_admin: una redirección no lleva página
        return Response(status_code=exc.status_code, headers=exc.headers)
    return _error_page(request, exc.status_code, exc.headers)


async def _invalid_request(request: Request, exc: RequestValidationError) -> Response:
    """Lo que FastAPI respondería con 422 y el detalle en JSON: 400 con el mensaje fijo."""
    return _error_page(request, 400)


async def _server_error(request: Request, exc: Exception) -> Response:
    """Cualquier otra excepción: la página de error en HTML (500, sin detalles) y el traceback al registro.

    Lo que se registra es el método, la plantilla de la ruta (`/r/{token}`) y el traceback; nunca la ruta pedida, que
    en `/r/...` lleva el enlace secreto del reporte, ni el cuerpo de la petición ni sus cabeceras, que en
    `POST /waitlist` llevan el correo de la persona.
    """
    route = getattr(request.scope.get("route"), "path", "<unmatched>")
    log.error("Unhandled error in %s %s", request.method, route, exc_info=exc)
    return _error_page(request, 500)


def create_app(settings: Settings | None = None, *, store: Store | None = None, queue: Queue | None = None,
               hits: Hits | None = None) -> FastAPI:
    settings = settings or get_settings()
    if hits is None and queue is not None:
        hits = MemoryHits()  # con la cola inyectada no se abre Redis: el contador vive en memoria

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        async with AsyncExitStack() as stack:
            if app.state.store is None:
                app.state.store = await Store.open(settings.database_url)
                stack.push_async_callback(app.state.store.close)
                await app.state.store.apply_schema()
            if app.state.queue is None:
                pool = await create_pool(RedisSettings.from_dsn(settings.redis_url))
                stack.push_async_callback(pool.aclose)
                app.state.queue = ArqQueue(pool)
                if app.state.hits is None:
                    app.state.hits = RedisHits(pool)  # ArqRedis es un redis.asyncio.Redis
            yield

    # Sin /docs ni /openapi.json: la app sirve páginas, no una API, y Swagger UI se carga de un CDN.
    app = FastAPI(title=settings.product_name, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings = settings
    app.state.store, app.state.queue, app.state.hits = store, queue, hits
    # autoescape=True en toda plantilla (Starlette solo escapa las .html, .htm y .xml).
    templates = Jinja2Templates(env=jinja2.Environment(loader=jinja2.FileSystemLoader(WEB_DIR / "templates"),
                                                       autoescape=True))
    templates.env.globals.update(product_name=settings.product_name, csrf_token=csrf_token,
                                 status_labels=STATUS_LABELS, idea_status_labels=IDEA_STATUS_LABELS)
    # Los formatos de las cifras (R52) y de las etiquetas (R64), los mismos en el reporte, la metodología y el estudio.
    templates.env.filters.update(pct=pct, pts=pts, pts_interval=pts_interval, pct_interval=pct_interval,
                                 pvalue=pvalue, rho=rho, verdict=verdict)
    app.state.templates = templates

    app.add_middleware(SessionMiddleware, secret_key=settings.secret_key,
                       https_only=settings.environment == "prod", same_site="lax")
    app.add_middleware(NoStoreAdmin)
    app.add_exception_handler(StarletteHTTPException, _http_error)
    app.add_exception_handler(RequestValidationError, _invalid_request)
    app.add_exception_handler(Exception, _server_error)
    app.mount("/static", StaticFiles(directory=WEB_DIR / "static"), name="static")

    # También HEAD: un monitor de disponibilidad o `curl -I` lo usan, y un 405 parecería una caída.
    @app.api_route("/healthz", methods=["GET", "HEAD"])
    def healthz() -> dict[str, bool]:
        return {"ok": True}

    app.include_router(auth_router)
    app.include_router(admin_router)
    app.include_router(report_router)
    app.include_router(public_router)
    app.include_router(study_router)
    app.include_router(altcha_router)
    app.include_router(feedback_router)
    return app
