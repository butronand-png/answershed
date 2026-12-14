"""El tablero de feedback público: la página `/feedback` y el envío de ideas (`POST /feedback/ideas`).

Como las demás pruebas de la web: httpx con ASGITransport (sin lifespan), el Store real de pruebas (`db`) y
`MemoryHits`. El captcha se reemplaza con monkeypatch (`verify_altcha` da True o False): sus pruebas propias están en
`test_web_altcha.py`.
"""
from __future__ import annotations

import asyncio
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
    # El build "external" no trae sus workers: altcha-setup.js registra el de PBKDF2. Sin él, el navegador no
    # resuelve ningún reto. Va en el head y después del widget (los dos con defer corren en orden).
    head = r.text.split("</head>")[0]
    setup = '<script src="/static/altcha-setup.js" defer></script>'
    assert setup in head
    assert head.index('<script src="/static/vendor/altcha.min.js" defer></script>') < head.index(setup)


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
async def test_a_cross_site_post_does_not_use_up_the_visitors_ideas(store, altcha):
    """El origen va antes del límite: 20 POST desde otro sitio (todos 403) no gastan los envíos de esa red."""
    async with _client(_app(store)) as c:
        for _ in range(20):
            r = await c.post("/feedback/ideas", data=_form(), headers={"Origin": "https://evil.example"})
            assert r.status_code == 403
        ok = await c.post("/feedback/ideas", data=_form())
    assert ok.status_code == 200 and THANKS in ok.text
    assert altcha.calls == ["payload"]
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
    await _public(store, title="Test a second AI model", email=None, status="in_progress", from_team=True)
    await _public(store, title="A visitor idea", status="planned")
    async with _client(_app(store)) as c:
        r = await c.get("/feedback")
    team, visitor = _article(r.text, "Test a second AI model"), _article(r.text, "A visitor idea")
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


# --- Votar ---

TOKEN_A = "0f8fad5b-d9cb-469f-a165-70867728950e"
TOKEN_B = "7c9e6679-7425-40de-944b-e07fc1f90ae7"
STATIC = Path(__file__).resolve().parent.parent / "app/web/static"
HX = {"HX-Request": "true"}


def _voter_hash(value: str) -> str:
    return hashlib.sha256((SECRET + value + ":vote").encode()).hexdigest()


async def _votes(store, iid: int) -> int:
    return (await store.idea(iid))["votes"]


async def _vote(c, iid, voter: str | None = None, headers: dict | None = None) -> httpx.Response:
    return await c.post(f"/feedback/ideas/{iid}/vote", data={} if voter is None else {"voter": voter},
                        headers=headers or {})


@pytest.mark.db
async def test_vote_toggles_per_token(store):
    iid = await _public(store)
    async with _client(_app(store)) as c:
        assert (await _vote(c, iid, TOKEN_A)).status_code == 303
        assert await _votes(store, iid) == 1
        assert (await _vote(c, iid, TOKEN_A)).status_code == 303
        assert await _votes(store, iid) == 0  # el segundo clic quita el voto
        await _vote(c, iid, TOKEN_A)
        await _vote(c, iid, TOKEN_B)  # otro navegador detrás de la misma red
    assert await _votes(store, iid) == 2
    # Se guarda el hash del token, nunca el token en claro.
    rows = await store._fetchall("SELECT voter_hash FROM feedback_vote WHERE idea_id = %s ORDER BY voter_hash", (iid,))
    assert sorted(r["voter_hash"] for r in rows) == sorted([_voter_hash(TOKEN_A), _voter_hash(TOKEN_B)])
    assert not [r for r in rows if TOKEN_A in r["voter_hash"] or TOKEN_B in r["voter_hash"]]


