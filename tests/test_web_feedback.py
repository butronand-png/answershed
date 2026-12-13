"""El tablero de feedback público: la página `/feedback` y el envío de ideas (`POST /feedback/ideas`).

Como las demás pruebas de la web: httpx con ASGITransport (sin lifespan), el Store real de pruebas (`db`) y
`MemoryHits`. El captcha se reemplaza con monkeypatch (`verify_altcha` da True o False): sus pruebas propias están en
`test_web_altcha.py`.
"""
from __future__ import annotations

import hashlib
import html
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import pytest
from altcha import Challenge

import app.web.feedback as web_feedback
from app.config import Settings
from app.queue import MemoryQueue
from app.store import PUBLIC_IDEA_STATUSES
from app.web.main import create_app
from app.web.public import EMAIL_MESSAGE
from app.web.security import MemoryHits
from tests.conftest import FORBIDDEN
from tests.test_web_altcha import _solve

SECRET = "feedback test secret key, long enough"
IP = "192.0.2.10"
OTHER_IP = "198.51.100.9"
TITLE = "Help shape Acme"
SUBTITLE = "Tell us what you'd test, or vote on what others asked for."
DISCLAIMER = "Votes help us decide what to build next. They aren't promises."
THANKS = "Thanks. We review every idea before it goes live, usually within a few days."
EMPTY = "Nothing here yet. Be the first to suggest one."
TEAM = "From the team"
CAPTCHA = "Please complete the check and try again."
NO_JS = "Please turn on JavaScript to send an idea. Voting works without it."
CONSENT = "I agree to be contacted about this idea and accept the privacy notice."
STYLE = Path(__file__).resolve().parent.parent / "app/web/static/style.css"


def _app(store=None, **kw):
    args = dict(_env_file=None, product_name="Acme", secret_key=SECRET)
    args.update(kw)
    return create_app(Settings(**args), store=store, queue=MemoryQueue(), hits=MemoryHits())


@asynccontextmanager
async def _client(app, ip: str = IP):
    transport = httpx.ASGITransport(app=app, client=(ip, 4321))
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


def _form(**kw) -> dict:
    return {"title": "Test Mistral too", "body": "Run the same experiment on another model.",
            "email": "ana@example.com", "consent": "yes", "leave_blank": "", "altcha": "payload", **kw}


@pytest.fixture
def altcha(monkeypatch):
    """`verify_altcha` falso: devuelve `altcha.ok` y anota cada payload que se verificó."""

    class Fake:
        ok = True
        calls: list[str] = []

    async def fake(request, payload):
        Fake.calls.append(payload)
        return Fake.ok

    Fake.calls = []
    monkeypatch.setattr(web_feedback, "verify_altcha", fake)
    return Fake


async def _public(store, *, title="An idea", body="", email="x@example.com", status="under_review",
                  from_team=False) -> int:
    iid = await store.add_idea(title=title, body=body, email=email, consent_text=CONSENT, ip_hash="h",
                               from_team=from_team)
    assert await store.set_idea_status(iid, status)
    return iid


# --- La página ---

@pytest.mark.db
async def test_feedback_page_copy_no_cookies_no_forbidden(store):
    async with _client(_app(store)) as c:
        r = await c.get("/feedback")
        assert c.cookies == {}
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    text = html.unescape(r.text)
    for needle in (TITLE, SUBTITLE, DISCLAIMER, EMPTY, CONSENT):
        assert needle in text, needle
    assert "set-cookie" not in r.headers
    assert not [w for w in FORBIDDEN if w in text.lower()]
    assert "<title>" in r.text and "Acme" in r.text.split("</title>")[0]


@pytest.mark.db
async def test_feedback_form_has_the_fields_the_widget_and_the_no_js_message(store):
    async with _client(_app(store)) as c:
        r = await c.get("/feedback")
    text = html.unescape(r.text)
    form = text[text.index('<form method="post" action="/feedback/ideas'):text.index("</form>")]
    for name in ("title", "body", "email", "consent", "leave_blank"):
        assert f'name="{name}"' in form, name
    assert '<altcha-widget' in form and 'challenge="/altcha/challenge"' in form and 'name="altcha"' in form
    assert "<noscript>" in form and NO_JS in form
    assert 'class="hp"' in form and 'tabindex="-1"' in form
    assert 'href="/privacy"' in form
    # El widget se carga desde el propio sitio, nunca de un CDN.
    assert '<script src="/static/vendor/altcha.min.js" defer></script>' in r.text
    assert "https://" not in r.text.split("</head>")[0]


