"""Las páginas públicas (landing, metodología, privacidad y términos) y la lista de espera (`POST /waitlist`).

Como las demás: httpx con ASGITransport (sin lifespan), el Store real de pruebas (`db`) y `MemoryHits`. Las rutas
GET no tocan la base; las del POST sí.
"""
from __future__ import annotations

import hashlib
import html
import json
import logging
import re
import traceback
from contextlib import asynccontextmanager
from html.parser import HTMLParser
from pathlib import Path

import httpx
import pytest
from fastapi import Form

from app.config import Settings
from app.queue import MemoryQueue
from app.report import LEAK_ALERT, TRUNCATED_ALERT
from app.web.main import create_app
from app.web.security import MemoryHits
import scripts.seed_feedback as seed_feedback_mod
from tests.conftest import FORBIDDEN
from tests.test_study import SAME, _study_report
from tests.test_study import _experiment as _study_experiment
from tests.test_web_report import _done

SECRET = "waitlist test secret key, long enough"
CONTACT = "contact@example.org"
CONSENT = "I agree to be contacted about this product and accept the privacy notice."
NOTICES = (
    "Measures Claude Haiku 5.5 through the API with web search. It "
    "does not measure consumer AI apps, and a result for one model says little about another.",
    "AI outputs can be wrong, and they change over time.",
    "These are measured effects, not guarantees. A source with no detectable effect may still matter at a larger "
    "sample size.",
)
H1 = "See which sources move AI recommendations about your brand."
SUBTITLE = "Put your budget where the answer comes from."
LANDING_TEXTS = (
    H1,
    SUBTITLE,
    "For software brands Claude already recommends",
    "Everyone has a theory about what the AI reads.",
    "A number you can defend.",
    "Pay per decision.",
    "We measure. We never promise that an AI will recommend you.",
    "We aren't taking payments yet. Join the waitlist and we'll contact you.",
    "Know which sources move your recommendation before you spend.",
    "No payment now. When we open, we'll email you to set up your free baseline check. We run up to 5 a week.",
    CONSENT,
)
PAGES = ("/", "/methodology", "/privacy", "/terms", "/compare", "/why-answershed")
PUBLIC_NAV = [("How it works", "/#how"), ("Compare", "/compare"), ("Why Answershed", "/why-answershed"),
              ("CRM study", "/study"), ("Methodology", "/methodology"), ("Feedback", "/feedback")]
LEGAL_COMMENT = "<!-- revisar con abogado -->"
POWER_200_100 = ("With 100 runs per arm and 200 in the baseline, a 20-point change is detected roughly 8 to 10 times in "
                 "10 and a 15-point change roughly 4 to 9 times in 10, depending on the baseline rate and on how many "
                 "sources are tested. A smaller effect can be real and still not show.")
POWER_60_30 = ("With 30 runs per arm only large effects show: a 30-point change is detected roughly 6 to 9 times in 10, "
               "depending on the baseline rate and on how many sources are tested. A smaller effect can be real and "
               "still not show.")
FILL = "Please accept the privacy notice"
IP = "192.0.2.10"  # la IP del cliente de pruebas
OTHER_IP = "198.51.100.9"
NOT_AFFILIATED = "Not affiliated with or endorsed by Anthropic or any other AI developer."
LIMIT_MESSAGE = "Too many sign-ups from your network right now. Please try again later."
ORIGIN_MESSAGE = "Please use the sign-up form on this site."
# El encuadre prohibido (spec §2): ninguna página pública promete que la IA va a recomendar al cliente.
FORBIDDEN_FRAMING = re.compile(r"make (the )?ai recommend", re.I)


def _app(store=None, **kw):
    args = dict(_env_file=None, product_name="Acme", secret_key=SECRET, contact_email=CONTACT)
    args.update(kw)
    return create_app(Settings(**args), store=store, queue=MemoryQueue(), hits=MemoryHits())


@asynccontextmanager
async def _client(app, ip: str = IP, **kw):
    transport = httpx.ASGITransport(app=app, client=(ip, 4321), **kw)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


def _form(**kw) -> dict:
    return {"email": "ana@example.com", "company": "Ana SA", "consent": "yes", "leave_blank": "", **kw}


def _ip_hash(ip: str) -> str:
    return hashlib.sha256((SECRET + ip).encode()).hexdigest()


async def _rows(store) -> list[dict]:
    return await store._fetchall("SELECT email, company, consent_text, consent_at, ip_hash FROM waitlist ORDER BY id")


# --- Páginas ---

@pytest.mark.parametrize("path", PAGES)
async def test_public_pages_are_clean_and_titled(path):
    async with _client(_app()) as c:
        r = await c.get(path)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/html")
    low = r.text.lower()
    assert not [w for w in FORBIDDEN if w in low]
    assert not FORBIDDEN_FRAMING.search(r.text)
    assert "<title>" in low and "Acme" in r.text.split("</title>")[0]
    assert re.search(r'<a class="site-name" href="/"><img class="site-logo" [^>]*>Acme</a>', r.text)
    assert 'href="/methodology"' in r.text and 'href="/privacy"' in r.text and 'href="/terms"' in r.text
    assert '<a href="/study">CRM study</a>' in r.text  # el estudio, desde toda página pública (la landing incluida)


async def test_landing_has_the_fixed_texts_and_the_form():
    async with _client(_app()) as c:
        r = await c.get("/")
    for text in LANDING_TEXTS:
        assert text in r.text, text
    assert '<form method="post" action="/waitlist#waitlist"' in r.text  # un 400 o un 429 abre en el formulario
    assert 'name="email"' in r.text and 'name="company"' in r.text
    assert 'type="checkbox"' in r.text and 'name="consent"' in r.text
    assert "up to 10 sources" in r.text.lower()


# --- La portada del rediseño (Tarea 2 del plan): textos exactos, precios, sin JS y la pantalla de carga ---

STATIC = Path(__file__).resolve().parent.parent / "app/web/static"
SYMBOL_PATH = re.search(r'<path [^>]*d="([^"]+)"', (STATIC / "brand/answershed-symbol.svg").read_text()).group(1)


async def test_landing_title_subtitle_and_description():
    async with _client(_app()) as c:
        r = await c.get("/")
    title = r.text.split("<title>")[1].split("</title>")[0]
    assert html.unescape(title) == "Acme · See which sources move AI recommendations about your brand"
    description = re.search(r'<meta name="description" content="([^"]+)">', r.text)
    assert description and html.unescape(description.group(1)) == (
        "Is G2 still worth it for AI answers? Test which sources change how often AI models recommend your brand, "
        "with placebo controls and a 95% interval for each.")
    main = _main(r.text)
    h1s = re.findall(r"<h1[^>]*>(.*?)</h1>", main, re.S)
    assert [html.unescape(h) for h in h1s] == [H1]  # un solo H1, sin marcas adentro: el texto completo en el HTML
    assert re.search(rf'<p class="hero-sub">{re.escape(SUBTITLE)}</p>', main)
    hero = main.split("</section>")[0]
    assert re.search(r'<a class="btn btn-primary" href="#waitlist">Reserve an experiment</a>', hero)
    assert re.search(r'<a class="btn" href="/methodology">Read the methodology</a>', hero)
    assert "see a sample report" not in _text(main).lower()  # todavía no hay un reporte público de muestra
    assert 'id="how"' in main and 'href="/compare"' in main


async def test_landing_has_the_three_plans():
    async with _client(_app()) as c:
        r = await c.get("/")
    pricing = re.search(r'<section [^>]*id="pricing"[^>]*>(.*?)</section>', r.text, re.S)
    assert pricing
    plans = [_text(p) for p in re.findall(r'<article class="pcard[^"]*">(.*?)</article>', pricing.group(1), re.S)]
    assert [p.split(" $")[0] for p in plans] == ["Pilot", "Experiment", "Experiment + Re-test"]
    for plan, price in zip(plans, ("$190", "$490", "$790")):
        assert price in plan, (plan, price)
    text = _text(r.text)
    for old in ("$499", "$990", "$1,490"):
        assert old not in text, old
    assert ("Model tested today: Claude Haiku 5.5, through the API with web search. A second model from another AI "
            "developer is coming soon. Each report names the model it tested.") in text


class _Headings(HTMLParser):
    """Los atributos de cada <h1>/<h2> y de cada <canvas> de una página."""

    def __init__(self):
        super().__init__()
        self.headings: list[dict] = []
        self.canvases: list[dict] = []

    def handle_starttag(self, tag, attrs):
        if tag in ("h1", "h2"):
            self.headings.append(dict(attrs))
        elif tag == "canvas":
            self.canvases.append(dict(attrs))


async def test_landing_text_is_visible_without_js():
    async with _client(_app()) as c:
        r = await c.get("/")
    assert f"<h1" in r.text and H1 in r.text
    parser = _Headings()
    parser.feed(r.text)
    assert len(parser.headings) >= 8
    for attrs in parser.headings:
        assert "opacity" not in (attrs.get("style") or ""), attrs
        assert not {"hide", "hidden", "c"} & set((attrs.get("class") or "").split()), attrs
        assert "hidden" not in attrs and attrs.get("aria-hidden") != "true", attrs
    assert 'id="loader"' not in r.text and "loader" not in _main(r.text)  # la pantalla de carga la crea el JS
    assert parser.canvases and all(c.get("aria-hidden") == "true" for c in parser.canvases)


async def test_no_old_logo_anywhere():
    async with _client(_app()) as c:
        pages = [(await c.get(path)).text for path in PAGES]
        script = await c.get("/static/landing.js")
    assert script.status_code == 200
    js = script.text
    for text in (*pages, js):
        assert "lmark" not in text and "<rect" not in text  # ni los cuadritos del logo viejo
        assert "'rect'" not in text and '"rect"' not in text  # ni armados desde el JS
    # la pantalla de carga dibuja el símbolo nuevo: los mismos trazos que answershed-symbol.svg
    assert SYMBOL_PATH in js or "/static/brand/answershed-symbol.svg" in js


