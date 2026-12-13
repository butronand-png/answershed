"""El tablero de feedback público: `GET /feedback` (las ideas aprobadas), `POST /feedback/ideas` (proponer una) y
`POST /feedback/ideas/{id}/vote` (votar, un interruptor).

Sin cuentas ni sesión, como la lista de espera: el formulario no lleva token CSRF y lo protegen la comprobación del
origen, un límite de envíos por red, el campo trampa y el captcha ALTCHA autoalojado (`app.web.altcha`). Una idea
nueva entra `pending` y no se ve hasta que el admin la aprueba. El texto de una idea se muestra siempre como texto
plano (el autoescape de Jinja, nunca `|safe`) y una URL nunca se vuelve enlace. El correo de quien propone nunca
sale en una página pública. Ninguna respuesta pone cookies.

Un voto por navegador: `static/feedback.js` guarda un UUID aleatorio en `localStorage` (no es una cookie) y lo manda
en el campo `voter` de cada voto; aquí solo se guarda su hash. Sin JavaScript no hay token y el voto cuenta por red.
"""
from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping
from typing import Annotated, Any

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import JSONResponse, Response

from app.store import PUBLIC_IDEA_STATUSES
from app.web.altcha import verify_altcha
from app.web.common import hits_of, render, see_other, settings_of, store_of
from app.web.public import EMAIL, EMAIL_MAX, EMAIL_MESSAGE, _has_control_chars, _printable, _same_origin
from app.web.security import client_ip

feedback_router = APIRouter()

FEEDBACK_CONSENT_TEXT = "I agree to be contacted about this idea and accept the privacy notice."
# Las etiquetas de los estados públicos, en el orden de los filtros. El admin (Tarea 5) usa las mismas.
IDEA_STATUS_LABELS = {"under_review": "Under review", "planned": "Planned", "in_progress": "In progress",
                      "shipped": "Shipped"}
SORTS = ("top", "new")
TITLE_MIN, TITLE_MAX, BODY_MAX = 4, 90, 1000
# Envíos por red y ventana: los mismos 20 que la lista de espera, porque en el salón todos comparten la red. Todo
# POST cuenta, sea bueno o no.
IDEA_LIMIT = 20
IDEA_WINDOW_S = 3600
LIMIT_MESSAGE = "Too many ideas from your network right now. Please try again later."
ORIGIN_MESSAGE = "Please use the form on this site."
CAPTCHA_MESSAGE = "Please complete the check and try again."
CONSENT_MESSAGE = "Please accept the privacy notice"
TITLE_MESSAGE = f"Title must be {TITLE_MIN} to {TITLE_MAX} characters."
TITLE_CHARS_MESSAGE = "Please enter a valid title."
BODY_MESSAGE = f"Description must be at most {BODY_MAX:,} characters."
BODY_CHARS_MESSAGE = "Please enter a valid description."
# Votos por red y ventana: un salón entero detrás de una red vota varias ideas cada quien. Todo POST de voto cuenta.
VOTE_LIMIT = 300
VOTE_WINDOW_S = 3600
VOTE_LIMIT_MESSAGE = "Too many votes from your network right now. Please try again later."
# El token de votante: el UUID de `crypto.randomUUID()`, que siempre sale en minúsculas. Con fullmatch (no `$`, que
# deja pasar un salto de línea al final).
VOTER = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
BIGINT_MAX = 2**63 - 1  # un id más grande no cabe en la columna: se responde 404 sin preguntarle a Postgres


def _ip_hash(request: Request) -> str:
    return hashlib.sha256((settings_of(request).secret_key + client_ip(request)).encode()).hexdigest()


def _voter_hash(request: Request, voter: str) -> str:
    """El votante: el hash del token del navegador o, sin token, el de la red. El sufijo `:vote` lo separa del hash de
    red de los límites, así que uno no se puede cruzar con el otro."""
    return hashlib.sha256((settings_of(request).secret_key + (voter or client_ip(request)) + ":vote").encode()
                          ).hexdigest()