@pytest.mark.db
async def test_feedback_page_links_sort_and_status_filters(store):
    async with _client(_app(store)) as c:
        r = await c.get("/feedback?status=planned")
    for href in ("/feedback?sort=top&amp;status=planned", "/feedback?sort=new&amp;status=planned",
                 "/feedback?sort=top", "/feedback?sort=top&amp;status=under_review",
                 "/feedback?sort=top&amp;status=in_progress", "/feedback?sort=top&amp;status=shipped"):
        assert f'href="{href}"' in r.text, href
    for label in ("Top", "New", "All", "Under review", "Planned", "In progress", "Shipped"):
        assert f">{label}</a>" in r.text, label


async def test_the_widget_only_loads_on_the_feedback_page():
    async with _client(_app()) as c:
        pages = [await c.get(path) for path in ("/", "/methodology", "/privacy", "/terms")]
    assert all("altcha" not in r.text for r in pages)


async def test_public_nav_and_footer_link_to_feedback():
    async with _client(_app()) as c:
        r = await c.get("/")
    head, foot = r.text.split("</header>")[0], r.text.split("</main>")[1]
    assert '<a href="/feedback">Feedback</a>' in head and '<a href="/feedback">Feedback</a>' in foot


def test_status_labels_cover_exactly_the_public_statuses():
    assert tuple(web_feedback.IDEA_STATUS_LABELS) == PUBLIC_IDEA_STATUSES
    assert list(web_feedback.IDEA_STATUS_LABELS.values()) == ["Under review", "Planned", "In progress", "Shipped"]
    assert web_feedback.FEEDBACK_CONSENT_TEXT == CONSENT


# --- Proponer una idea ---

async def _ideas(store) -> list[dict]:
    return await store._fetchall("SELECT title, body, email, status, from_team, consent_text, ip_hash "
                                 "FROM feedback_idea ORDER BY id")


@pytest.mark.db
async def test_submit_flow_keeps_idea_hidden_until_approved(store, altcha):
    async with _client(_app(store)) as c:
        r = await c.post("/feedback/ideas", data=_form(title="  Test Mistral too  ", email=" Ana@Example.com "))
        assert c.cookies == {}
        assert r.status_code == 200 and THANKS in r.text and "set-cookie" not in r.headers
        assert '<meta name="robots" content="noindex">' in r.text
        page = await c.get("/feedback")
    assert "Test Mistral too" not in page.text and EMPTY in page.text
    (pending,) = await store.pending_ideas()
    assert (pending["title"], pending["email"], pending["status"]) == ("Test Mistral too", "ana@example.com", "pending")
    assert pending["consent_text"] == CONSENT and pending["from_team"] is False
    assert pending["ip_hash"] == hashlib.sha256((SECRET + IP).encode()).hexdigest()
    assert altcha.calls == ["payload"]
    await store.set_idea_status(pending["id"], "under_review")
    async with _client(_app(store)) as c:
        page = await c.get("/feedback")
    assert "Test Mistral too" in page.text and EMPTY not in page.text


@pytest.mark.db
async def test_submit_keeps_the_line_breaks_a_browser_sends(store, altcha):
    """Un navegador manda los saltos de una caja de texto como CRLF: se guardan como `\\n`, no se rechazan."""
    async with _client(_app(store)) as c:
        r = await c.post("/feedback/ideas", data=_form(body="First line\r\nSecond line\rThird"))
    assert r.status_code == 200
    assert (await _ideas(store))[0]["body"] == "First line\nSecond line\nThird"


@pytest.mark.db
async def test_submit_without_a_real_captcha_is_400(store):
    """Sin parche: el payload vacío (lo que llega sin JavaScript) no pasa la verificación real."""
    async with _client(_app(store)) as c:
        r = await c.post("/feedback/ideas", data=_form(altcha=""))
    assert r.status_code == 400 and CAPTCHA in r.text and await _ideas(store) == []


