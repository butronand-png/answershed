"""ALTCHA autoalojado: el reto firmado (`GET /altcha/challenge`) y `verify_altcha`, que lo acepta una sola vez.

Como las demás pruebas de la web: httpx con ASGITransport (sin lifespan) y `MemoryHits`. No tocan la base. Los
retos se resuelven con `solve_challenge` de la biblioteca, igual que lo haría el widget en el navegador.
"""
from __future__ import annotations

import base64
import datetime
import hashlib
import hmac
import json
import time
from contextlib import asynccontextmanager

import httpx
from altcha import Challenge, Payload, create_challenge, solve_challenge
from altcha.v2 import _canonical_json
from fastapi import Request

import app.web.altcha as web_altcha
from app.config import Settings
from app.queue import MemoryQueue
from app.web.altcha import altcha_key, verify_altcha
from app.web.main import create_app
from app.web.security import MemoryHits
from tests.conftest import FORBIDDEN

SECRET = "altcha test secret key, long enough"
IP = "192.0.2.10"


def _settings(**kw) -> Settings:
    args = dict(_env_file=None, product_name="Acme", secret_key=SECRET)
    args.update(kw)
    return Settings(**args)


def _app(**kw):
    return create_app(_settings(**kw), queue=MemoryQueue(), hits=MemoryHits())


@asynccontextmanager
async def _client(app, ip: str = IP):
    transport = httpx.ASGITransport(app=app, client=(ip, 4321))
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


def _request(app, ip: str = IP) -> Request:
    """Una petición mínima de la app: `verify_altcha` solo lee la configuración, el contador y la IP."""
    return Request({"type": "http", "app": app, "method": "POST", "path": "/feedback/ideas", "headers": [],
                    "client": (ip, 4321)})


def _solve(challenge: Challenge) -> str:
    solution = solve_challenge(challenge)
    assert solution is not None
    return Payload(challenge, solution).to_base64()


async def _solved_payload(app) -> str:
    async with _client(app) as c:
        r = await c.get("/altcha/challenge")
    assert r.status_code == 200
    return _solve(Challenge.from_dict(r.json()))


def _b64(obj) -> str:
    return base64.b64encode(json.dumps(obj).encode()).decode()


async def test_challenge_is_json_and_sets_no_cookie():
    async with _client(_app()) as c:
        r = await c.get("/altcha/challenge")
        assert c.cookies == {}
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/json")
    assert "set-cookie" not in r.headers
    assert r.headers["cache-control"] == "no-store"  # un reto es de un solo uso: ninguna caché lo reparte
    body = r.json()
    params = body["parameters"]
    assert body["signature"] and params["algorithm"] == web_altcha.ALGORITHM and params["salt"]
    # Vence a los 20 minutos (la regla del plan), con margen para lo que tarde la prueba.
    assert abs(params["expiresAt"] - (time.time() + 20 * 60)) < 30
    assert not [w for w in FORBIDDEN if w in r.text.lower()]


async def test_solved_challenge_verifies_once():
    # CVE-2025-68113: un payload válido no se acepta dos veces.
    app = _app()
    payload = await _solved_payload(app)
    assert await verify_altcha(_request(app), payload) is True
    assert await verify_altcha(_request(app), payload) is False
    assert await verify_altcha(_request(app, ip="198.51.100.9"), payload) is False  # tampoco desde otra red


async def test_two_challenges_each_verify_once():
    app = _app()
    first, second = await _solved_payload(app), await _solved_payload(app)
    assert await verify_altcha(_request(app), first) is True
    assert await verify_altcha(_request(app), second) is True


async def test_expired_challenge_fails():
    app = _app()
    past = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=1)
    challenge = create_challenge(algorithm=web_altcha.ALGORITHM, cost=web_altcha.COST, expires_at=past,
                                 hmac_secret=altcha_key(app.state.settings))
    assert await verify_altcha(_request(app), _solve(challenge)) is False


async def test_challenge_signed_with_another_key_fails():
    app = _app()
    later = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(minutes=5)
    challenge = create_challenge(algorithm=web_altcha.ALGORITHM, cost=web_altcha.COST, expires_at=later,
                                 hmac_secret=b"not the app's key")
    assert await verify_altcha(_request(app), _solve(challenge)) is False


