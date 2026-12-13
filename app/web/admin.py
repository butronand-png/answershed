"""El admin: acceso (`auth_router`), experimentos (`admin_router`): lista, formulario con estimación, progreso,
reanudar, cancelar, publicar y CSV; y la moderación del tablero de feedback. Todo bajo /admin; solo el acceso queda
abierto sin sesión de admin."""
from __future__ import annotations

import secrets
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse, Response
from pydantic import BaseModel

from app.config import Settings
from app.countries import DEFAULT_SEARCH_COUNTRY, SEARCH_COUNTRIES, search_location
from app.demo import load_demo
from app.inputs import ExperimentInputs, validate_experiment_inputs
from app.pricing import estimate_experiment_runs
from app.queue import create_and_enqueue
from app.store import CANCELLABLE, PUBLIC_IDEA_STATUSES
from app.study import is_publishable
from app.web.common import hits_of, queue_of, render, runs_csv_response, see_other, settings_of, store_of
from app.web.feedback import BIGINT_MAX, BODY_MAX, TITLE_MAX, TITLE_MIN, _normalize_body, idea_text_error
from app.web.security import (check_password, client_ip, end_session, is_admin, require_admin, start_admin_session,
                              verify_csrf)

LOGIN_LIMIT, LOGIN_WINDOW_S = 10, 60  # más de 10 intentos por minuto desde una IP: 429
FORM_ID_WINDOW_S = 3600  # un form_id lanza un solo experimento; otro envío con él en esta hora no lanza nada
SPEND_NOT_CONFIRMED = "Please confirm the spend to launch a live experiment."
STOPPED = ("done", "error", "paused_budget")  # el progreso deja de actualizarse
RESUMABLE = ("paused_budget", "error")
NOT_LISTED = ("Not listed: only study experiments (created by scripts.create_study, with no sources and the baseline "
              "leader as the analyzed brand) can be listed in the study.")


# --- Acceso ---

auth_router = APIRouter(prefix="/admin")


def _login_page(request: Request, error: str | None = None, *, status_code: int = 200) -> Response:
    return render(request, "admin/login.html",
                  {"error": error, "login_enabled": bool(settings_of(request).admin_password)}, status_code=status_code)


@auth_router.get("/login")
async def login_form(request: Request) -> Response:
    if is_admin(request):
        return see_other("/admin")
    return _login_page(request)


@auth_router.post("/login")
async def login(request: Request, password: Annotated[str, Form()] = "", csrf: Annotated[str, Form()] = "") -> Response:
    # Cada POST cuenta, aunque traiga mal el token: el límite va antes que todo.
    if not await hits_of(request).hit(f"login:{client_ip(request)}", LOGIN_LIMIT, LOGIN_WINDOW_S):
        response = _login_page(request, "Too many attempts. Wait a minute and try again.", status_code=429)
        response.headers["Retry-After"] = str(LOGIN_WINDOW_S)
        return response
    verify_csrf(request, csrf)
    if not check_password(password, settings_of(request).admin_password):
        return _login_page(request, "Wrong password.", status_code=401)
    start_admin_session(request)
    return see_other("/admin")


@auth_router.post("/logout")
async def logout(request: Request, csrf: Annotated[str, Form()] = "") -> Response:
    verify_csrf(request, csrf)
    end_session(request)
    return see_other("/admin/login")


# --- Admin ---

admin_router = APIRouter(prefix="/admin", dependencies=[Depends(require_admin)])


async def _page(request: Request, name: str, context: dict[str, Any] | None = None, *,
                status_code: int = 200) -> Response:
    """Una página completa del admin: suma a su contexto las ideas por moderar, que la navegación muestra como
    "Feedback (N)". Los fragmentos de htmx (estimación, progreso) no llevan navegación ni hacen la consulta."""
    pending = await store_of(request).count_pending_ideas()
    return render(request, name, {**(context or {}), "pending_ideas": pending}, status_code=status_code)


class ExperimentForm(BaseModel):
    """El formulario de un experimento tal como llega. Todo campo tiene default: si faltara uno, FastAPI cortaría
    con su error de validación antes de revisar el token (403) o de validar con el mensaje para el usuario (400)."""

    csrf: str = ""
    form_id: str = ""
    query: str = ""
    brand: str = ""
    aliases: str = ""
    competitors: str = ""
    sources: str = ""
    country: str = DEFAULT_SEARCH_COUNTRY  # el <select> siempre manda uno; sin el campo, el de siempre
    confirm_spend: str = ""  # la casilla del modo live; el navegador la manda solo marcada


def _validate(settings: Settings, form: ExperimentForm) -> ExperimentInputs:
    return validate_experiment_inputs(query=form.query, brand=form.brand, aliases_text=form.aliases,
                                      competitors_text=form.competitors, sources_text=form.sources, settings=settings,
                                      country=form.country)


