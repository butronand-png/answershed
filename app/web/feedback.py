"""El tablero de feedback público: `GET /feedback` (las ideas aprobadas) y `POST /feedback/ideas` (proponer una).

Sin cuentas ni sesión, como la lista de espera: el formulario no lleva token CSRF y lo protegen la comprobación del
origen, un límite de envíos por red, el campo trampa y el captcha ALTCHA autoalojado (`app.web.altcha`). Una idea
nueva entra `pending` y no se ve hasta que el admin la aprueba. El texto de una idea se muestra siempre como texto
plano (el autoescape de Jinja, nunca `|safe`) y una URL nunca se vuelve enlace. El correo de quien propone nunca
sale en una página pública. Ninguna respuesta pone cookies.
"""
from __future__ import annotations

import hashlib
from collections.abc import Mapping
from typing import Annotated, Any

from fastapi import APIRouter, Form, Request
from fastapi.responses import Response

from app.store import PUBLIC_IDEA_STATUSES
from app.web.altcha import verify_altcha
from app.web.common import hits_of, render, settings_of, store_of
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


def _ip_hash(request: Request) -> str:
    return hashlib.sha256((settings_of(request).secret_key + client_ip(request)).encode()).hexdigest()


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
    return await _board(request, sort=sort if sort in SORTS else "top",
                        status=status if status in PUBLIC_IDEA_STATUSES else None)


def _normalize_body(body: str) -> str:
    """Los saltos de línea de una caja de texto llegan como CRLF (o CR suelto): se guardan como `\\n`."""
    return body.replace("\r\n", "\n").replace("\r", "\n").strip()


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
    if _has_control_chars(title):
        return await invalid(TITLE_CHARS_MESSAGE)
    if not TITLE_MIN <= len(title) <= TITLE_MAX:
        return await invalid(TITLE_MESSAGE)
    if _has_control_chars(body.replace("\n", "")):
        return await invalid(BODY_CHARS_MESSAGE)
    if len(body) > BODY_MAX:
        return await invalid(BODY_MESSAGE)
    await store_of(request).add_idea(title=title, body=body, email=email, consent_text=FEEDBACK_CONSENT_TEXT,
                                     ip_hash=ip_hash)
    return render(request, "feedback_done.html")
