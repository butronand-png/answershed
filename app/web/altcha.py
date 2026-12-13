"""ALTCHA autoalojado: el captcha del tablero de feedback, sin cookies ni servicios de terceros.

`GET /altcha/challenge` entrega un reto de prueba de trabajo (PBKDF2/SHA-256) firmado con HMAC que vence a los 20
minutos; el widget (`static/vendor/altcha.min.js`, build "external") lo resuelve en el navegador y manda el payload
en el campo `altcha` del formulario. `verify_altcha` comprueba en el servidor la firma, el vencimiento y la solución,
y que el reto no se haya usado antes: la verificación local de la biblioteca no lo impide (CVE-2025-68113), así que
cada sal se marca en el contador de intentos (Redis) durante lo que dura el reto.

La llave es `ALTCHA_HMAC_KEY`; si está vacía, se deriva de `SECRET_KEY`. De la IP solo se usa
`sha256(SECRET_KEY + ip)`, para el límite de retos por red, como en la lista de espera.
"""
from __future__ import annotations

import base64
import binascii
import datetime
import hashlib
import hmac
import json
import logging

from altcha import Payload, create_challenge, verify_solution
from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from app.config import Settings
from app.web.common import hits_of, settings_of
from app.web.security import client_ip

altcha_router = APIRouter()
log = logging.getLogger(__name__)

# El algoritmo y el costo que resuelve el widget: PBKDF2/SHA-256 es el de omisión del widget 3.x. Con el prefijo
# de omisión ('00') el navegador prueba ~256 contadores; el servidor deriva una sola llave para verificar.
ALGORITHM = "PBKDF2/SHA-256"
COST = 5_000
# El reto vence a los 20 minutos, para que no venza mientras alguien escribe su idea; la marca de "ya usado" dura
# lo mismo, así que un reto vencido nunca necesita su marca.
EXPIRES_S = 20 * 60
# Retos por red y ventana: el salón comparte la red, y cada envío (o recarga del widget) pide uno.
CHALLENGE_LIMIT = 60
CHALLENGE_WINDOW_S = 3600
# Un payload real mide unos 600 caracteres; uno mucho más grande ni se decodifica.
PAYLOAD_MAX = 4096


def altcha_key(settings: Settings) -> bytes:
    """La llave HMAC de los retos: ALTCHA_HMAC_KEY, o HMAC-SHA256(SECRET_KEY, "altcha") si está vacía.

    Derivada y no SECRET_KEY tal cual: una llave distinta por uso, aunque salgan del mismo secreto.
    """
    if settings.altcha_hmac_key:
        return settings.altcha_hmac_key.encode("utf-8")
    return hmac.new(settings.secret_key.encode("utf-8"), b"altcha", hashlib.sha256).digest()


def _ip_hash(request: Request) -> str:
    return hashlib.sha256((settings_of(request).secret_key + client_ip(request)).encode()).hexdigest()


@altcha_router.get("/altcha/challenge")
async def challenge(request: Request) -> Response:
    """Un reto nuevo, en el JSON que lee el widget. 429 (la página de error) si la red pidió demasiados."""
    if not await hits_of(request).hit(f"altcha-challenge:{_ip_hash(request)}", CHALLENGE_LIMIT, CHALLENGE_WINDOW_S):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, headers={"Retry-After": str(CHALLENGE_WINDOW_S)})
    expires = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(seconds=EXPIRES_S)
    new = create_challenge(algorithm=ALGORITHM, cost=COST, expires_at=expires,
                           hmac_secret=altcha_key(settings_of(request)))
    return JSONResponse(new.to_dict(), headers={"Cache-Control": "no-store"})


def _parse(payload: str) -> Payload | None:
    """El payload del widget (base64 de un JSON con `challenge` y `solution`), o None si no lo es."""
    try:
        data = json.loads(base64.b64decode(payload, validate=True).decode("utf-8"))
        parsed = Payload.from_dict(data)
    except (ValueError, binascii.Error, UnicodeDecodeError, KeyError, TypeError, AttributeError, RecursionError):
        return None
    return parsed if isinstance(parsed.challenge.parameters.salt, str) else None


async def verify_altcha(request: Request, payload: str) -> bool:
    """True solo si el payload resuelve un reto firmado con nuestra llave, no vencido y no usado antes.

    El reto se marca como usado (`altcha-used:{salt}`) solo después de verificarlo, así que un payload falso no
    gasta el reto de nadie. Una entrada basura da False, nunca una excepción. La verificación deriva una llave
    PBKDF2, así que corre fuera del bucle de eventos.
    """
    if not isinstance(payload, str) or not payload or len(payload) > PAYLOAD_MAX:
        return False
    parsed = _parse(payload)
    if parsed is None:
        return False
    try:
        result = await run_in_threadpool(verify_solution, parsed, altcha_key(settings_of(request)))
    except Exception:  # la biblioteca puede lanzar con campos firmados pero mal formados; nunca debe ser un 500
        log.warning("ALTCHA payload could not be verified", exc_info=True)
        return False
    if not result.verified:
        return False
    return await hits_of(request).hit(f"altcha-used:{parsed.challenge.parameters.salt}", 1, EXPIRES_S)
