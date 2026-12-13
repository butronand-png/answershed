"""El sitio público: landing, comparación, "Why Answershed", metodología, privacidad, términos y la lista de espera
(`POST /waitlist`).

Sin cuentas ni sesión: el formulario no lleva token CSRF (R54), y lo protegen un campo trampa, un límite de
intentos por IP y la comprobación de la cabecera `Origin`. De la IP solo se guarda `sha256(SECRET_KEY + ip)`; no es
irreversible para quien tenga la clave (el IPv4 tiene solo 2^32 valores), así que el aviso la llama "hash" y
nunca "irrecuperable".

Lo que el contenedor web apaga para que uvicorn no escriba la IP en claro: `--no-access-log` (las líneas de acceso)
y `--ws none` (los upgrades de WebSocket, que uvicorn registra con la IP por `uvicorn.error`; la app no usa
WebSockets). No apaga nada más: un traceback o un aviso de uvicorn por otra causa sigue yéndose a los logs.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from collections.abc import Mapping
from typing import Annotated, Any
from urllib.parse import urlsplit

from fastapi import APIRouter, Form, Request
from fastapi.responses import Response

from app.report import LABEL_MOVES, LABEL_NONE, LABEL_POSSIBLE
from app.web.common import hits_of, render, settings_of, store_of
from app.web.security import client_ip

public_router = APIRouter()

CONSENT_TEXT = "I agree to be contacted about this product and accept the privacy notice."
EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
EMAIL_MAX = 254
COMPANY_MAX = 120
# Intentos por IP y ventana; cada POST cuenta, sea bueno o no. Son 20 porque todos los que comparten una red (el
# Wi-Fi de la presentación) comparten el contador, y la sexta persona no debe quedarse fuera.
WAITLIST_LIMIT = 20
WAITLIST_WINDOW_S = 3600
LIMIT_MESSAGE = "Too many sign-ups from your network right now. Please try again later."
EMAIL_MESSAGE = "Please enter a valid email address."
COMPANY_MESSAGE = "Please enter a valid company name."
# El 403 de un POST de otro sitio. No usa el mensaje fijo del 403 (el del CSRF del admin: "This form expired").
ORIGIN_MESSAGE = "Please use the sign-up form on this site."
# Las corridas de un experimento: B0 y SB, y `n_arm` por brazo de intervención (fuentes, 4 dosis, 2 placebos y P16).
CLIENT_SOURCES, STUDY_SOURCES, FIXED_ARMS = 10, 5, 7


def _context(request: Request, **extra: Any) -> dict[str, Any]:
    """Lo que comparten las páginas: el correo de contacto (vacío si no está configurado) y el texto del consentimiento."""
    return {"contact_email": settings_of(request).contact_email.strip(), "consent_text": CONSENT_TEXT, **extra}


def _page(request: Request, name: str, **extra: Any) -> Response:
    return render(request, name, _context(request, **extra))


@public_router.get("/")
async def landing(request: Request) -> Response:
    return _page(request, "landing.html", email="", company="", error=None)


@public_router.get("/compare")
async def compare(request: Request) -> Response:
    """La comparación con las herramientas de visibilidad en IA. Todo el contenido está en la plantilla (sin JS)."""
    return _page(request, "compare.html")


@public_router.get("/why-answershed")
async def why(request: Request) -> Response:
    """Cuándo usarnos y cuándo usar otra herramienta (copy-why, spec §5.5). Todo está en la plantilla (sin JS)."""
    return _page(request, "why.html")


@public_router.get("/methodology")
async def methodology(request: Request) -> Response:
    settings = settings_of(request)

    def runs(sources: int) -> int:
        return settings.n_b0 + settings.n_sb + settings.n_arm * (sources + FIXED_ARMS)

    return _page(request, "methodology.html", labels=(LABEL_MOVES, LABEL_POSSIBLE, LABEL_NONE), n_b0=settings.n_b0,
                 n_sb=settings.n_sb, n_arm=settings.n_arm, runs_client=runs(CLIENT_SOURCES),
                 runs_study=runs(STUDY_SOURCES))


@public_router.get("/privacy")
async def privacy(request: Request) -> Response:
    return _page(request, "privacy.html")


@public_router.get("/terms")
async def terms(request: Request) -> Response:
    return _page(request, "terms.html")


def _invalid(request: Request, message: str, email: str, company: str, *, status_code: int = 400,
             headers: Mapping[str, str] | None = None) -> Response:
    """La landing otra vez, con el mensaje y lo que escribió la persona (la plantilla lo escapa; los caracteres de
    control no se devuelven)."""
    email, company = _printable(email), _printable(company)
    return render(request, "landing.html", _context(request, email=email, company=company, error=message),
                  status_code=status_code, headers=headers)


def _has_control_chars(text: str) -> bool:
    return any(unicodedata.category(ch) == "Cc" for ch in text)


def _printable(text: str) -> str:
    return "".join(ch for ch in text if unicodedata.category(ch) != "Cc")


def _same_origin(request: Request) -> bool:
    """Un `Origin` con host se compara con `Host`; un `Origin` ausente o `null` es un origen desconocido.

    Con `Referrer-Policy: no-referrer` (Caddy, R60) el navegador manda `Origin: null` en todo POST de formulario, el del
    propio sitio incluido, así que `null` no se trata como un sitio ajeno. En ese caso, y sin `Origin`, decide
    `Sec-Fetch-Site`: `cross-site` y `same-site` (otro subdominio) se rechazan; `same-origin`, `none` o su ausencia (un
    cliente que no es navegador) pasan.
    """
    if request.headers.get("sec-fetch-site", "").lower() in ("cross-site", "same-site"):
        return False
    origin = request.headers.get("origin")
    if origin is None or origin.strip().lower() == "null":
        return True
    return urlsplit(origin).netloc.lower() == request.headers.get("host", "").lower()


@public_router.post("/waitlist")
async def join_waitlist(request: Request, email: Annotated[str, Form()] = "", company: Annotated[str, Form()] = "",
                        consent: Annotated[str, Form()] = "", leave_blank: Annotated[str, Form()] = "") -> Response:
    """Orden fijo: el origen, el límite (todo POST cuenta), la trampa, el consentimiento, el correo y la empresa.

    El origen va primero para que un sitio ajeno no gaste los intentos de quien lo visita. Un correo repetido
    (con o sin mayúsculas) recibe la misma página de gracias que uno nuevo: no se revela quién ya está inscrito.
    """
    if not _same_origin(request):  # la página de error de siempre, con su propio mensaje
        return render(request, "error.html", {"status_code": 403, "message": ORIGIN_MESSAGE}, status_code=403)
    settings = settings_of(request)
    ip_hash = hashlib.sha256((settings.secret_key + client_ip(request)).encode()).hexdigest()
    email, company = email.strip().lower(), company.strip()
    if not await hits_of(request).hit(f"waitlist:{ip_hash}", WAITLIST_LIMIT, WAITLIST_WINDOW_S):
        return _invalid(request, LIMIT_MESSAGE, email, company, status_code=429,
                        headers={"Retry-After": str(WAITLIST_WINDOW_S)})
    if leave_blank.strip():  # solo un programa llena el campo oculto: se le responde como si hubiera funcionado
        return render(request, "waitlist_done.html")
    if not consent.strip():
        return _invalid(request, "Please accept the privacy notice", email, company)
    if len(email) > EMAIL_MAX or _has_control_chars(email) or not EMAIL.fullmatch(email):
        return _invalid(request, EMAIL_MESSAGE, email, company)
    if len(company) > COMPANY_MAX:
        return _invalid(request, f"Company must be at most {COMPANY_MAX} characters.", email, company)
    if _has_control_chars(company):
        return _invalid(request, COMPANY_MESSAGE, email, company)
    await store_of(request).add_waitlist(email=email, company=company or None, consent_text=CONSENT_TEXT,
                                         ip_hash=ip_hash)
    return render(request, "waitlist_done.html")