def _check_voter(voter: str) -> None:
    """Un token con otro formato no lo mandó feedback.js: 400 con la página de error de siempre."""
    if voter and not VOTER.fullmatch(voter):
        raise HTTPException(400)


def _view(sort: str, status: str) -> tuple[str, str | None]:
    """El orden y el filtro de una vista del tablero, ya comprobados: un valor desconocido (o un estado no público,
    como `pending`) vale lo de omisión, no es un error. Solo estos valores llegan a una URL."""
    return (sort if sort in SORTS else "top"), (status if status in PUBLIC_IDEA_STATUSES else None)


async def _board(request: Request, *, sort: str = "top", status: str | None = None, error: str | None = None,
                 title: str = "", body: str = "", email: str = "", status_code: int = 200,
                 headers: Mapping[str, str] | None = None) -> Response:
    """La página del tablero: las ideas públicas con el orden y el filtro dados, y el formulario.

    Con un error, el formulario vuelve con el mensaje y lo que escribió la persona (la plantilla lo escapa; los
    caracteres de control no se devuelven, salvo los saltos de línea de la descripción).
    """
    ideas = await store_of(request).public_ideas(sort=sort, status=status)
    context: dict[str, Any] = {
        "ideas": ideas, "sort": sort, "status": status, "sorts": SORTS, "consent_text": FEEDBACK_CONSENT_TEXT,
        "error": error, "title": _printable(title), "email": _printable(email),
        "body": "\n".join(_printable(line) for line in body.split("\n")),
        "title_min": TITLE_MIN, "title_max": TITLE_MAX, "body_max": BODY_MAX,
    }
    return render(request, "feedback.html", context, status_code=status_code, headers=headers)


@feedback_router.get("/feedback")
async def feedback(request: Request, sort: str = "top", status: str = "") -> Response:
    """Un orden o un estado desconocido (o no público, como `pending`) vale lo de omisión: no es un error."""
    sort, checked = _view(sort, status)
    return await _board(request, sort=sort, status=checked)


def _normalize_body(body: str) -> str:
    """Los saltos de línea de una caja de texto llegan como CRLF (o CR suelto): se guardan como `\\n`."""
    return body.replace("\r\n", "\n").replace("\r", "\n").strip()


def idea_text_error(title: str, body: str) -> str | None:
    """Las reglas del título y la descripción de una idea, ya sin espacios en los extremos y con la descripción
    normalizada (`_normalize_body`): el mensaje del primer error, o None. Las usan el formulario público y el admin
    (editar y las ideas del equipo). Cada longitud cuenta caracteres, no bytes."""
    if _has_control_chars(title):
        return TITLE_CHARS_MESSAGE
    if not TITLE_MIN <= len(title) <= TITLE_MAX:
        return TITLE_MESSAGE
    if _has_control_chars(body.replace("\n", "")):
        return BODY_CHARS_MESSAGE
    if len(body) > BODY_MAX:
        return BODY_MESSAGE
    return None