@pytest.mark.db
async def test_vote_without_token_counts_per_network(store):
    iid = await _public(store)
    app = _app(store)
    async with _client(app) as c:
        await _vote(c, iid)
        await _vote(c, iid, "")  # un campo vacío (la página sin JavaScript) también cuenta por red
    assert await _votes(store, iid) == 0
    async with _client(app) as c:
        await _vote(c, iid)
    async with _client(app, ip=OTHER_IP) as other:
        await _vote(other, iid)
    assert await _votes(store, iid) == 2
    rows = await store._fetchall("SELECT voter_hash FROM feedback_vote WHERE idea_id = %s", (iid,))
    assert sorted(r["voter_hash"] for r in rows) == sorted([_voter_hash(IP), _voter_hash(OTHER_IP)])


@pytest.mark.db
@pytest.mark.parametrize("voter", ["abc", TOKEN_A.upper(), TOKEN_A + "\n", " " + TOKEN_A, TOKEN_A.replace("-", "")])
async def test_bad_token_is_400(store, voter):
    iid = await _public(store)
    async with _client(_app(store)) as c:
        r = await _vote(c, iid, voter)
        mine = await c.post("/feedback/my-votes", data={"voter": voter})
    assert r.status_code == 400 and "Error 400" in r.text
    assert mine.status_code == 400
    assert await _votes(store, iid) == 0


@pytest.mark.db
async def test_vote_missing_or_pending_or_non_numeric_is_404_not_500(store):
    pending = await store.add_idea(title="Pending idea", body="", email="p@example.com", consent_text=CONSENT,
                                   ip_hash="h")
    rejected = await _public(store, title="Rejected idea", status="rejected")
    async with _client(_app(store)) as c:
        missing = await _vote(c, 999999, TOKEN_A)
        hidden = await _vote(c, pending, TOKEN_A)
        gone = await _vote(c, rejected, TOKEN_A, headers=HX)
        huge = await _vote(c, 10 ** 20, TOKEN_A)  # más grande que un BIGINT: no llega a Postgres
        zero = await _vote(c, 0, TOKEN_A)
        word = await _vote(c, "x", TOKEN_A)
    for r in (missing, hidden, gone, huge, zero):
        assert r.status_code == 404 and "Error 404" in r.text
    assert word.status_code in (400, 404, 422) and "Error" in word.text
    assert await store._fetchall("SELECT * FROM feedback_vote") == []


@pytest.mark.db
async def test_vote_cross_origin_403_and_rate_limit_429(store):
    iid = await _public(store)
    app = _app(store)
    async with _client(app) as c:
        evil = await _vote(c, iid, TOKEN_A, headers={"Origin": "https://evil.example"})
        sibling = await _vote(c, iid, TOKEN_A, headers={"Sec-Fetch-Site": "same-site"})
        mine = await c.post("/feedback/my-votes", data={"voter": TOKEN_A}, headers={"Origin": "https://evil.example"})
    assert evil.status_code == sibling.status_code == mine.status_code == 403
    assert "evil.example" not in evil.text and await _votes(store, iid) == 0
    # 300 votos por hora por red: los 298 primeros se cuentan directo en el contador, sin pasar por HTTP.
    ip_hash = hashlib.sha256((SECRET + IP).encode()).hexdigest()
    for _ in range(298):
        assert await app.state.hits.hit(f"feedback-vote:{ip_hash}", 300, 3600)
    async with _client(app) as c:
        assert (await _vote(c, iid, "abc")).status_code == 400  # el voto 299, malo, también cuenta
        assert (await _vote(c, iid, TOKEN_A)).status_code == 303  # el 300
        r = await _vote(c, iid, TOKEN_B)  # el 301
    assert r.status_code == 429 and r.headers["Retry-After"] == "3600" and "set-cookie" not in r.headers
    assert await _votes(store, iid) == 1
    async with _client(app, ip=OTHER_IP) as other:
        assert (await _vote(other, iid, TOKEN_B)).status_code == 303
    assert await _votes(store, iid) == 2