async def test_hero_fits_one_screen():
    # El hero ocupa una pantalla: el diagrama toma el espacio que sobra y, si no le alcanzan 260px, se muestra solo el
    # texto y el diagrama pasa completo debajo (html.hero-stack). Nunca un diagrama cortado en el primer pantallazo.
    async with _client(_app()) as c:
        css = (await c.get("/static/style.css")).text
        js = (await c.get("/static/landing.js")).text
    assert "min-height: 360px" not in css
    assert ".hero-stack .hero-flow { position: absolute;" in css
    assert ".hero-stack .home-hero { justify-content: center;" in css
    assert "classList.toggle('hero-stack', room < 260)" in js


async def test_pricing_v2_texts():
    # Revisión de precios del 13 de diciembre: garantía con números, re-test cobrado al correr, términos de cobro y
    # nada de "many teams use both" (no hay clientes todavía).
    async with _client(_app()) as c:
        home = html.unescape((await c.get("/")).text)
        terms = html.unescape((await c.get("/terms")).text)
        privacy = html.unescape((await c.get("/privacy")).text)
        why = html.unescape((await c.get("/why-answershed")).text)
        compare = html.unescape((await c.get("/compare")).text)
    assert "Method guarantee. Before we send a report we run three checks." in home
    assert "p below 0.017" in home and "We guarantee the method, never the result." in home
    assert "$490 now and $300 when the re-test runs: two experiments for $790 instead of $980." in home
    assert "Credited in full toward an Experiment if you upgrade within 30 days of your report." in home
    assert "Can you tell whether G2, or our latest press coverage, changes Claude's answer?" in home
    assert "A null result is a result" not in home
    assert "Free baseline check." in home and "10 founding pilots, free." in home
    assert "you approve the text before it goes out" in home
    assert ("Founding pilots: of the companies Claude already recommends, the first 10 we accept get a free Pilot on "
            "Claude") in terms
    assert "Re-test: you pay for it when it runs." in terms and "Your experiment data" in terms
    assert "Experiment data." in privacy
    assert "Then test up to 3 sources for $190, or up to 10 for $490." in why
    for page in (home, why, compare):
        assert "many teams use both" not in page.lower()
    assert "Experiment + Re-test (two payments)" in compare


async def test_landing_js_only_on_home():
    async with _client(_app()) as c:
        home = (await c.get("/")).text
        others = [(await c.get(path)).text for path in PAGES if path != "/"]
        js = await c.get("/static/landing.js")
    assert '<script src="/static/landing.js" defer></script>' in home
    assert all("landing.js" not in page for page in others)
    assert js.status_code == 200 and "javascript" in js.headers["content-type"]


async def test_landing_js_guards():
    async with _client(_app()) as c:
        js = (await c.get("/static/landing.js")).text
    assert "prefers-reduced-motion" in js
    assert re.search(r"\b200\b", js) and re.search(r"\b2300\b", js)  # umbral y tope de la pantalla de carga
    assert re.search(r"LOADER_DELAY\s*=\s*200\b", js) and re.search(r"LOADER_MAX\s*=\s*2300\b", js)
    assert "aria-pressed" in js and "Real data · 13 Dec 2026" in js and "aria-live" in js
    assert "IntersectionObserver" in js and "devicePixelRatio" in js
    for banned in ("localStorage", "sessionStorage", "document.cookie", "fetch(", "XMLHttpRequest"):
        assert banned not in js, banned
    low = js.lower()
    assert not [w for w in FORBIDDEN if w in low] and not FORBIDDEN_FRAMING.search(js)


async def test_waitlist_section_keeps_its_form():
    async with _client(_app()) as c:
        r = await c.get("/")
    section = re.search(r'<section [^>]*id="waitlist"[^>]*>(.*?)</section>', r.text, re.S)
    assert section
    body = section.group(1)
    for needle in ('name="email"', 'name="company"', 'name="consent"', 'name="leave_blank"',
                   'action="/waitlist#waitlist"', '<button type="submit">Reserve an experiment</button>'):
        assert needle in body, needle
    assert body.count("<form") == 1 and ("No payment now. When we open, we'll email you to set up your free baseline "
                                         "check. We run up to 5 a week.") in body


@pytest.mark.db
async def test_a_bad_email_shows_the_new_landing_with_the_error_in_the_waitlist(store):
    async with _client(_app(store)) as c:
        r = await c.post("/waitlist", data=_form(email="nope"))
    assert r.status_code == 400 and H1 in r.text
    section = re.search(r'<section [^>]*id="waitlist"[^>]*>(.*?)</section>', r.text, re.S).group(1)
    assert "Please enter a valid email address." in section and 'role="alert"' in section


async def test_methodology_follows_the_design():
    async with _client(_app()) as c:
        r = await c.get("/methodology")
    text = html.unescape(r.text)
    for needle in ("B0", "SB", "D2", "D4", "D8", "D16", "P16", "PL:", "SRC:", "Wilson", "Newcombe", "Fisher",
                   "Benjamini-Hochberg", "Cochran-Armitage", "Moves your rate", "Possible effect",
                   "No detectable effect at this sample size", "Claude Haiku 5.5", "8 to 10 times in 10",
                   "g2.com/categories/crm", "2%", "leak", *NOTICES,
                   "In the public study the analyzed brand is the leader, so the first label reads "
                   "“Moves the leader's rate”."):
        assert needle in text, needle
    assert "fall back" not in text.lower() and "fallback" not in text.lower()  # ningún código lo hace (R58)
    assert "consumer AI apps" in text  # solo las APIs, no las apps


class _Inputs(HTMLParser):
    """Los <input> de una página, con sus atributos."""

    def __init__(self):
        super().__init__()
        self.inputs: list[dict] = []

    def handle_starttag(self, tag, attrs):
        if tag == "input":
            self.inputs.append(dict(attrs))


async def test_the_honeypot_is_named_so_autofill_leaves_it_alone():
    async with _client(_app()) as c:
        r = await c.get("/")
    parser = _Inputs()
    parser.feed(r.text)
    (trap,) = [i for i in parser.inputs if i.get("name") == "leave_blank"]
    assert trap["tabindex"] == "-1" and trap["autocomplete"] == "off" and trap["aria-hidden"] == "true"
    assert not trap.get("value")
    assert '<label for="leave_blank">Leave this field empty</label>' in r.text
    assert not [i for i in parser.inputs if i.get("name") in ("website", "url")]
    css = (Path(__file__).resolve().parent.parent / "app/web/static/style.css").read_text()
    assert ".hp {" in css and "-10000px" in css and f'class="hp"' in r.text  # oculto con CSS, fuera de la pantalla


async def test_the_form_has_a_simplified_notice_under_the_consent_box_naming_the_controller():
    async with _client(_app()) as c:
        r = await c.get("/")
    notice = ('André Butrón (Mexico) will use your email only to contact you about this product. '
              'Read the <a href="/privacy">privacy notice</a>.')
    html_ = html.unescape(r.text)
    assert notice in html_
    form = html_[html_.index('<form method="post"'):]
    assert form.index(CONSENT) < form.index(notice) < form.index('<button type="submit">')  # bajo la casilla
    assert form.index(notice) < form.index("</form>") < form.index("</section>")


@pytest.mark.parametrize("path", (*PAGES, "/waitlist-does-not-exist"))
async def test_every_page_says_it_is_not_affiliated_with_anthropic(path):
    async with _client(_app()) as c:
        r = await c.get(path)
    assert NOT_AFFILIATED in r.text and r.text.rindex(NOT_AFFILIATED) > r.text.index("</main>")  # en el pie


async def test_terms_say_it_is_not_affiliated_with_anthropic_in_the_body_too():
    async with _client(_app()) as c:
        r = await c.get("/terms")
    assert r.text.count(NOT_AFFILIATED) == 2 and r.text.index(NOT_AFFILIATED) < r.text.index("</main>")


@pytest.mark.parametrize(("n_b0", "n_sb", "n_arm"), ((60, 20, 30), (70, 25, 40), (200, 20, 100)))
async def test_methodology_arm_sizes_come_from_the_settings(n_b0, n_sb, n_arm):
    async with _client(_app(n_b0=n_b0, n_sb=n_sb, n_arm=n_arm)) as c:
        r = await c.get("/methodology")
    text = html.unescape(r.text)
    rows = dict(re.findall(r'<tr><th scope="row">(.*?)</th>.*?<td class="num">(.*?)</td></tr>', text))
    assert rows["B0"] == str(n_b0) and rows["SB"] == str(n_sb)
    for arm in ("SRC:<source>", "D2, D4, D8, D16", "PL:<domain>", "P16"):
        assert rows[arm] == (f"{n_arm} each" if arm != "P16" else str(n_arm)), arm
    full, study = n_b0 + n_sb + n_arm * 17, n_b0 + n_sb + n_arm * 12  # 10 fuentes o 5, más 4 dosis, 2 placebos y P16
    assert f"With 10 sources an experiment has {full:,} runs on each model it covers." in text  # con miles, como la portada
    assert f"The public study, which has no customer sources and runs on Claude, has {study:,}." in text
    assert f"With {n_arm} runs per arm" in text  # la sección de límites tampoco fija el tamaño


async def test_methodology_explains_the_control_block_and_the_dose_reference():
    # 13 dic: mandar una lista de bloqueo cambia la respuesta aunque nada de la lista salga en la búsqueda.
    async with _client(_app()) as c:
        r = await c.get("/methodology")
    text = " ".join(html.unescape(re.sub(r"<[^>]+>", "", r.text)).split())
    rows = dict(re.findall(r'<tr><th scope="row">(.*?)</th><td>(.*?)</td>', html.unescape(r.text)))
    assert rows["B0"] == "Only example.com, a reserved domain that never appears in search results; web search on. The baseline."
    assert "unblocked baseline" not in text
    for needle in (
        "Why the baseline blocks example.com: in a test with Claude on 13 December 2026, sending a block list changed "
        "its answers even when nothing on the list was retrieved. Claude mentioned the brand we were testing in 3 of "
        "40 answers with no block list and in 20 of 40 when the list held only example.com. So every arm with web "
        "search sends a block list, and the arms differ only in what the list holds. We do this for every model we "
        "test.",
        "Each is topped up with P16 domains, so every point of the curve blocks 16 domains.",
        "If the domains seen in earlier experiments run short, placebo domains come from a fixed reserve list.",
        "The dose curve shows the rate with 0, 2, 4, 8 and 16 of the most-retrieved domains blocked, with Wilson "
        "intervals, and a Cochran-Armitage test for a trend. At 0 the curve blocks only the 16 placebo domains (P16). "
        "Reports made before 13 December 2026 used B0 as the 0 point.",
        "A report with fewer than three placebo arms, or with a placebo that fails, shows an alert, and we rerun the "
        "experiment before we send it.",
    ):
        assert needle in text, needle