@feedback_router.post("/feedback/ideas")
async def submit_idea(request: Request, title: Annotated[str, Form()] = "", body: Annotated[str, Form()] = "",
                      email: Annotated[str, Form()] = "", consent: Annotated[str, Form()] = "",
                      leave_blank: Annotated[str, Form()] = "", altcha: Annotated[str, Form()] = "") -> Response:
    """Orden fijo, el de la lista de espera: el origen, el límite (todo POST cuenta), la trampa, el captcha, y luego el
    consentimiento, el correo, el título y la descripción.

    El origen va primero para que un sitio ajeno no gaste los envíos de quien lo visita, y el captcha va después de
    la trampa para que un programa no gaste un reto. Cada longitud cuenta caracteres, no bytes.
    """
    if not _same_origin(request):  # la página de error de siempre, con su propio mensaje
        return render(request, "error.html", {"status_code": 403, "message": ORIGIN_MESSAGE}, status_code=403)
    ip_hash = _ip_hash(request)
    title, body, email = title.strip(), _normalize_body(body), email.strip().lower()

    async def invalid(message: str, *, status_code: int = 400, headers: Mapping[str, str] | None = None) -> Response:
        return await _board(request, error=message, title=title, body=body, email=email, status_code=status_code,
                            headers=headers)

    if not await hits_of(request).hit(f"feedback-idea:{ip_hash}", IDEA_LIMIT, IDEA_WINDOW_S):
        return await invalid(LIMIT_MESSAGE, status_code=429, headers={"Retry-After": str(IDEA_WINDOW_S)})
    if leave_blank.strip():  # solo un programa llena el campo oculto: se le responde como si hubiera funcionado
        return render(request, "feedback_done.html")
    if not await verify_altcha(request, altcha):
        return await invalid(CAPTCHA_MESSAGE)
    if not consent.strip():
        return await invalid(CONSENT_MESSAGE)
    if len(email) > EMAIL_MAX or _has_control_chars(email) or not EMAIL.fullmatch(email):
        return await invalid(EMAIL_MESSAGE)
    if (text_error := idea_text_error(title, body)) is not None:
        return await invalid(text_error)
    await store_of(request).add_idea(title=title, body=body, email=email, consent_text=FEEDBACK_CONSENT_TEXT,
                                     ip_hash=ip_hash)
    return render(request, "feedback_done.html")


@feedback_router.post("/feedback/ideas/{idea_id}/vote")
async def vote(request: Request, idea_id: int, voter: Annotated[str, Form()] = "",
               sort: Annotated[str, Form()] = "", status: Annotated[str, Form()] = "") -> Response:
    """Orden fijo: el origen, el límite (todo POST cuenta), el token y la idea. Sin captcha: votar es un clic.

    Con HTMX responde solo el botón, con el conteo y si quedó votado; sin JavaScript, 303 de vuelta a la vista de
    donde salió el voto (`sort` y `status`, campos ocultos del formulario: la página manda `Referrer-Policy:
    no-referrer`) y a su tarjeta. Una idea que no existe, pendiente o rechazada es 404; un id que no es número lo
    rechaza FastAPI (400).
    """
    if not _same_origin(request):
        return render(request, "error.html", {"status_code": 403, "message": ORIGIN_MESSAGE}, status_code=403)
    if not await hits_of(request).hit(f"feedback-vote:{_ip_hash(request)}", VOTE_LIMIT, VOTE_WINDOW_S):
        return render(request, "error.html", {"status_code": 429, "message": VOTE_LIMIT_MESSAGE}, status_code=429,
                      headers={"Retry-After": str(VOTE_WINDOW_S)})
    _check_voter(voter)
    if not 1 <= idea_id <= BIGINT_MAX:
        raise HTTPException(404)
    result = await store_of(request).toggle_vote(idea_id, _voter_hash(request, voter))
    if result is None:
        raise HTTPException(404)
    voted, votes = result
    sort, status = _view(sort, status)
    if request.headers.get("hx-request") != "true":
        return see_other(f"/feedback?sort={sort}" + (f"&status={status}" if status else "") + f"#idea-{idea_id}")
    return render(request, "_feedback_idea.html", {"idea": {"id": idea_id, "votes": votes}, "voted": voted,
                                                   "vote_only": True, "sort": sort, "status": status})


@feedback_router.post("/feedback/my-votes")
async def my_votes(request: Request, voter: Annotated[str, Form()] = "") -> Response:
    """Las ideas que votó este navegador, para que feedback.js las marque. Por POST: el token nunca va en la URL."""
    if not _same_origin(request):
        return render(request, "error.html", {"status_code": 403, "message": ORIGIN_MESSAGE}, status_code=403)
    if not voter:
        raise HTTPException(400)
    _check_voter(voter)
    return JSONResponse({"ids": await store_of(request).voted_idea_ids(_voter_hash(request, voter))})