@pytest.mark.db
async def test_vote_htmx_returns_partial_and_plain_redirects(store):
    iid = await _public(store)
    async with _client(_app(store)) as c:
        on = await _vote(c, iid, TOKEN_A, headers=HX)
        off = await _vote(c, iid, TOKEN_A, headers=HX)
        plain = await _vote(c, iid, TOKEN_A)
    assert on.status_code == off.status_code == 200
    for r in (on, off):
        assert "<html" not in r.text and "<article" not in r.text  # solo el botón, no la página
        assert f'hx-post="/feedback/ideas/{iid}/vote"' in r.text and 'hx-swap="outerHTML"' in r.text
        assert '<input type="hidden" name="voter"' in r.text
        assert TOKEN_A not in r.text  # el token no vuelve en el HTML
    assert 'aria-pressed="true"' in on.text and " voted" in on.text and '<span class="idea-count">1</span>' in on.text
    assert 'aria-pressed="false"' in off.text and " voted" not in off.text
    assert '<span class="idea-count">0</span>' in off.text
    assert plain.status_code == 303 and plain.headers["location"] == f"/feedback?sort=top#idea-{iid}"
    assert await _votes(store, iid) == 1


VIEWS = {
    # (sort, status) enviados -> lo que vuelve en Location. Un valor desconocido vale lo de omisión, como en GET.
    "new-planned": (("new", "planned"), "/feedback?sort=new&status=planned"),
    "top-shipped": (("top", "shipped"), "/feedback?sort=top&status=shipped"),
    "new-all": (("new", ""), "/feedback?sort=new"),
    "nothing": ((None, None), "/feedback?sort=top"),
    "unknown": (("zzz", "pending"), "/feedback?sort=top"),
    "rejected": (("new", "rejected"), "/feedback?sort=new"),
    "header-injection": (("top\r\nSet-Cookie: a=b", "planned\r\nSet-Cookie: a=b"), "/feedback?sort=top"),
    "absolute-url": (("https://evil.example", "//evil.example"), "/feedback?sort=top"),
}


@pytest.mark.db
@pytest.mark.parametrize(("sent", "location"), VIEWS.values(), ids=VIEWS.keys())
async def test_vote_without_js_returns_to_the_same_view(store, sent, location):
    """Sin JavaScript el voto vuelve a la vista de donde salió (orden, filtro y la tarjeta), no a Top · All. La
    página manda `Referrer-Policy: no-referrer`, así que la vista viaja en el formulario; a Location solo llegan
    valores comprobados."""
    iid = await _public(store, status="planned")
    sort, status = sent
    data = {"voter": TOKEN_A}
    if sort is not None:
        data["sort"] = sort
    if status is not None:
        data["status"] = status
    async with _client(_app(store)) as c:
        r = await c.post(f"/feedback/ideas/{iid}/vote", data=data)
    assert r.status_code == 303 and r.headers["location"] == f"{location}#idea-{iid}"
    assert "set-cookie" not in r.headers
    assert await _votes(store, iid) == 1


@pytest.mark.db
async def test_vote_forms_carry_the_current_view(store):
    """Cada formulario de voto lleva el orden y el filtro de la página; la respuesta HTMX también, para el siguiente
    clic."""
    iid = await _public(store, title="Planned idea", status="planned")
    async with _client(_app(store)) as c:
        filtered = await c.get("/feedback?sort=new&status=planned")
        plain = await c.get("/feedback")
        unknown = await c.get("/feedback?sort=zzz&status=pending")
        partial = await c.post(f"/feedback/ideas/{iid}/vote", data={"voter": TOKEN_A, "sort": "new",
                                                                    "status": "planned"}, headers=HX)
    form = _article(filtered.text, "Planned idea")
    assert '<input type="hidden" name="sort" value="new">' in form
    assert '<input type="hidden" name="status" value="planned">' in form
    for page in (plain, unknown):
        form = _article(page.text, "Planned idea")
        assert '<input type="hidden" name="sort" value="top">' in form and 'name="status"' not in form
    assert '<input type="hidden" name="sort" value="new">' in partial.text
    assert '<input type="hidden" name="status" value="planned">' in partial.text