async def test_methodology_says_how_retrieval_ties_placebos_labels_and_power_work():
    async with _client(_app()) as c:
        r = await c.get("/methodology")
    text = " ".join(html.unescape(r.text).split())
    for needle in (
        # S1 y S5 (R88): la frecuencia es un conteo de corridas de B0, con lugares compartidos y empates por nombre.
        "In the public study, one arm for each of the 5 domains Claude retrieved in the most B0 runs.",
        "The 2, 4, 8 and 16 domains the model retrieved in the most B0 runs.",
        "How often the model retrieved a domain is the number of successful B0 runs with a search result from it, its "
        "subdomains included. Domains retrieved in the same number of runs are taken in alphabetical order, so in the "
        "public study a domain that was not tested may have been retrieved as often as one that was.",
        "each tested source is placed by the number of B0 runs that retrieved it. Its place is 1 plus the number of "
        "domains retrieved in more runs, so sources retrieved in the same number of runs share a place, marked "
        "“tied”.",
        "we report the Spearman correlation between the number of runs and the size of the effect, with tied values "
        "given their average rank. If all those sources were retrieved in the same number of runs, or all had the "
        "same effect, there is no correlation to report.",
        # S2 (R87): una página o un subdominio cuenta solo sus propias URLs.
        "A source given as a page or a subdomain counts only the runs that retrieved a URL inside it, not the runs of "
        "its whole domain.",
        # S3 (R89): el empate del líder va al primer nombre por orden alfabético, y se dice.
        "In the public study, B0 also decides the analyzed brand, the leader: the brand Claude recommended in the "
        "most B0 runs. If several brands tie, the first name alphabetically is analyzed, and the report and the "
        "study name the others.",
        # S7: un placebo se muestra con su intervalo y sin etiqueta.
        "Its difference from the baseline is shown with a 95% interval and no label, as a reference for ordinary "
        "run-to-run variation. If a placebo differs from the baseline as much as a source does, read that source's "
        "effect with care.",
        # S8: una etiqueta puede ir junto a un intervalo que toca el cero.
        "Labels use q, which adjusts for testing several sources at a 10% false discovery rate, while each interval "
        "is a 95% interval for that source alone. So a label can sit beside an interval that touches zero.",
        # S6: la potencia, sin exagerar.
        POWER_200_100,
    ):
        assert needle in text, needle
    assert "about 30 points" not in text and "reliably detectable" not in text
    assert "Its effect is shown like the effect of a source" not in text


def test_the_readme_states_the_power_without_overstating_it():
    readme = (Path(__file__).resolve().parent.parent / "README.md").read_text(encoding="utf-8")
    assert "- " + POWER_200_100 in readme
    assert ("Con 100 corridas por brazo y 200 en la línea base, un cambio de 20 puntos se detecta de 8 a 10 veces de "
            "cada 10 y uno de 15 puntos de 4 a 9 veces de cada 10, según la tasa base y cuántas fuentes se "
            "prueben.") in readme
    assert "With 30 runs per arm" not in readme and "Con 30 corridas por brazo" not in readme
    assert "reliably detectable" not in readme and "se detectan efectos de unos 30 puntos" not in readme


def test_the_readme_states_the_sizes_we_sell():
    # 13 dic: se vende con 200 corridas de B0 y 100 por brazo; el README da los conteos y costos de ese tamaño.
    readme = (Path(__file__).resolve().parent.parent / "README.md").read_text(encoding="utf-8")
    assert ("With 10 sources that is 1,920 runs, about 31.4 USD. In study mode it is 1,420 runs, about 23.1 USD.") in readme
    assert "The validation run on 13 December 2026 had 1,920 runs and cost 28.96 USD." in readme
    assert "`MAX_EXPERIMENT_USD=40`" in readme and "MAX_EXPERIMENT_USD=15" not in readme
    assert "about 231 USD (10 experiments of 1,420 runs)" in readme
    for old in ("590 runs", "440 runs", "9.4 USD", "6.9 USD", "69 USD"):
        assert old not in readme, old


async def test_methodology_describes_the_three_kinds_of_alerts_and_the_leak_line_of_the_report():
    """app/report.py da una alerta de fuga por cada brazo arriba del 2 %, una por cada brazo con menos de la mitad de
    corridas buenas y una sola por respuestas cortadas: un reporte puede traer más de tres, así que la página
    describe las clases de alerta, no cuántas hay."""
    async with _client(_app()) as c:
        r = await c.get("/methodology")
    text = " ".join(html.unescape(r.text).split())
    assert "two alerts" not in text and "three alerts" not in text
    for needle in ("Every report shows the search rate, the errors, the cost and these alerts:",
                   f"a “Leak in {{arm}}” alert for each arm in which more than {LEAK_ALERT:.0%} of the runs still "
                   "retrieved a blocked page;",
                   "an alert for each arm in which fewer than half of the runs succeeded;",  # 2 * ok < corridas
                   f"an alert when more than {TRUNCATED_ALERT:.0%} of the answers were cut off by the length limit.",
                   "worst arm", "adds a “Leak in {arm}” alert for any arm above 2%"):
        assert needle in text, needle
    assert "check the leak rate of a path source" not in text.lower()


@pytest.mark.parametrize("path", ("/privacy", "/terms"))
async def test_legal_pages_name_the_contact_and_end_with_the_lawyer_note(path):
    async with _client(_app()) as c:
        r = await c.get(path)
    assert CONTACT in r.text
    assert r.text.rindex("</section>") < r.text.index(LEGAL_COMMENT) < r.text.index("</main>")  # al final del contenido


async def test_privacy_names_the_law_the_rights_and_the_data():
    async with _client(_app()) as c:
        r = await c.get("/privacy")
    text = html.unescape(r.text)
    for needle in ("André Butrón, Mexico", "LFPDPPP", "Ley Federal de Protección de Datos Personales en Posesión "
                   "de los Particulares", "access", "rectification", "cancellation", "opposition", "ARCO",
                   "email", "company", "date of consent", "hashed IP address", "12 months"):
        assert needle in text, needle


PRIVACY_SENTENCES = (
    "The public pages set no cookies and use no analytics or tracking. The admin area uses one session cookie "
    "for its operator.",
    "We do not sell or share your data with third parties. It is stored outside Mexico, on the server we rent from "
    "Hetzner in Helsinki, Finland (see \"Where your data is stored\" above). Hetzner only stores it on our behalf.",
    "a hashed IP address (we do not store the address itself), which we use to limit repeated sign-ups.",
    "We use your email to contact you about this product. We use the hashed IP address to limit repeated sign-ups "
    "and, on the feedback board, repeated ideas, votes and spam checks, and to count a vote sent without JavaScript.",
    "Deleted data stays in our backups for up to 7 more days.",
    f"You can withdraw your consent at any time by writing to {CONTACT}; we then delete your entry.",
    f"To exercise your ARCO rights, write to {CONTACT} from the email you signed up with (or include it) and say "
    "which right you want to exercise. We reply by email within the period the LFPDPPP sets.",
    "If you think we mishandled your data, you can complain to Mexico's data protection authority, the "
    "Secretaría Anticorrupción y Buen Gobierno.",
    "We will post any change to this notice on this page. Last updated: 14 December 2026.",
)


async def test_privacy_covers_cookies_sharing_withdrawal_arco_complaints_and_changes():
    async with _client(_app()) as c:
        r = await c.get("/privacy")
    text = html.unescape(r.text)
    text = " ".join(text.replace("</a>", "").replace(f'<a href="mailto:{CONTACT}">', "").split())
    for sentence in PRIVACY_SENTENCES:
        assert sentence in text, sentence
    # El hash de red no sirve "solo" para la lista de espera: también para los límites y el voto sin JS del tablero.
    assert "only to limit" not in text and "may be outside Mexico" not in text
    assert "domicile" not in text.lower() and "postal" not in text.lower()
    assert r.text.count(LEGAL_COMMENT) == 1


# Los cinco párrafos del tablero de feedback (Tarea 6 del plan del tablero), en la sección "What we keep".
PRIVACY_FEEDBACK_PARAGRAPHS = (
    "Feedback board. When you suggest an idea we keep your email, the idea, the consent text you accepted, and a "
    "hashed form of your network address. We use them to review the idea and to contact you about it. Approved ideas "
    "are public without your email. We delete the email, the consent text and the hashed address 12 months after you "
    "send the idea, or sooner if you ask; rejected ideas are deleted after 30 days.",
    "Votes. To count one vote per browser, the page stores a random identifier in your browser's local storage. It "
    "is not a cookie, it is not linked to you, we only store a hash of it, and you can clear it from your browser at "
    "any time. Without JavaScript, the vote is counted once per network, using a hash of your network address. "
    "12 months after a vote, we delete its hash and the vote still counts.",
    "Spam check. Idea submissions use a check that runs on our own server and sets no cookies.",
    "Where your data is stored. Our server is rented from Hetzner in Helsinki, Finland.",
    "Withdrawing consent. If you withdraw consent for an idea, we delete your email and keep the idea without it.",
)


async def test_privacy_mentions_feedback_board():
    async with _client(_app()) as c:
        r = await c.get("/privacy")
    what_we_keep = r.text.split("<h2>What we keep</h2>", 1)[1].split("<h2>", 1)[0]
    paragraphs = [" ".join(html.unescape(re.sub(r"<[^>]+>", "", p)).split())
                  for p in re.findall(r"<p>(.*?)</p>", what_we_keep, re.S)]
    for paragraph in PRIVACY_FEEDBACK_PARAGRAPHS:
        assert paragraph in paragraphs, paragraph
    assert r.headers.get("set-cookie") is None


async def test_privacy_does_not_promise_the_hash_is_irreversible():
    async with _client(_app()) as c:
        r = await c.get("/privacy")
    text = html.unescape(r.text).lower()
    for claim in ("cannot recover", "one-way", "irreversible"):
        assert claim not in text, claim
    assert "we do not store the address itself" in text