async def test_garbage_payloads_fail_without_raising():
    app = _app()
    valid = json.loads(base64.b64decode(await _solved_payload(app)))
    tampered = json.loads(json.dumps(valid))
    tampered["challenge"]["signature"] = "0" * len(tampered["challenge"]["signature"])
    wrong_size = json.loads(json.dumps(valid))
    wrong_size["solution"]["derivedKey"] = "00"  # una llave de otro tamaño
    huge_counter = json.loads(json.dumps(valid))
    huge_counter["solution"]["counter"] = 2 ** 64
    # Una firma válida sobre una sal que no es hexadecimal: solo la puede armar quien tiene la llave, pero la
    # biblioteca lanzaría ValueError al leerla; verify_altcha responde False.
    key = altcha_key(app.state.settings)
    bad_salt = json.loads(json.dumps(valid))
    bad_salt["challenge"]["parameters"]["salt"] = "zz"
    bad_salt["challenge"]["signature"] = hmac.new(key, _canonical_json(bad_salt["challenge"]["parameters"]).encode(),
                                                  hashlib.sha256).hexdigest()
    garbage = ["", "%%%", "ñ", _b64({}), _b64([]), _b64(None), _b64("text"), _b64({"challenge": None, "solution": None,
               "test": True}), _b64(tampered), _b64(wrong_size), _b64(huge_counter), _b64(bad_salt),
               base64.b64encode(b"\xff\xfe not utf-8").decode(), "A" * 100_000]
    for payload in garbage:
        assert await verify_altcha(_request(app), payload) is False, payload[:40]
    # Los payloads falsos con la sal del bueno no gastaron su reto: solo se marca un reto que se verificó.
    assert await verify_altcha(_request(app), _b64(valid)) is True


async def test_challenge_rate_limit():
    app = _app()
    async with _client(app) as c:
        codes = [(await c.get("/altcha/challenge")).status_code for _ in range(61)]
        other = await c.get("/altcha/challenge")
    assert codes[:60] == [200] * 60 and codes[60] == 429 and other.status_code == 429
    assert "set-cookie" not in other.headers
    async with _client(app, ip="198.51.100.9") as c:  # otra red tiene su propio contador
        assert (await c.get("/altcha/challenge")).status_code == 200


async def test_altcha_key_derives_from_secret_when_empty():
    settings = _settings()
    key = altcha_key(settings)
    assert isinstance(key, bytes) and key and key != SECRET.encode()
    assert key == altcha_key(settings) == altcha_key(_settings())  # estable entre llamadas
    assert key != altcha_key(_settings(secret_key="another secret key, also long enough"))
    assert altcha_key(_settings(altcha_hmac_key="explicit altcha key")) == b"explicit altcha key"


async def test_explicit_key_signs_the_challenge():
    app = _app(altcha_hmac_key="explicit altcha key")
    payload = await _solved_payload(app)
    data = json.loads(base64.b64decode(payload))
    expected = hmac.new(b"explicit altcha key", _canonical_json(data["challenge"]["parameters"]).encode(),
                        hashlib.sha256).hexdigest()
    assert data["challenge"]["signature"] == expected
    assert await verify_altcha(_request(app), payload) is True


async def test_widget_is_vendored_locally():
    async with _client(_app()) as c:
        widget = await c.get("/static/vendor/altcha.min.js")
        worker = await c.get("/static/vendor/altcha-pbkdf2.js")
        css = await c.get("/static/vendor/altcha.css")
        license_ = await c.get("/static/vendor/altcha.LICENSE.txt")
    assert [r.status_code for r in (widget, worker, css, license_)] == [200] * 4
    assert widget.text.startswith("/*! ALTCHA widget 3.") and "altcha-widget" in widget.text
    assert "PBKDF2" in worker.text and "MIT License" in license_.text
    assert "https://" not in worker.text  # el worker no carga nada de fuera


async def test_the_setup_script_registers_the_servers_algorithm():
    """El build "external" del widget no trae workers: altcha-setup.js registra el del algoritmo de los retos, servido
    desde el propio sitio. Si el servidor cambia de algoritmo, esta prueba obliga a cambiar también el script."""
    async with _client(_app()) as c:
        r = await c.get("/static/altcha-setup.js")
    assert r.status_code == 200
    assert f'"{web_altcha.ALGORITHM}"' in r.text and '"/static/vendor/altcha-pbkdf2.js"' in r.text
    assert "$altcha.algorithms.set" in r.text and "https://" not in r.text