@pytest.mark.db
async def test_submit_with_a_solved_challenge_is_accepted_once(store):
    """Sin parche, de punta a punta: el reto de `/altcha/challenge`, resuelto como lo haría el widget, pasa una vez;
    el mismo payload otra vez es un reto ya usado."""
    app = _app(store)
    async with _client(app) as c:
        challenge = await c.get("/altcha/challenge")
        payload = _solve(Challenge.from_dict(challenge.json()))
        first = await c.post("/feedback/ideas", data=_form(altcha=payload))
        again = await c.post("/feedback/ideas", data=_form(altcha=payload, title="Another idea"))
    assert first.status_code == 200 and THANKS in first.text
    assert again.status_code == 400 and CAPTCHA in again.text
    assert [row["title"] for row in await _ideas(store)] == ["Test Mistral too"]


CASES = {
    # Cada caso trae también las fallas que van después, para fijar el orden.
    "cross-origin": dict(form=dict(leave_blank="x", consent=""), headers={"Origin": "https://evil.example"},
                         altcha=False, status=403, text="Error 403"),
    "rate-limit": dict(form=dict(leave_blank="x"), before=20, status=429, text="Too many ideas"),
    "honeypot": dict(form=dict(leave_blank="http://spam.example", consent="", email="nope"), altcha=False,
                     status=200, text=THANKS),
    "captcha": dict(form=dict(consent="", email="nope"), altcha=False, status=400, text=CAPTCHA),
    "no-consent": dict(form=dict(consent="", email="nope"), status=400, text="Please accept the privacy notice"),
    "bad-email": dict(form=dict(email="nope", title="abc"), status=400, text=EMAIL_MESSAGE),
    "long-email": dict(form=dict(email="x" * 249 + "@b.com"), status=400, text=EMAIL_MESSAGE),
    "short-title": dict(form=dict(title="abc"), status=400, text="Title must be 4 to 90 characters."),
    "long-title": dict(form=dict(title="t" * 91), status=400, text="Title must be 4 to 90 characters."),
    "blank-title": dict(form=dict(title="   abc   "), status=400, text="Title must be 4 to 90 characters."),
    "long-body": dict(form=dict(body="b" * 1001), status=400, text="Description must be at most 1,000 characters."),
    "control-title": dict(form=dict(title="Bell \x07 idea"), status=400, text="Please enter a valid title."),
    "control-body": dict(form=dict(body="Null \x00 here"), status=400, text="Please enter a valid description."),
}


@pytest.mark.db
@pytest.mark.parametrize("case", CASES.values(), ids=CASES.keys())
async def test_submit_validation_order(store, altcha, case):
    async with _client(_app(store)) as c:
        for i in range(case.get("before", 0)):
            assert (await c.post("/feedback/ideas", data=_form(title=f"Idea number {i}"))).status_code == 200
        before = len(await _ideas(store))
        verified = len(altcha.calls)
        altcha.ok = case.get("altcha", True)
        r = await c.post("/feedback/ideas", data=_form(**case["form"]), headers=case.get("headers", {}))
    assert r.status_code == case["status"]
    assert case["text"] in html.unescape(r.text)
    assert "set-cookie" not in r.headers
    assert len(await _ideas(store)) == before  # nada nuevo guardado
    if case["status"] in (403, 429) or case["text"] == THANKS:
        assert len(altcha.calls) == verified  # el reto de nadie se gasta antes de tiempo
    if case["status"] == 429:
        assert r.headers["Retry-After"] == "3600"
    if case["status"] == 403:
        assert "evil.example" not in r.text


@pytest.mark.db
async def test_a_400_keeps_what_was_typed_escaped(store, altcha):
    async with _client(_app(store)) as c:
        r = await c.post("/feedback/ideas", data=_form(title="<b>Bold</b> idea", body="<i>x</i> & y", consent=""))
    assert r.status_code == 400
    assert "<b>Bold</b>" not in r.text and "&lt;b&gt;Bold&lt;/b&gt; idea" in r.text
    assert "<i>x</i>" not in r.text and "&lt;i&gt;x&lt;/i&gt; &amp; y" in r.text
    assert 'value="ana@example.com"' in r.text
    assert "checked" not in r.text.split('name="consent"')[1].split(">")[0]