def test_the_web_container_logs_no_client_address():
    """El aviso dice que la IP solo se guarda con hash: sin log de acceso ni upgrades de WebSocket (uvicorn.error)."""
    dockerfile = (Path(__file__).resolve().parent.parent / "Dockerfile").read_text()
    (cmd,) = [line for line in dockerfile.splitlines() if line.startswith("CMD ")]
    args = json.loads(cmd.removeprefix("CMD "))
    assert args[0] == "uvicorn" and "--no-access-log" in args
    assert args[args.index("--ws") + 1] == "none"


async def test_terms_carry_the_notices_and_no_payments():
    async with _client(_app()) as c:
        r = await c.get("/terms")
    text = html.unescape(r.text)
    for n in NOTICES:
        assert n in text
    assert "No payments are taken" in text and "placements or content" in text


async def test_contact_email_missing_in_dev_is_flagged():
    async with _client(_app(contact_email="")) as c:
        r = await c.get("/privacy")
    assert r.status_code == 200 and "(contact email not configured)" in r.text
    async with _client(_app(contact_email="")) as c:
        r = await c.get("/terms")
    assert "(contact email not configured)" in r.text and "mailto:" not in r.text


# --- Lista de espera ---

@pytest.mark.db
async def test_waitlist_stores_the_signup(store):
    async with _client(_app(store)) as c:
        r = await c.post("/waitlist", data=_form(email="  Ana@Example.com ", company="  Ana SA  "))
    assert r.status_code == 200 and "on the list" in r.text
    (row,) = await _rows(store)
    assert (row["email"], row["company"], row["consent_text"]) == ("ana@example.com", "Ana SA", CONSENT)
    assert row["ip_hash"] == _ip_hash(IP) and row["consent_at"] is not None
    assert IP not in str(row)


@pytest.mark.db
async def test_waitlist_company_is_optional(store):
    async with _client(_app(store)) as c:
        r = await c.post("/waitlist", data=_form(company="   "))
    assert r.status_code == 200
    assert (await _rows(store))[0]["company"] is None


@pytest.mark.db
async def test_waitlist_without_consent_is_400_and_keeps_the_values(store):
    async with _client(_app(store)) as c:
        r = await c.post("/waitlist", data=_form(consent="", company="<b>Ana</b> & Co"))
        assert r.status_code == 400 and FILL in r.text
        assert 'value="ana@example.com"' in r.text
        assert "<b>Ana</b>" not in r.text and "&lt;b&gt;Ana&lt;/b&gt;" in r.text  # escapado
        assert "checked" not in r.text.split('name="consent"')[1].split(">")[0]  # la casilla no se marca sola
        data = _form()
        del data["consent"]  # sin el campo, como un navegador con la casilla sin marcar
        r = await c.post("/waitlist", data=data)
        assert r.status_code == 400 and FILL in r.text
    assert await _rows(store) == []


@pytest.mark.db
@pytest.mark.parametrize("email", ("", "no-at-sign", "a@b", "a b@c.com", "a@@b.com", "x" * 250 + "@b.com"))
async def test_waitlist_rejects_a_bad_email(store, email):
    async with _client(_app(store)) as c:
        r = await c.post("/waitlist", data=_form(email=email))
    assert r.status_code == 400 and "Please enter a valid email address." in r.text
    assert await _rows(store) == []


@pytest.mark.db
async def test_waitlist_rejects_a_long_company(store):
    async with _client(_app(store)) as c:
        r = await c.post("/waitlist", data=_form(company="c" * 121))
        ok = await c.post("/waitlist", data=_form(company="c" * 120))
    assert r.status_code == 400 and "at most 120 characters" in r.text
    assert ok.status_code == 200 and len(await _rows(store)) == 1


@pytest.mark.db
async def test_waitlist_email_length_limit_is_254_characters(store):
    ok, too_long = "x" * 248 + "@b.com", "x" * 249 + "@b.com"
    assert (len(ok), len(too_long)) == (254, 255)
    async with _client(_app(store)) as c:
        assert (await c.post("/waitlist", data=_form(email=ok))).status_code == 200
        r = await c.post("/waitlist", data=_form(email=too_long))
    assert r.status_code == 400 and "Please enter a valid email address." in r.text
    assert [row["email"] for row in await _rows(store)] == [ok]


@pytest.mark.db
@pytest.mark.parametrize("control", ("\x00", "\x01", "\x1f", "\x7f", "\x85", "\t", "\n"))
async def test_waitlist_rejects_control_characters(store, control):
    async with _client(_app(store)) as c:
        bad_email = await c.post("/waitlist", data=_form(email=f"ana{control}@example.com"))
        bad_company = await c.post("/waitlist", data=_form(company=f"Ana{control}SA"))
    assert bad_email.status_code == 400 and "Please enter a valid email address." in bad_email.text
    assert bad_company.status_code == 400 and "Please enter a valid company name." in bad_company.text
    assert "\x00" not in bad_email.text and "\x00" not in bad_company.text
    assert await _rows(store) == []


@pytest.mark.db
async def test_waitlist_honeypot_answers_200_and_saves_nothing(store):
    async with _client(_app(store)) as c:
        trap = await c.post("/waitlist", data=_form(leave_blank="http://spam.example"))
        real = await c.post("/waitlist", data=_form(email="real@example.com"))
    assert trap.status_code == 200 and trap.text == real.text
    assert [r["email"] for r in await _rows(store)] == ["real@example.com"]


@pytest.mark.db
async def test_waitlist_honeypot_wins_over_the_other_checks(store):
    async with _client(_app(store)) as c:
        r = await c.post("/waitlist", data=_form(leave_blank="x", consent="", email="nope"))
    assert r.status_code == 200 and await _rows(store) == []


@pytest.mark.db
async def test_waitlist_21st_post_from_one_ip_is_429_and_keeps_what_was_typed(store):
    app = _app(store)
    async with _client(app) as c:
        for i in range(20):
            r = await c.post("/waitlist", data=_form(email=f"u{i}@example.com"))
            assert r.status_code == 200
        r = await c.post("/waitlist", data=_form(email="u21@example.com", company="<i>Late</i> & Co"))
        assert r.status_code == 429 and r.headers["Retry-After"] == "3600"
        assert LIMIT_MESSAGE in r.text and "Reserve an experiment" in r.text  # la landing, con el formulario
        assert 'value="u21@example.com"' in r.text and "&lt;i&gt;Late&lt;/i&gt; &amp; Co" in r.text
        assert "<i>Late</i>" not in r.text and "checked" not in r.text.split('name="consent"')[1].split(">")[0]
        assert len(await _rows(store)) == 20
    async with _client(app, ip=OTHER_IP) as other:  # otra IP, otro contador, la misma app
        r = await other.post("/waitlist", data=_form(email="u22@example.com"))
        assert r.status_code == 200
    assert len(await _rows(store)) == 21


@pytest.mark.db
async def test_waitlist_limit_counts_every_post_and_is_per_ip(store):
    app = _app(store)
    async with _client(app) as c:
        for _ in range(20):  # los intentos fallidos también cuentan
            assert (await c.post("/waitlist", data=_form(consent=""))).status_code == 400
        assert (await c.post("/waitlist", data=_form())).status_code == 429
    async with _client(app, ip=OTHER_IP) as other:
        assert (await other.post("/waitlist", data=_form())).status_code == 200
    assert [r["ip_hash"] for r in await _rows(store)] == [_ip_hash(OTHER_IP)]


@pytest.mark.db
async def test_waitlist_duplicate_email_answers_the_same_page(store):
    async with _client(_app(store)) as c:
        first = await c.post("/waitlist", data=_form())
        again = await c.post("/waitlist", data=_form(email="ANA@example.com", company="Other"))
    assert first.status_code == again.status_code == 200 and first.text == again.text
    assert len(await _rows(store)) == 1


@pytest.mark.db
async def test_waitlist_lowercases_the_email_before_checking_and_storing(store):
    async with _client(_app(store)) as c:
        first = await c.post("/waitlist", data=_form(email="Ana.Perez@Example.COM"))
        again = await c.post("/waitlist", data=_form(email="ANA.PEREZ@example.com"))
        shouting = await c.post("/waitlist", data=_form(email="X" * 248 + "@B.COM"))
    assert first.status_code == again.status_code == shouting.status_code == 200 and first.text == again.text
    assert [r["email"] for r in await _rows(store)] == ["ana.perez@example.com", "x" * 248 + "@b.com"]


@pytest.mark.db
async def test_waitlist_checks_the_origin_against_the_host(store):
    async with _client(_app(store)) as c:
        same = await c.post("/waitlist", data=_form(email="a@example.com"), headers={"Origin": "http://test"})
        none = await c.post("/waitlist", data=_form(email="b@example.com"))  # sin Origin (un cliente sin navegador)
        cross = await c.post("/waitlist", data=_form(email="c@example.com"), headers={"Origin": "https://evil.example"})
        port = await c.post("/waitlist", data=_form(email="d@example.com"), headers={"Origin": "http://test:8000"})
        null_cross = await c.post("/waitlist", data=_form(email="e@example.com"),
                                  headers={"Origin": "null", "Sec-Fetch-Site": "cross-site"})
        with_port = await c.post("/waitlist", data=_form(email="f@example.com"),
                                 headers={"Origin": "http://test:8000", "Host": "test:8000"})
        # Lo que manda un navegador sin no-referrer: un Origin real y Sec-Fetch-Site. Un Origin real se compara con
        # Host aunque Sec-Fetch-Site diga same-origin.
        fetch_same = await c.post("/waitlist", data=_form(email="g@example.com"),
                                  headers={"Origin": "http://test", "Sec-Fetch-Site": "same-origin"})
        fetch_cross = await c.post("/waitlist", data=_form(email="h@example.com"),
                                   headers={"Origin": "https://evil.example", "Sec-Fetch-Site": "cross-site"})
        forged = await c.post("/waitlist", data=_form(email="i@example.com"),
                              headers={"Origin": "https://evil.example", "Sec-Fetch-Site": "same-origin"})
    assert same.status_code == none.status_code == with_port.status_code == fetch_same.status_code == 200
    assert cross.status_code == port.status_code == null_cross.status_code == 403
    assert fetch_cross.status_code == forged.status_code == 403
    assert "Error 403" in cross.text and "noindex" in cross.text and "evil.example" not in cross.text
    assert [r["email"] for r in await _rows(store)] == ["a@example.com", "b@example.com", "f@example.com",
                                                         "g@example.com"]