def _estimate_context(settings: Settings, form: ExperimentForm | None) -> dict[str, Any]:
    """Lo que necesita `_estimate.html`: corridas y costo, o el mensaje de validación (sin form: aún nada)."""
    context: dict[str, Any] = {"engine_mode": settings.engine_mode, "max_experiment_usd": settings.max_experiment_usd,
                               "estimate": None, "estimate_error": None}
    if form is None:
        return context
    try:
        inputs = _validate(settings, form)
    except ValueError as e:
        return {**context, "estimate_error": str(e)}
    runs = estimate_experiment_runs(len(inputs.sources), n_b0=settings.n_b0, n_sb=settings.n_sb,
                                    n_arm=settings.n_arm)
    return {**context, "estimate": {"runs": runs, "cost_usd": inputs.est_cost_usd, "study": not inputs.sources}}


def _recorded_demo(settings: Settings) -> dict | None:
    """El `demo.json` de la grabación, solo en modo replay."""
    return load_demo(settings) if settings.engine_mode == "replay" else None


def _demo_form(demo: dict) -> ExperimentForm:
    """Las entradas de la demo en el formulario: fuentes por línea; alias y competidores separados por comas."""
    def text(value: Any) -> str:
        return value if isinstance(value, str) else ""

    def joined(value: Any, sep: str) -> str:
        return sep.join(x for x in value if isinstance(x, str)) if isinstance(value, list) else ""

    return ExperimentForm(query=text(demo.get("query")), brand=text(demo.get("brand")),
                          aliases=joined(demo.get("brand_aliases"), ", "),
                          competitors=joined(demo.get("competitors"), ", "), sources=joined(demo.get("sources"), "\n"))


async def _new_page(request: Request, form: ExperimentForm, *, estimate_form: ExperimentForm | None = None,
                    form_id: str | None = None, error: str | None = None, status_code: int = 200) -> Response:
    """El formulario, con un form_id nuevo en cada página (o el que se pide conservar): con él, el formulario
    lanza un solo experimento."""
    settings = settings_of(request)
    return await _page(request, "admin/new.html",
                       {"form": form, "form_id": form_id or secrets.token_urlsafe(16), "error": error,
                        "demo_available": _recorded_demo(settings) is not None, "countries": SEARCH_COUNTRIES,
                        **_estimate_context(settings, estimate_form)}, status_code=status_code)


async def _experiment_or_404(request: Request, exp_id: int) -> dict:
    exp = await store_of(request).get_experiment(exp_id)
    if exp is None:
        raise HTTPException(404, "Experiment not found")
    return exp


async def _status_context(request: Request, exp: dict) -> dict[str, Any]:
    """Lo que necesitan `_progress.html` y la página del experimento: avance, si sigue consultando, qué acciones caben
    en el estado, si se puede listar en el estudio (R90) y desde qué país busca."""
    status = exp["status"]
    return {"exp": exp, "progress": await store_of(request).progress(exp["id"]), "polling": status not in STOPPED,
            "can_resume": status in RESUMABLE, "can_cancel": status in CANCELLABLE,
            "can_list": is_publishable(exp), "search_location": search_location(exp["search_country"])}


def _back_to(exp_id: int) -> RedirectResponse:
    return see_other(f"/admin/experiments/{exp_id}")


@admin_router.get("")
async def experiment_list(request: Request, duplicate: bool = False) -> Response:
    """Con `duplicate=1` llega el envío repetido de un formulario que ya lanzó su experimento: se avisa."""
    return await _page(request, "admin/list.html",
                       {"experiments": await store_of(request).list_experiments(), "duplicate": duplicate})


@admin_router.get("/new")
async def new_experiment(request: Request, demo: bool = False) -> Response:
    recorded = _recorded_demo(settings_of(request)) if demo else None
    if recorded is None:
        return await _new_page(request, ExperimentForm())
    form = _demo_form(recorded)
    return await _new_page(request, form, estimate_form=form)


@admin_router.post("/estimate")
async def estimate(request: Request, form: Annotated[ExperimentForm, Form()]) -> Response:
    """Fragmento de htmx. Un error de validación va en el fragmento con 200: htmx no pega respuestas 4xx."""
    verify_csrf(request, form.csrf)
    return render(request, "admin/_estimate.html", _estimate_context(settings_of(request), form))