@pytest.mark.db
async def test_feedback_page_has_vote_forms_htmx_and_the_voter_script(store):
    iid = await _public(store, title="Votable idea")
    async with _client(_app(store)) as c:
        r = await c.get("/feedback")
    card = _article(r.text, "Votable idea")
    form = card[card.index("<form"):card.index("</form>")]
    assert f'method="post" action="/feedback/ideas/{iid}/vote"' in form
    assert f'hx-post="/feedback/ideas/{iid}/vote"' in form and 'hx-swap="outerHTML"' in form
    assert '<input type="hidden" name="voter" value="">' in form
    assert 'aria-pressed="false"' in form and f'data-idea="{iid}"' in form
    head = r.text.split("</head>")[0]
    assert '<script src="/static/vendor/htmx.min.js" defer></script>' in head
    assert '<script src="/static/feedback.js" defer></script>' in head


@pytest.mark.db
async def test_my_votes_lists_only_this_token(store):
    first, second = await _public(store, title="First"), await _public(store, title="Second")
    async with _client(_app(store)) as c:
        await _vote(c, second, TOKEN_A)
        await _vote(c, first, TOKEN_A)
        await _vote(c, second, TOKEN_B)
        await _vote(c, first)  # sin token: cuenta por red, no es de A ni de B
        a = await c.post("/feedback/my-votes", data={"voter": TOKEN_A})
        b = await c.post("/feedback/my-votes", data={"voter": TOKEN_B})
        nobody = await c.post("/feedback/my-votes", data={"voter": "11111111-2222-4333-8444-555555555555"})
        missing = await c.post("/feedback/my-votes", data={})
        by_get = await c.get(f"/feedback/my-votes?voter={TOKEN_A}")
    assert a.status_code == 200 and a.headers["content-type"].startswith("application/json")
    assert a.json() == {"ids": sorted([first, second])}
    assert b.json() == {"ids": [second]}
    assert nobody.json() == {"ids": []}
    assert missing.status_code == 400
    assert by_get.status_code in (404, 405)  # el token nunca va en la URL


@pytest.mark.db
async def test_double_submit_same_token_never_500(store, monkeypatch):
    """Dos votos con el mismo token a la vez: una barrera hace que los dos entren juntos a `toggle_vote` (un gather
    solo, por ASGITransport, casi nunca los encima). Nunca un 500 ni dos votos."""
    iid = await _public(store)
    app = _app(store)
    real = app.state.store.toggle_vote
    for _ in range(5):
        barrier = asyncio.Barrier(2)

        async def together(idea_id, voter_hash, barrier=barrier):
            await barrier.wait()
            return await real(idea_id, voter_hash)

        monkeypatch.setattr(app.state.store, "toggle_vote", together)
        async with _client(app) as c:
            async with asyncio.timeout(10):
                pair = await asyncio.gather(_vote(c, iid, TOKEN_A, headers=HX), _vote(c, iid, TOKEN_A, headers=HX))
        assert barrier.n_waiting == 0  # los dos pasaron por la barrera
        assert all(r.status_code < 500 for r in pair)
        assert await _votes(store, iid) in {0, 1}


@pytest.mark.db
async def test_vote_and_my_votes_set_no_cookie(store):
    iid = await _public(store)
    async with _client(_app(store)) as c:
        responses = [await _vote(c, iid, TOKEN_A), await _vote(c, iid, TOKEN_A, headers=HX), await _vote(c, iid),
                     await _vote(c, 999999, TOKEN_A), await _vote(c, iid, "abc"),
                     await c.post("/feedback/my-votes", data={"voter": TOKEN_A})]
        assert c.cookies == {}
    assert all("set-cookie" not in r.headers for r in responses)


async def test_feedback_js_uses_local_storage_not_cookies():
    async with _client(_app()) as c:
        r = await c.get("/static/feedback.js")
    assert r.status_code == 200
    for needle in ("localStorage", "randomUUID", "answershed-voter", "/feedback/my-votes", 'name="voter"',
                   "aria-pressed", "htmx:load"):
        assert needle in r.text, needle
    assert "document.cookie" not in r.text
    assert (STATIC / "feedback.js").read_text() == r.text