@pytest.mark.db
async def test_waitlist_accepts_origin_null_from_the_same_origin_and_refuses_it_cross_site(store):
    """Con `Referrer-Policy: no-referrer` (Caddy, R60) Chrome manda `Origin: null` en todo POST de formulario, el del
    mismo origen incluido: un `null` es un origen desconocido, no un sitio ajeno, y decide `Sec-Fetch-Site`."""
    async with _client(_app(store)) as c:
        same = await c.post("/waitlist", data=_form(email="a@example.com"),
                            headers={"Origin": "null", "Sec-Fetch-Site": "same-origin"})
        bare = await c.post("/waitlist", data=_form(email="b@example.com"), headers={"Origin": "null"})
        cross = await c.post("/waitlist", data=_form(email="c@example.com"),
                             headers={"Origin": "null", "Sec-Fetch-Site": "cross-site"})
        sibling = await c.post("/waitlist", data=_form(email="d@example.com"),
                               headers={"Origin": "null", "Sec-Fetch-Site": "same-site"})
        nav = await c.post("/waitlist", data=_form(email="e@example.com"), headers={"Sec-Fetch-Site": "cross-site"})
        none = await c.post("/waitlist", data=_form(email="f@example.com"), headers={"Sec-Fetch-Site": "none"})
    assert same.status_code == bare.status_code == none.status_code == 200
    assert cross.status_code == sibling.status_code == nav.status_code == 403
    assert [r["email"] for r in await _rows(store)] == ["a@example.com", "b@example.com", "f@example.com"]


@pytest.mark.parametrize("headers", ({"Origin": "https://evil.example"},
                                     {"Origin": "null", "Sec-Fetch-Site": "cross-site"},
                                     {"Sec-Fetch-Site": "same-site"}), ids=("origin", "null-cross-site", "same-site"))
async def test_a_refused_post_points_to_the_form_on_this_site_not_to_an_expired_form(headers):
    """El 403 del admin habla de un formulario vencido (su CSRF); el de la lista de espera dice qué hacer."""
    async with _client(_app()) as c:
        r = await c.post("/waitlist", data=_form(leave_blank="x"), headers=headers)  # la trampa: sin base
    assert r.status_code == 403 and r.headers["content-type"].startswith("text/html")
    assert "Error 403" in r.text and '<meta name="robots" content="noindex">' in r.text and NOT_AFFILIATED in r.text
    assert ORIGIN_MESSAGE in r.text
    assert "expired" not in r.text and "Reload the page" not in r.text and "evil.example" not in r.text


async def test_a_cross_site_post_does_not_use_up_the_visitors_attempts():
    app = _app()
    async with _client(app) as c:
        for _ in range(25):
            assert (await c.post("/waitlist", data=_form(), headers={"Origin": "https://evil.example"})
                    ).status_code == 403
        assert (await c.post("/waitlist", data=_form(leave_blank="x"))).status_code == 200


@pytest.mark.db
async def test_public_pages_set_no_cookies(store):
    # P5: el aviso de privacidad lo promete ("The public pages set no cookies"); solo el admin abre una sesión.
    _, token = await _done(store)
    pages = [*PAGES, "/study", "/feedback", f"/r/{token}"]
    async with _client(_app(store=store)) as c:
        responses = [await c.get(path) for path in pages]
        assert c.cookies == {}
    assert [r.status_code for r in responses] == [200] * len(pages)
    assert "The public pages set no cookies" in responses[PAGES.index("/privacy")].text
    assert [path for path, r in zip(pages, responses) if "set-cookie" in r.headers] == []


async def test_waitlist_needs_no_session_or_csrf():
    """Es un formulario público: sin cookie ni token (R54). El campo trampa responde sin abrir la base."""
    app = _app()
    async with _client(app) as c:
        r = await c.post("/waitlist", data=_form(leave_blank="x"))
    assert r.status_code == 200 and "csrf" not in r.text.lower()
    assert "set-cookie" not in r.headers


async def test_thank_you_page_is_clean_and_not_indexed():
    async with _client(_app()) as c:
        r = await c.post("/waitlist", data=_form(leave_blank="x"))
    low = r.text.lower()
    assert not [w for w in FORBIDDEN if w in low]
    assert "<title>" in low and "Acme" in r.text.split("</title>")[0]
    assert '<meta name="robots" content="noindex">' in r.text


async def test_any_other_exception_gets_the_html_error_page_and_a_log_without_the_form(caplog):
    app = _app()

    @app.post("/boom")
    async def boom(secret: str = Form("")) -> None:
        raise RuntimeError("database exploded: password=hunter2")

    async with _client(app, raise_app_exceptions=False) as c:
        with caplog.at_level(logging.ERROR):
            r = await c.post("/boom", data={"secret": "ana@example.com"})
    assert r.status_code == 500 and r.headers["content-type"].startswith("text/html")
    assert "Error 500" in r.text and "Something went wrong." in r.text
    assert '<meta name="robots" content="noindex">' in r.text and NOT_AFFILIATED in r.text
    assert "hunter2" not in r.text and "RuntimeError" not in r.text and "Traceback" not in r.text
    logged = "\n".join(f"{rec.getMessage()}\n{rec.exc_text or ''}" + "".join(
        traceback.format_exception(*rec.exc_info) if rec.exc_info else []) for rec in caplog.records)
    assert "RuntimeError" in logged and "/boom" in logged and "hunter2" in logged  # el traceback sí
    assert "ana@example.com" not in logged  # lo que mandó la persona, no


def _logged(records) -> str:
    """El mensaje y el traceback de cada línea del registro, como los escribiría el handler."""
    return "\n".join(f"{rec.getMessage()}\n" + "".join(
        traceback.format_exception(*rec.exc_info) if rec.exc_info else []) for rec in records)


async def test_an_unhandled_error_in_a_report_logs_the_route_not_the_secret_token(caplog):
    # P2: el enlace del reporte es la única llave del cliente; un 500 bajo /r/ no la deja en el registro.
    token = "Zq3SecretReportToken9"

    class BrokenStore:
        async def get_experiment_by_token(self, token: str) -> dict:
            raise RuntimeError("the database went away")

    async with _client(_app(store=BrokenStore()), raise_app_exceptions=False) as c:
        with caplog.at_level(logging.ERROR):
            pages = [await c.get(f"/r/{token}"), await c.get(f"/r/{token}/runs.csv")]
    assert [r.status_code for r in pages] == [500, 500] and all(token not in r.text for r in pages)
    logged = _logged(caplog.records)
    assert "Unhandled error in GET /r/{token}\n" in logged and "Unhandled error in GET /r/{token}/runs.csv" in logged
    assert "RuntimeError: the database went away" in logged  # el traceback sí
    assert token not in logged


async def test_every_page_shows_the_logo_and_the_favicon():
    """El encabezado lleva el símbolo de Answershed junto al nombre, y la pestaña el favicon (los dos son SVG locales)."""
    async with _client(_app()) as client:
        page = (await client.get("/")).text
        assert '<link rel="icon" href="/static/brand/answershed-favicon.svg" type="image/svg+xml">' in page
        header = page.split('<header class="site-header">')[1].split("</header>")[0]
        assert '<img class="site-logo" src="/static/brand/answershed-symbol.svg" alt=""' in header
        assert "Acme" in header  # el nombre sigue como texto: el símbolo es decorativo (alt vacío)


@pytest.mark.parametrize("name", ["symbol", "favicon", "mono", "lockup"])
async def test_logo_files_are_served_as_svg_without_scripts(name):
    async with _client(_app()) as client:
        r = await client.get(f"/static/brand/answershed-{name}.svg")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("image/svg+xml")
    assert "<script" not in r.text.lower() and "href=" not in r.text.lower()


# --- Sistema visual del rediseño: navegación, pie, fuentes locales y ningún recurso de terceros ---

def _header(page: str) -> str:
    return page.split('<header class="site-header">')[1].split("</header>")[0]


@pytest.mark.db
async def test_public_nav_and_cta_on_every_public_page(store):
    async with _client(_app(store=store)) as c:
        pages = {path: (await c.get(path)).text for path in (*PAGES, "/study", "/feedback")}
    for path, page in pages.items():
        header = _header(page)
        links = re.findall(r'<a href="([^"]+)">([^<]+)</a>', header)
        nav = [(label, href) for href, label in links if (label, href) in PUBLIC_NAV]
        assert nav == PUBLIC_NAV, path  # los seis, en este orden
        assert re.search(r'<a [^>]*href="/#waitlist"[^>]*>Reserve an experiment</a>', header), path


@pytest.mark.db
async def test_no_banned_framing_on_any_public_page(store):
    """Spec §5.7: ninguna página pública (el estudio y el tablero incluidos) trae una palabra de FORBIDDEN ni promete
    que la IA va a recomendar al cliente, en ninguna variante de mayúsculas."""
    # El estudio con una pregunta publicada, para revisar la plantilla con contenido y no solo su estado vacío.
    await _study_experiment(store, _study_report(SAME), public=True)
    async with _client(_app(store=store)) as c:
        responses = {path: await c.get(path) for path in (*PAGES, "/study", "/feedback")}
    assert {path: r.status_code for path, r in responses.items()} == {path: 200 for path in responses}
    pages = {path: r.text for path, r in responses.items()}
    assert "study-data" in pages["/study"]  # la página del estudio con su contenido, no la de "todavía no hay"
    for path, page in pages.items():
        low = page.lower()
        assert [w for w in FORBIDDEN if w in low] == [], path
        assert not FORBIDDEN_FRAMING.search(page), path


def _css_block(css: str, at_rule: str) -> str:
    """El contenido de los bloques `@media` cuyo encabezado es `at_rule`, juntos."""
    out = []
    for m in re.finditer(re.escape(at_rule) + r"\s*{", css):
        depth, i = 1, m.end()
        while depth:
            depth += {"{": 1, "}": -1}.get(css[i], 0)
            i += 1
        out.append(css[m.end():i - 1])
    assert out, at_rule
    return "\n".join(out)