@admin_router.post("/experiments")
async def create_experiment(request: Request, form: Annotated[ExperimentForm, Form()]) -> Response:
    verify_csrf(request, form.csrf)
    settings, store = settings_of(request), store_of(request)
    try:
        inputs = _validate(settings, form)
    except ValueError as e:
        return await _new_page(request, form, error=str(e), status_code=400)
    if settings.engine_mode == "live" and not form.confirm_spend:
        # Como el --yes-spend del CLI. Antes de reclamar el form_id: la misma página se corrige y se vuelve a enviar.
        return await _new_page(request, form, form_id=form.form_id, error=SPEND_NOT_CONFIRMED, status_code=400)
    if not form.form_id:
        return await _new_page(request, form, error="The form is out of date. Check the inputs and launch again.",
                               status_code=400)
    # Un doble clic manda dos POST con el mismo form_id: solo el primero lo reclama (INCR de Redis es atómico).
    # El token CSRF no sirve de llave porque es el mismo en toda la sesión.
    if not await hits_of(request).hit(f"create:{form.form_id}", 1, FORM_ID_WINDOW_S):
        return see_other("/admin?duplicate=1")
    exp_id, _, _ = await create_and_enqueue(store, queue_of(request), settings, inputs)
    return _back_to(exp_id)


@admin_router.get("/experiments/{exp_id}")
async def experiment_detail(request: Request, exp_id: int) -> Response:
    exp = await _experiment_or_404(request, exp_id)
    return await _page(request, "admin/detail.html", await _status_context(request, exp))


@admin_router.get("/experiments/{exp_id}/progress")
async def experiment_progress(request: Request, exp_id: int) -> Response:
    exp = await _experiment_or_404(request, exp_id)
    return render(request, "admin/_progress.html", await _status_context(request, exp))


@admin_router.post("/experiments/{exp_id}/resume")
async def resume_experiment(request: Request, exp_id: int, csrf: Annotated[str, Form()] = "") -> Response:
    verify_csrf(request, csrf)
    settings, store = settings_of(request), store_of(request)
    exp = await _experiment_or_404(request, exp_id)
    if exp["status"] not in RESUMABLE:
        return _back_to(exp_id)
    if exp["engine_mode"] != settings.engine_mode:
        # El worker lo rechazaría (y lo marcaría error): mejor decirlo aquí y no encolarlo.
        notice = (f"Not resumed: this experiment was created in {exp['engine_mode']} mode and this server runs in "
                  f"{settings.engine_mode} mode. Resume it from a server in {exp['engine_mode']} mode.")
        return await _page(request, "admin/detail.html", {**await _status_context(request, exp), "notice": notice},
                           status_code=409)
    await store.requeue(exp_id)
    await queue_of(request).enqueue_experiment(exp_id)
    return _back_to(exp_id)


@admin_router.post("/experiments/{exp_id}/cancel")
async def cancel_experiment(request: Request, exp_id: int, csrf: Annotated[str, Form()] = "") -> Response:
    verify_csrf(request, csrf)
    await _experiment_or_404(request, exp_id)
    # Un solo UPDATE condicional: si terminó (done) o paró entre la página y el clic, no cambia nada.
    await store_of(request).cancel(exp_id)
    return _back_to(exp_id)


@admin_router.post("/experiments/{exp_id}/publish")
async def publish_experiment(request: Request, exp_id: int, csrf: Annotated[str, Form()] = "",
                             public: Annotated[str, Form()] = "") -> Response:
    """La página manda el estado que quiere (public=1 lista, public=0 quita), no un cambio a ciegas: un doble clic o
    una pestaña vieja repiten el mismo estado en vez de regresarlo.

    Solo se lista un experimento del estudio (`is_publishable`, R90), aunque el id llegue a mano; quitar uno siempre
    se puede."""
    verify_csrf(request, csrf)
    exp = await _experiment_or_404(request, exp_id)
    if public not in ("0", "1"):
        raise HTTPException(400, "public must be 0 or 1")
    if public == "1" and not is_publishable(exp):
        return await _page(request, "admin/detail.html",
                           {**await _status_context(request, exp), "notice": NOT_LISTED}, status_code=409)
    await store_of(request).set_public(exp_id, public == "1")
    return _back_to(exp_id)


@admin_router.get("/experiments/{exp_id}/runs.csv")
async def experiment_runs_csv(request: Request, exp_id: int) -> Response:
    exp = await _experiment_or_404(request, exp_id)
    return await runs_csv_response(store_of(request), exp, f"experiment-{exp_id}-runs.csv")


# --- Tablero de feedback ---

FEEDBACK_PATH = "/admin/feedback"