@pytest.mark.db
async def test_the_limit_is_per_network(store, altcha):
    app = _app(store)
    async with _client(app) as c:
        for i in range(20):
            await c.post("/feedback/ideas", data=_form(consent=""))  # los intentos fallidos también cuentan
        assert (await c.post("/feedback/ideas", data=_form())).status_code == 429
    async with _client(app, ip=OTHER_IP) as other:
        assert (await other.post("/feedback/ideas", data=_form())).status_code == 200
    assert len(await _ideas(store)) == 1


@pytest.mark.db
async def test_title_length_counts_characters(store, altcha):
    async with _client(_app(store)) as c:
        ok = await c.post("/feedback/ideas", data=_form(title="🙂" * 90))
        too_long = await c.post("/feedback/ideas", data=_form(title="🙂" * 91))
        accents = await c.post("/feedback/ideas", data=_form(title="é" * 90, body="ñ" * 1000))
    assert ok.status_code == 200 and accents.status_code == 200
    assert too_long.status_code == 400
    assert [row["title"] for row in await _ideas(store)] == ["🙂" * 90, "é" * 90]


# --- Lo que se muestra ---

@pytest.mark.db
async def test_idea_text_is_escaped_and_never_linked(store):
    long_word = "x" * 300
    await _public(store, title="<script>alert(1)</script>", body=f"see https://spam.example\n{long_word}")
    async with _client(_app(store)) as c:
        r = await c.get("/feedback")
    assert "<script>alert(1)" not in r.text
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in r.text
    assert 'href="https://spam.example' not in r.text and "see https://spam.example" in r.text
    assert long_word in r.text
    css = STYLE.read_text()
    rule = css[css.index(".idea-body {"):].split("}")[0]
    assert "overflow-wrap: anywhere" in rule and "white-space: pre-line" in rule
    title_rule = css[css.index(".idea-title {"):].split("}")[0]
    assert "overflow-wrap: anywhere" in title_rule


@pytest.mark.db
async def test_email_never_public(store):
    await _public(store, title="Public idea", email="secret.person@example.com")
    async with _client(_app(store)) as c:
        r = await c.get("/feedback")
    assert "Public idea" in r.text and "secret.person" not in r.text


@pytest.mark.db
async def test_from_team_badge_and_status_label(store):
    await _public(store, title="Test ChatGPT too", email=None, status="in_progress", from_team=True)
    await _public(store, title="A visitor idea", status="planned")
    async with _client(_app(store)) as c:
        r = await c.get("/feedback")
    team, visitor = _article(r.text, "Test ChatGPT too"), _article(r.text, "A visitor idea")
    assert TEAM in team and ">In progress<" in team
    assert TEAM not in visitor and ">Planned<" in visitor


def _article(page: str, title: str) -> str:
    """La tarjeta (`<article>`) de la idea con ese título."""
    at = page.index(title)
    return page[page.rindex("<article", 0, at):page.index("</article>", at)]


@pytest.mark.db
async def test_sort_and_status_filter(store):
    first = await _public(store, title="Older idea", status="planned")
    await _public(store, title="Newer idea", status="shipped")
    await store.toggle_vote(first, "voter")
    async with _client(_app(store)) as c:
        top = await c.get("/feedback")
        new = await c.get("/feedback?sort=new")
        planned = await c.get("/feedback?status=planned")
    assert top.text.index("Older idea") < top.text.index("Newer idea")  # más votos primero
    assert new.text.index("Newer idea") < new.text.index("Older idea")  # la aprobada más reciente primero
    assert "Older idea" in planned.text and "Newer idea" not in planned.text


@pytest.mark.db
async def test_unknown_sort_or_status_falls_back(store):
    await _public(store, title="Visible idea")
    await store.add_idea(title="Hidden pending idea", body="", email="p@example.com", consent_text=CONSENT,
                         ip_hash="h")
    async with _client(_app(store)) as c:
        r = await c.get("/feedback?sort=zzz&status=pending")
        rejected = await c.get("/feedback?status=rejected")
    assert r.status_code == rejected.status_code == 200
    assert "Visible idea" in r.text and "Hidden pending idea" not in r.text
    assert "Visible idea" in rejected.text and "Hidden pending idea" not in rejected.text