def _rule(css: str, selector: str) -> str:
    """Las declaraciones de las reglas cuya lista de selectores incluye `selector` exacto."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    found = [body for sels, body in re.findall(r"([^{}]+){([^{}]*)}", css)
             if selector in [" ".join(s.split()) for s in sels.split(",")]]
    assert found, selector
    return " ".join(found)


async def test_the_board_button_style_stays_on_the_board():
    """El botón sólido del tablero no alcanza a otros `.hero`: el segundo botón de la portada sigue blanco."""
    async with _client(_app()) as c:
        css = (await c.get("/static/style.css")).text
        home = (await c.get("/")).text
    assert not re.search(r"\.hero\s+\.button", css)
    assert "box-shadow" in _rule(css, "body.public .board-hero .button")
    feedback = (Path(__file__).resolve().parent.parent / "app/web/templates/feedback.html").read_text()
    assert '<section class="hero board-hero">' in feedback and 'class="button" href="#suggest"' in feedback
    assert "board-hero" not in home and 'class="button"' not in _main(home)


async def test_accent_cards_drop_their_shadow_in_print_and_shrink_it_on_phones():
    async with _client(_app()) as c:
        css = (await c.get("/static/style.css")).text
    printed = _css_block(css, "@media print")
    for selector in ("body.public .card.notices", "body.public .card.headline-card"):
        assert "box-shadow: none" in _rule(printed, selector), selector
    phone = _css_block(css, "@media (max-width: 560px)")
    for selector in ("body.public .card.notices", "body.public .card.headline-card"):
        assert "box-shadow: 3px 3px 0 var(--blue)" in _rule(phone, selector), selector


def test_readme_lists_new_pages():
    readme = (Path(__file__).resolve().parent.parent / "README.md").read_text(encoding="utf-8")
    assert "`/compare`" in readme and "`/why-answershed`" in readme
    assert "app/web/static/fonts/" in readme and "OFL.txt" in readme  # las fuentes locales y su licencia


def _text(page: str) -> str:
    """El texto visible de un fragmento de HTML: sin etiquetas, con las entidades resueltas y los espacios juntados."""
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", page)).split())


def _main(page: str) -> str:
    return page.split("<main")[1].split("</main>")[0]


async def test_compare_page():
    async with _client(_app()) as c:
        r = await c.get("/compare")
    assert r.status_code == 200
    title = r.text.split("<title>")[1].split("</title>")[0]
    assert "Acme" in title and "Compare" in title
    assert re.search(r'<meta name="description" content="[^"]+">', r.text)
    text = _text(_main(r.text))
    for phrase in ("What each tool does, feature by feature", "What a year costs", "Side by side",
                   "When to use them, when to use us",
                   "Competitor details from their public pages, December 2026."):
        assert phrase in text, phrase
    legend = _text(r.text.split('class="cmp-legend"')[1].split("</div>")[0])
    for mark in ("✓", "◐", "✕", "–"):
        assert mark in legend, mark
    # la fila de capacidad (spec §8): "Daily tracking", no "Continuous daily monitoring"
    assert "Daily tracking" in text and "Continuous daily monitoring" not in text
    # las 11 herramientas de la matriz: nosotros y 10 competidores
    matrix = r.text.split('class="cmp-matrix')[1].split("</table>")[0]
    assert len(re.findall(r'<th scope="col"', matrix)) == 12  # la columna de la capacidad más 11 herramientas
    # nuestra fila de la comparación lado a lado lleva los precios de la portada (spec §3)
    ours = re.search(r'<tr class="cmp-us">(.*?)</tr>', r.text, re.S)
    assert ours and "$190" in ours.group(1) and "$490" in ours.group(1)
    assert "$499" not in text and "$1,490" not in text
    # "Not sure which tool you need?" lleva a /why-answershed desde el contenido, no solo desde la navegación
    assert "Not sure which tool you need?" in text
    assert 'href="/why-answershed"' in _main(r.text)
    assert "<script" not in _main(r.text)  # se dibuja en el servidor: la gráfica de costos es HTML y CSS


class _Ancestors(HTMLParser):
    """Para cada <table>, las clases de los elementos que la contienen."""

    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}

    def __init__(self):
        super().__init__()
        self.stack: list[tuple[str, str]] = []
        self.tables: list[list[str]] = []

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.tables.append([cls for _, cls in self.stack])
        if tag not in self.VOID:
            self.stack.append((tag, dict(attrs).get("class") or ""))

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break


async def test_compare_tables_scroll_on_mobile():
    async with _client(_app()) as c:
        page = (await c.get("/compare")).text
        css = (await c.get("/static/style.css")).text
    parser = _Ancestors()
    parser.feed(page)
    assert len(parser.tables) >= 2  # la matriz y la comparación lado a lado
    for classes in parser.tables:
        assert any("table-scroll" in cls.split() for cls in classes), classes
    assert re.search(r"\.table-scroll\s*{[^}]*overflow-x:\s*auto", css)


class _Refs(HTMLParser):
    """Los href/src de <link>, <script>, <img> e <iframe> de una página."""

    def __init__(self):
        super().__init__()
        self.refs: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in ("link", "script", "img", "iframe"):
            self.refs += [value or "" for name, value in attrs if name in ("href", "src")]


async def test_public_pages_reference_no_other_origin():
    async with _client(_app()) as c:
        pages = [(await c.get(path)).text for path in PAGES]
        css = (await c.get("/static/style.css")).text
    for page in pages:
        parser = _Refs()
        parser.feed(page)
        assert parser.refs and not [r for r in parser.refs if r.lower().startswith(("http:", "https:", "//"))]
    low = css.lower().replace(" ", "")
    assert "url(http" not in low and "url('http" not in low and 'url("http' not in low
    assert "url(//" not in low and "url('//" not in low and 'url("//' not in low
    assert "@import" not in low


async def test_fonts_are_served_locally():
    async with _client(_app()) as c:
        license_ = await c.get("/static/fonts/OFL.txt")
        css = (await c.get("/static/style.css")).text
        faces = re.findall(r"@font-face\s*{([^}]*)}", css)
        families = {re.search(r"font-family:\s*['\"]?([^;'\"]+)", f).group(1) for f in faces}
        urls = sorted({u for f in faces for u in re.findall(r"url\(['\"]?(/static/fonts/[^)'\"]+\.woff2)", f)})
        fonts = [await c.get(u) for u in urls]
    assert license_.status_code == 200 and "SIL Open Font License" in license_.text
    assert {"SUSE", "Funnel Sans", "Geist Mono"} <= families
    assert all(re.search(r"url\(['\"]?/static/fonts/[^)]+\.woff2", f) for f in faces)  # ningún otro origen
    assert len(urls) >= 7  # SUSE 600/700, Funnel Sans 400/500/600, Geist Mono 400/500
    assert [r.status_code for r in fonts] == [200] * len(urls)
    assert all(r.headers["content-type"].startswith("font/woff2") for r in fonts)
    assert all(r.content[:4] == b"wOF2" for r in fonts)
    assert not re.search(r"switzer|fontshare|funnel display|offbit", css, re.I)


@pytest.mark.parametrize("path", PAGES)
async def test_footer_keeps_the_affiliation_line(path):
    async with _client(_app()) as c:
        r = await c.get(path)
    footer = r.text.split('<footer class="site-footer">')[1].split("</footer>")[0]
    assert NOT_AFFILIATED in footer
    for href, label in (("/privacy", "Privacy"), ("/terms", "Terms"), ("/feedback", "Feedback")):
        assert f'<a href="{href}">{label}</a>' in footer, label


async def test_anchor_jumps_clear_the_sticky_header():
    """Con más de 1000px el encabezado es sticky (~62px); los saltos a `/#waitlist` no deben quedar debajo."""
    async with _client(_app()) as c:
        css = (await c.get("/static/style.css")).text
    assert re.search(r"\.site-header\s*{[^}]*position:\s*sticky", css)
    wide = re.search(r"@media\s*\(min-width:\s*1001px\)\s*{\s*html\s*{([^}]*)}", css)
    assert wide, "falta el bloque de pantallas anchas con el desplazamiento de las anclas"
    padding = re.search(r"scroll-padding-top:\s*(\d+)px", wide.group(1))
    assert padding and int(padding.group(1)) >= 80


async def test_font_license_lists_one_clean_copyright_line_per_family():
    async with _client(_app()) as c:
        text = (await c.get("/static/fonts/OFL.txt")).text
    lines = [line for line in text.splitlines() if re.match(r"Copyright \d{4} ", line)]
    assert lines == [
        "Copyright 2025 The SUSE Project Authors (https://github.com/SUSE/suse-font)",
        "Copyright 2023 The Funnel Project Authors (https://github.com/Dicotype/Funnel)",
        "Copyright 2024 The Geist Project Authors (https://github.com/vercel/geist-font)",
    ]
    assert ".ttf" not in text


# La página "Why Answershed" (spec §5.5): los competidores de "Answershed vs each alternative" en copy-why.md, un
# bloque por cada uno, con su <h3>.
WHY_COMPETITORS = ("Profound", "Peec AI", "Otterly.AI", "Semrush and Ahrefs", "Scrunch, AthenaHQ and Evertune",
                   "Citant and Avante", "SearchPilot")


async def test_why_page():
    async with _client(_app()) as c:
        r = await c.get("/why-answershed")
    assert r.status_code == 200
    title = r.text.split("<title>")[1].split("</title>")[0]
    assert html.unescape(title) == "Acme vs Profound, Peec AI, Otterly and Semrush · When to use each"
    description = re.search(r'<meta name="description" content="([^"]+)">', r.text)
    assert description and html.unescape(description.group(1)) == (
        "An honest guide to AI visibility tools. Use monitoring to track mentions, audits to find gaps, and Acme to "
        "test which sources actually change an AI's recommendation.")
    main = _main(r.text)
    h1 = re.search(r"<h1[^>]*>(.*?)</h1>", main, re.S)
    assert h1 and html.unescape(re.sub(r"<[^>]+>", "", h1.group(1))) == "Pick the tool that answers your question."
    # "Find your question" baja a la tabla de preguntas; el segundo enlace lleva a la metodología (spec §5.5)
    find = re.search(r'<a [^>]*href="#([\w-]+)"[^>]*>Find your question', main)
    assert find
    target = re.search(rf'<section [^>]*id="{find.group(1)}"[^>]*>(.*?)</section>', main, re.S)
    assert target and "If you're asking" in _text(target.group(1)) and "<table" in target.group(1)
    hero = main.split("</header>")[0]
    assert re.search(r'<a [^>]*href="/methodology"', hero)
    # la gráfica de "Why it pays…" lleva los datos reales de la validación del 13 dic, y lo dice
    chart = re.search(r'<figure class="why-chart"(.*?)</figure>', main, re.S)
    assert chart and "Real data · 13 Dec 2026" in _text(chart.group(1))
    text = _text(main)
    # el copy del ICP de la opción C con dos modelos (copy-final.md, W2, W3 y W8)
    assert ("It depends on the question and the AI. In our CRM test, Claude didn't read g2.com in any of 200 baseline "
            "runs, and blocking it didn't change Insightly's rate beyond noise.") in text
    assert "Does G2, or that press coverage, actually change the AI's answer?" in text
    assert "Being cited and changing the answer can differ" not in text and "press placement" not in text
    assert "changes nothing" not in text and "actually make the AI recommend" not in text
    for phrase in ("Why it pays to know which source carries the weight", "Start with your question",
                   "Use Acme when", "Pick something else when", "Acme vs each alternative",
                   "Track with one, test with the other", "Test the source before you fund it.",
                   "Claude Haiku 5.5 today, through the API with web search. A second model from another AI "
                   "developer is coming soon."):
        assert phrase in text, phrase
    assert "Answershed" not in text  # el nombre sale de product_name
    assert re.search(r'<a [^>]*href="/#waitlist"[^>]*>Reserve an experiment</a>', main)
    assert "sample report" not in text  # todavía no hay un reporte público de muestra
    assert "<script" not in main  # sin JS: la gráfica es HTML y CSS, la FAQ usa <details>


async def test_why_page_has_one_h3_per_competitor():
    async with _client(_app()) as c:
        main = _main((await c.get("/why-answershed")).text)
    section = re.search(r'<section [^>]*aria-labelledby="vs-title"[^>]*>(.*?)</section>', main, re.S)
    assert section
    h3s = [_text(h) for h in re.findall(r"<h3[^>]*>(.*?)</h3>", section.group(1), re.S)]
    assert h3s == [f"Acme vs {name}" for name in WHY_COMPETITORS]


async def test_why_chart_interval_reads_with_the_same_sign_as_the_value():
    """El texto oculto del intervalo usa el mismo signo que el número visible (−28.5 pts → de −35.4 a −20.7), con U+2212."""
    async with _client(_app()) as c:
        main = _main((await c.get("/why-answershed")).text)
    chart = re.search(r'<figure class="why-chart"(.*?)</figure>', main, re.S).group(1)
    values = [" ".join(html.unescape(re.sub(r"<[^>]+>", "", m)).split())
              for m in re.findall(r'<span class="why-bar-value">(.*?)</li>', chart, re.S)]
    assert values == [
        "−28.5 pts, 95% interval from −35.4 to −20.7 pts",
        "+17.5 pts, 95% interval from +5.8 to +28.9 pts",
        "+11.5 pts, 95% interval from +0.1 to +23 pts",
        "+7.5 pts, 95% interval from −3.6 to +19 pts",
        "+5.5 pts, 95% interval from −5.5 to +16.9 pts",
        "+5.5 pts, 95% interval from −5.5 to +16.9 pts",
    ]
    # Solo las dos fuentes con "Moves your rate" van en azul; las demás, en gris.
    assert len(re.findall(r'<i class="why-null"', chart)) == 4


async def test_why_question_table_keeps_its_roles_when_stacked():
    """En un teléfono la tabla pasa a display:block; los role explícitos conservan la tabla para un lector de pantalla."""
    async with _client(_app()) as c:
        main = _main((await c.get("/why-answershed")).text)
    table = re.search(r'<div class="why-q">(.*?)</div>', main, re.S).group(1)
    assert re.search(r'<table role="table"', table)
    assert len(re.findall(r'<(?:thead|tbody) role="rowgroup"', table)) == 2
    rows = re.findall(r"<tr\b[^>]*>", table)
    assert len(rows) == 5 and all('role="row"' in r for r in rows)
    assert len(re.findall(r'<th scope="col" role="columnheader"', table)) == 3
    assert len(re.findall(r'<th scope="row" role="rowheader"', table)) == 4
    assert len(re.findall(r'<td role="cell"', table)) == 8


async def test_why_page_adds_no_copy_beyond_copy_why():
    """El texto de /why-answershed es el de copy-why.md (spec §5.5): sin la línea extra hacia /compare."""
    async with _client(_app()) as c:
        main = _main((await c.get("/why-answershed")).text)
    text = _text(main)
    assert "See every feature and price side by side" not in text and "Full comparison" not in text


async def test_sample_report_zero_tick_sits_on_the_zero_line():
    """El «0» del eje va en left:50%, igual que la línea punteada de `.rep-track::before`, no repartido con space-between."""
    async with _client(_app()) as c:
        css = (await c.get("/static/style.css")).text
    ticks = _rule(css, ".rep-ticks")
    assert "position: relative" in ticks and "space-between" not in ticks
    assert "position: absolute" in _rule(css, ".rep-ticks > span")
    assert "left: 0" in _rule(css, ".rep-ticks > span:nth-child(1)")
    middle = _rule(css, ".rep-ticks > span:nth-child(2)")
    assert "left: 50%" in middle and "translateX(-50%)" in middle
    assert "right: 0" in _rule(css, ".rep-ticks > span:nth-child(3)")
    assert "left: 50%" in _rule(css, ".rep-track::before")


async def test_home_table_says_it_scrolls_on_narrow_screens():
    """La tabla corta de la portada avisa que se desliza, como /compare; el aviso sólo aparece cuando la tabla no cabe."""
    async with _client(_app()) as c:
        home = (await c.get("/")).text
        css = (await c.get("/static/style.css")).text
    assert re.search(r'<p class="cmp-scroll-hint home-scroll-hint" aria-hidden="true">Swipe sideways to see prices →</p>\s*'
                     r'<div class="table-scroll home-table">', home)
    wide = _css_block(css, "@media (min-width: 800px)")
    assert "display: none" in _rule(wide, ".home-scroll-hint")


async def test_story_steps_stay_readable_when_not_active():
    """Los pasos inactivos de «How it works» no bajan de AA: cambian de color (muted, 6.3:1), no de opacidad."""
    async with _client(_app()) as c:
        css = (await c.get("/static/style.css")).text
    plain = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    for sels, body in re.findall(r"([^{}]+){([^{}]*)}", plain):
        if ".step" in sels and ".story" in sels:
            assert "opacity" not in body, sels
    wide = _css_block(css, "@media (min-width: 901px)")
    for tag in ("h3", "p"):
        assert "color: var(--muted)" in _rule(wide, f".story-live .step:not(.on) {tag}")
    assert "color: #6874a8" in _rule(wide, ".story-live .step:not(.on) .step-n")


async def test_focus_ring_is_opaque_enough():
    """El anillo de foco global es azul sólido (5.9:1 sobre blanco), no un halo translúcido de ~2:1."""
    async with _client(_app()) as c:
        css = (await c.get("/static/style.css")).text
    ring = _rule(css, "a:focus-visible")
    assert "outline: 2px solid var(--blue)" in ring and "outline-offset: 3px" in ring
    assert "rgba" not in ring
    assert "outline-color: #aab8ff" in _rule(css, ".join :focus-visible")


async def test_hidden_effect_card_is_hidden_from_screen_readers_too():
    """La tarjeta de efecto oculta usa visibility:hidden (sale del árbol de accesibilidad) sin perder el fundido."""
    async with _client(_app()) as c:
        css = (await c.get("/static/style.css")).text
    off = _rule(css, '.effect[data-on="false"]')
    assert "visibility: hidden" in off and "visibility 0s .2s" in off
    assert "visibility 0s" in _rule(css, ".effect")



# --- Tamaño de venta y validación real (13 dic) ---

def _plain(page: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", page)).split())


@pytest.mark.parametrize(("n_b0", "n_arm", "sentence"), (
    (200, 100, POWER_200_100),
    (60, 30, POWER_60_30),
    (70, 40, "With 40 runs per arm, only effects large enough for that sample show. A smaller effect can be real and "
             "still not show."),
))
async def test_methodology_power_sentence_follows_the_size(n_b0, n_arm, sentence):
    async with _client(_app(n_b0=n_b0, n_arm=n_arm)) as c:
        text = " ".join(html.unescape((await c.get("/methodology")).text).split())
    assert sentence in text
    others = {POWER_200_100, POWER_60_30} - {sentence}
    assert not [o for o in others if o in text]


async def test_methodology_says_rates_describe_the_model_with_a_block_list():
    async with _client(_app()) as c:
        text = _plain((await c.get("/methodology")).text)
    assert ("Rates describe the model with a block list. Every arm with web search sends one, so effects compare like "
            "with like, but the list itself changes the answers: in our validation with Claude on 13 December 2026, "
            "answers recommended 7.3 brands on average when the list blocked only example.com and 5.3 with no list, "
            "and the brand we tested appeared in 61 of 200 answers against 6 of 200. Read a report's rates against "
            "its baseline, not as how often the model recommends a brand by default.") in text


async def test_landing_shows_the_real_validation():
    async with _client(_app()) as c:
        page = (await c.get("/")).text
    text = _plain(page)
    for needle in (
        "Your buying question, asked over 1,000 times, with one source missing at a time.",
        "We ask an AI model your buying question more than a thousand times and block each source you want to test "
        "in a random share of the runs. In our CRM test with Claude, blocking toolradar.com cut Insightly's "
        "recommendation rate from 30.5% to 2%. Insightly is not a client.",
        "Ask one buying question more than a thousand times",
        "Runs 1–200 · baseline 30.5%",
        "In our CRM test, almost every page it read was a “best CRM” list, several of them on software vendors' own "
        "blogs. The same ten lists came up in 196 of 200 runs, and Claude recommended Insightly in 61 of those 200 "
        "baseline runs (30.5%).",
        "In a random share of runs, Claude's web search can't return toolradar.com.",
        "With toolradar.com blocked, Claude recommended Insightly in 2% of runs instead of 30.5%. That 28.5-point drop "
        "(95% interval: 20.7 to 35.4) is how much of Insightly's recommendation rested on toolradar.com that day.",
        "“What's the best CRM for a small marketing agency?”",
        "Model tested: Claude Haiku 5.5 · web search · 1,920 runs · 13 Dec 2026",
        "30.5% Insightly's rate with every source available",
        "2 of 10 sources moved it beyond noise",
        "0 of 1,920 runs retrieved a blocked page",
        "toolradar.com −28.5 pts , 95% interval from −35.4 to −20.7 pts",
        "bestcrmforconsultants.com +17.5 pts , 95% interval from +5.8 to +28.9 pts",
        "capterra.com −0.5 pts , 95% interval from −11 to +10.8 pts",
        "placebo: P16 (16 sites) +5.5 pts",
        "Real data from our validation run on 13 December 2026. Insightly is not a client; we picked it to test the "
        "method. Rates are measured with a block list on (see Methodology, Limits).",
        "About 1,920 per model for an Experiment with 10 sources and 1,220 for a Pilot with 3",
        "In our CRM test, Claude didn't read g2.com or capterra.com in any of 200 baseline runs.",
    ):
        assert needle in text, needle
    for old in ("Sample data, for illustration", "440", "Hundreds of runs", "hundreds of", "G2, Reddit and the press",
                "g2.com blocked", "38%", "toolradar.com largest effect", "Claude never read g2.com"):
        assert old not in text, old
    # Solo las dos fuentes con "Moves your rate" van resaltadas; productive.io (posible) no, aunque su intervalo no
    # toque el cero.
    assert len(re.findall(r'class="rep-val rep-moved"', page)) == 2


async def test_landing_js_uses_the_real_validation():
    async with _client(_app()) as c:
        js = (await c.get("/static/landing.js")).text
    for needle in ("{ d: 'toolradar.com', eff: -28.5, ci: [-35.4, -20.7], label: 'moves' }",
                   "{ d: 'productive.io', eff: 11.5, ci: [0.1, 23.0], label: 'possible' }",
                   "var BASE = 30.5", "'Insightly', 'Other brands'", "Runs 1–200 · baseline",
                   "Effect of toolradar.com · [−35.4, −20.7]"):
        assert needle in js, needle
    for old in ("Illustrative example", "eff: -24", "Runs 1–440", "Competitor A", "Math.round(shown)"):
        assert old not in js, old


async def test_why_page_shows_the_real_validation():
    async with _client(_app()) as c:
        page = (await c.get("/why-answershed")).text
    text = _plain(page)
    for needle in (
        "“Claude retrieved toolradar.com for every answer” invites the next question. “Without it, Claude "
        "recommended Insightly 28.5 points less often (95% interval: 20.7 to 35.4)” answers it.",
        "Real data · 13 Dec 2026",
        "Change in Insightly's recommendation rate when each site is blocked",
        "toolradar.com −28.5 pts , 95% interval from −35.4 to −20.7 pts",
        "bestcrmforconsultants.com +17.5 pts",
        "placebo (16 sites) +5.5 pts",
        "Claude retrieved all five sites in each of the 200 baseline runs, and only two moved the rate.",
        "Insightly is not a client; we picked it to test the method.",
    ):
        assert needle in text, needle
    assert "give or take 8" not in text and "Illustrative" not in text


async def test_link_preview_tags_on_every_public_page():
    async with _client(_app()) as c:
        home = (await c.get("/")).text
        compare = (await c.get("/compare")).text
        image = await c.get("/static/brand/answershed-og.png")

    def og(page: str, prop: str) -> str:
        m = re.search(rf'<meta property="og:{prop}" content="([^"]*)">', page)
        assert m, prop
        return html.unescape(m.group(1))

    assert og(home, "title") == "Acme · See which sources move AI recommendations about your brand"
    assert og(home, "site_name") == "Acme"
    assert og(home, "image").startswith("http") and og(home, "image").endswith("/static/brand/answershed-og.png")
    assert (og(home, "image:width"), og(home, "image:height")) == ("1200", "630")
    assert '<meta name="twitter:card" content="summary_large_image">' in home
    assert "Compare" in og(compare, "title") and og(compare, "title") != og(home, "title")
    assert image.status_code == 200 and image.headers["content-type"] == "image/png"
    assert image.content[16:24] == (1200).to_bytes(4, "big") + (630).to_bytes(4, "big")  # tamaño en la cabecera IHDR


# --- Copy del ICP de la opción C con dos modelos (14 dic, docs/superpowers/specs/2026-12-14-copy-icp/copy-final.md) ---

# Las páginas públicas nunca nombran al segundo modelo ni a su empresa: es "a second model from another AI developer".
SECOND_MODEL_NAMES = ("openai", "chatgpt", "gpt-")
WHICH_AI_ANSWER = (
    "Claude Haiku 5.5 today, through the API with web search. A second model from another AI developer is coming "
    "soon. Each model will run the full experiment and get its own results, and each report names the model it tested. "
    "They search the web with different tools, so a site that moves one can leave the other unchanged. Answers in "
    "consumer apps can differ.")


@pytest.mark.db
async def test_public_pages_never_name_the_second_model(store):
    # El estudio con una pregunta publicada y el tablero con las ideas sembradas, para revisar las plantillas con
    # contenido y no solo vacías.
    await _study_experiment(store, _study_report(SAME), public=True)
    await seed_feedback_mod.seed(store, set())
    paths = ("/", "/why-answershed", "/compare", "/terms", "/privacy", "/methodology", "/study", "/feedback")
    async with _client(_app(store=store)) as c:
        responses = {path: await c.get(path) for path in paths}
    assert {path: r.status_code for path, r in responses.items()} == {path: 200 for path in paths}
    assert "study-data" in responses["/study"].text
    assert "Test a second AI model" in responses["/feedback"].text
    for path, r in responses.items():
        low = r.text.lower()
        assert [name for name in SECOND_MODEL_NAMES if name in low] == [], path
        assert [w for w in FORBIDDEN if w in low] == [], path
        footer = r.text.split('<footer class="site-footer">')[1].split("</footer>")[0]
        assert NOT_AFFILIATED in footer, path


async def test_landing_carries_the_icp_copy():
    async with _client(_app()) as c:
        page = (await c.get("/")).text
    hero = page.split("</section>")[0]
    assert '<p class="label center">For software brands Claude already recommends</p>' in hero
    ctas = hero.index('<div class="ctas">')
    line = ('<p class="hint">Not sure it recommends you? Before you pay, a free baseline check shows how often it does '
            'and which sites it reads.</p>')
    assert line in hero and hero.index(line) > ctas  # bajo los botones
    pricing = _plain(re.search(r'<section [^>]*id="pricing"[^>]*>(.*?)</section>', page, re.S).group(1))
    for needle in (
        "Early-access pricing, in US dollars. One experiment is one buying question on one date. A Pilot tests one AI "
        "model. An Experiment and a Re-test run on every model we test, with separate results for each: Claude today, "
        "and a second model from another AI developer soon.",
        "Within 3 business days, we email you how often Claude recommended you, with its interval, the sites it read, "
        "and whether an experiment is worth it. Experiments are for brands Claude already recommends.",
        "10 founding pilots, free. Of the companies Claude already recommends, the first 10 we accept get a free Pilot "
        "on Claude.",
        "Of the companies Claude already recommends, the first 10 we accept get it free on Claude, in exchange for a "
        "case study.",
        "The experiment in our sample report passed all three checks.",
        "Model tested today: Claude Haiku 5.5, through the API with web search. A second model from another AI "
        "developer is coming soon. Each report names the model it tested.",
    ):
        assert needle in pricing, needle
    faq = re.findall(r"<details><summary>(.*?)</summary><p>(.*?)</p></details>", page, re.S)
    answers = {html.unescape(q): _plain(a) for q, a in faq}
    assert answers["Which AI do you test?"] == WHICH_AI_ANSWER
    assert answers["What if Claude doesn't recommend us yet?"].startswith(
        "An experiment measures how your rate changes when the model can't read each source.")
    assert len(faq) == 8


async def test_why_page_carries_the_two_model_copy():
    async with _client(_app()) as c:
        main = _main((await c.get("/why-answershed")).text)
    faq = re.findall(r"<summary>(.*?)</summary>\s*<p>(.*?)</p>", main, re.S)
    answers = {html.unescape(q): _plain(a) for q, a in faq}
    assert answers["Which AI do you test?"] == WHICH_AI_ANSWER
    assert "Why does AI recommend a competitor with fewer reviews?" in answers and len(faq) == 6
    pairs = [(_plain(dt), _plain(dd)) for dt, dd in re.findall(r"<dt>(.*?)</dt>\s*<dd>(.*?)</dd>", main, re.S)]
    assert ("You need many AI assistants covered today.",
            "We test Claude today and are adding a second AI model. Monitoring tools cover many more.") in pairs
    assert pairs[0][0] == "Claude already recommends you for your buying question."  # la opción C va primero


async def test_compare_terms_and_methodology_carry_the_two_model_copy():
    async with _client(_app()) as c:
        compare = (await c.get("/compare")).text
        terms = _plain((await c.get("/terms")).text)
        methodology = _plain((await c.get("/methodology")).text)
    assert ('<p class="hint">Experiments are for brands Claude already recommends for their buying question. A free '
            'baseline check tells you whether it does.</p>') in compare
    assert ("Acme runs experiments on AI models through their APIs with web search: today, Claude Haiku 5.5, and soon "
            "a second model from another AI developer. Each report names the model it tested. For each source you give "
            "us, it measures how that model's recommendation rate for your brand changes when the source is "
            "blocked.") in terms
    assert ("No affiliation Not affiliated with or endorsed by Anthropic or any other AI developer. Claude is a product "
            "of Anthropic. We only measure the models we test.") in terms
    for needle in (
        "We measure AI models through their APIs with web search: Claude Haiku 5.5 today, and soon a second model from "
        "another AI developer. Each report names the model it tested. We do not measure consumer AI apps, and a result for one model says little "
        "about another.",
        "Sources in a report link to the page the model read.",
        "When an experiment covers two models, each runs the full design on its own and gets its own results. We "
        "never average across models.",
    ):
        assert needle in methodology, needle