async def _feedback_page(request: Request, *, error: str | None = None, team: dict[str, str] | None = None,
                         status_code: int = 200) -> Response:
    """La moderación: primero las pendientes (con correo), luego las publicadas con su estado y votos; las rechazadas
    no salen. Con un error, el formulario de las ideas del equipo vuelve con lo que se escribió."""
    store = store_of(request)
    return await _page(request, "admin/feedback.html",
                       {"pending": await store.pending_ideas(), "published": await store.published_ideas_admin(),
                        "error": error, "team": team or {"title": "", "body": "", "status": "under_review"},
                        "title_min": TITLE_MIN, "title_max": TITLE_MAX, "body_max": BODY_MAX},
                       status_code=status_code)


async def _idea_or_404(request: Request, idea_id: int) -> dict:
    """Un id fuera de BIGINT no cabe en la columna: 404 sin preguntarle a Postgres, como el voto."""
    idea = await store_of(request).idea(idea_id) if 1 <= idea_id <= BIGINT_MAX else None
    if idea is None:
        raise HTTPException(404, "Idea not found")
    return idea


def _check_public_status(status: str) -> None:
    """El estado llega de un <select> con los estados públicos: otro valor es una petición hecha a mano."""
    if status not in PUBLIC_IDEA_STATUSES:
        raise HTTPException(400, "status must be under_review, planned, in_progress or shipped")


@admin_router.get("/feedback")
async def feedback_admin(request: Request) -> Response:
    return await _feedback_page(request)


@admin_router.post("/feedback/team")
async def add_team_idea(request: Request, csrf: Annotated[str, Form()] = "", title: Annotated[str, Form()] = "",
                        body: Annotated[str, Form()] = "", status: Annotated[str, Form()] = "") -> Response:
    """Una idea del equipo: sin correo, marcada "From the team" y publicada directo (con 0 votos)."""
    verify_csrf(request, csrf)
    _check_public_status(status)
    title, body = title.strip(), _normalize_body(body)
    if (error := idea_text_error(title, body)) is not None:
        return await _feedback_page(request, error=error, team={"title": title, "body": body, "status": status},
                                    status_code=400)
    await store_of(request).add_idea(title=title, body=body, email=None, consent_text=None, ip_hash=None,
                                     from_team=True, status=status)
    return see_other(FEEDBACK_PATH)


@admin_router.post("/feedback/{idea_id}/approve")
async def approve_idea(request: Request, idea_id: int, csrf: Annotated[str, Form()] = "") -> Response:
    """Solo una pendiente pasa a `under_review`: una pestaña vieja o un doble clic no regresan una idea que ya cambió
    de estado."""
    verify_csrf(request, csrf)
    idea = await _idea_or_404(request, idea_id)
    if idea["status"] == "pending":
        await store_of(request).set_idea_status(idea_id, "under_review")
    return see_other(FEEDBACK_PATH)


@admin_router.post("/feedback/{idea_id}/reject")
async def reject_idea(request: Request, idea_id: int, csrf: Annotated[str, Form()] = "") -> Response:
    """La idea queda `rejected`: oculta en /feedback y en el admin. Sus votos se quedan, por si se corrige."""
    verify_csrf(request, csrf)
    await _idea_or_404(request, idea_id)
    await store_of(request).set_idea_status(idea_id, "rejected")
    return see_other(FEEDBACK_PATH)


@admin_router.post("/feedback/{idea_id}/status")
async def change_idea_status(request: Request, idea_id: int, csrf: Annotated[str, Form()] = "",
                             status: Annotated[str, Form()] = "") -> Response:
    verify_csrf(request, csrf)
    await _idea_or_404(request, idea_id)
    _check_public_status(status)
    await store_of(request).set_idea_status(idea_id, status)
    return see_other(FEEDBACK_PATH)


@admin_router.post("/feedback/{idea_id}/edit")
async def edit_idea(request: Request, idea_id: int, csrf: Annotated[str, Form()] = "",
                    title: Annotated[str, Form()] = "", body: Annotated[str, Form()] = "") -> Response:
    """Corregir el título o la descripción (por ejemplo, para quitar datos personales), con las reglas del formulario
    público."""
    verify_csrf(request, csrf)
    await _idea_or_404(request, idea_id)
    title, body = title.strip(), _normalize_body(body)
    if (error := idea_text_error(title, body)) is not None:
        return await _feedback_page(request, error=f"Idea #{idea_id}: {error}", status_code=400)
    await store_of(request).update_idea(idea_id, title=title, body=body)
    return see_other(FEEDBACK_PATH)


@admin_router.post("/feedback/{idea_id}/delete")
async def delete_idea(request: Request, idea_id: int, csrf: Annotated[str, Form()] = "") -> Response:
    """Borra la idea y sus votos. Borrar una que ya no existe (el segundo POST de un doble clic) no es un error."""
    verify_csrf(request, csrf)
    if 1 <= idea_id <= BIGINT_MAX:
        await store_of(request).delete_idea(idea_id)
    return see_other(FEEDBACK_PATH)
