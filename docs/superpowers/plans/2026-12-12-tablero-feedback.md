# Tablero de feedback público · plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `/feedback`, una página pública donde cualquiera propone ideas moderadas y vota con un voto por navegador. La protege ALTCHA, André la modera desde el admin y arranca con las 8 ideas del equipo.

**Architecture:** Un router público nuevo (`app/web/feedback.py`) y un módulo de captcha (`app/web/altcha.py`) sobre la app FastAPI actual. Se agregan dos tablas en `app/schema.sql` con métodos en `app/store.py`, y una pantalla de moderación dentro de `app/web/admin.py`. Reutiliza las defensas de la lista de espera: el mismo origen, `Hits`, el campo trampa y el hash de red.

**Tech Stack:** FastAPI, Jinja2 (autoescape), HTMX, Postgres 16 (psycopg), Redis (`Hits`), `altcha` (biblioteca Python) y el widget web de ALTCHA guardado localmente.

**Spec:** `docs/superpowers/specs/2026-12-12-tablero-feedback-design.md`

## Global Constraints

- Ninguna página pública ni ningún POST del tablero manda `set-cookie`, igual que `test_public_pages_set_no_cookies`.
- Ninguna de las palabras de `tests/conftest.py::FORBIDDEN` aparece en `/feedback`, en sus plantillas ni en las ideas sembradas.
- **Todo POST público** pasa primero por `_same_origin(request)`; si falla, responde 403 con `error.html`. Ningún voto se hace por GET.
- **Texto plano siempre:** se usa el autoescape de Jinja y nunca `|safe` con texto de una idea. Las URLs nunca se convierten en enlaces.
- **El correo de quien propone** nunca aparece en el HTML público.
- **Límites por red, con `hits_of(request).hit`:**
  - `feedback-idea:{ip_hash}` 20 por 3,600 s;
  - `feedback-vote:{ip_hash}` 300 por 3,600 s;
  - `altcha-challenge:{ip_hash}` 60 por 3,600 s.
- **Hashes:**
  - `ip_hash = sha256(secret_key + client_ip)`, como `public.py:127`;
  - con token: `voter_hash = sha256(secret_key + token + ":vote")`;
  - sin token: `voter_hash = sha256(secret_key + client_ip + ":vote")`.
- **Token de votante:** UUID en texto, validado con `^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$` (minúsculas). Si no tiene ese formato: 400.
- **Campos de una idea:**
  - título de 4 a 90 caracteres después de `strip()`;
  - descripción de hasta 1,000;
  - sin caracteres de control (`_has_control_chars`), aunque en la descripción se permiten los saltos de línea `\n`;
  - correo con las reglas de `public.py` (`EMAIL`, `EMAIL_MAX`, `EMAIL_MESSAGE`);
  - consentimiento obligatorio.
- **Estados:** `pending`, `under_review`, `planned`, `in_progress`, `shipped`, `rejected`.
  - Públicos: `under_review`, `planned`, `in_progress`, `shipped`.
  - Etiquetas: "Under review", "Planned", "In progress", "Shipped".
- **ALTCHA:**
  - biblioteca de Python `altcha>=1.0.0` (por CVE-2025-68113); usar la última 2.x publicada;
  - widget oficial en su versión "external", en `app/web/static/vendor/`, sin CDN;
  - llave `ALTCHA_HMAC_KEY` (Settings `altcha_hmac_key`); si está vacía, se deriva como `hmac(secret_key, b"altcha")`;
  - el reto vence a los **20 minutos**;
  - un reto ya usado se rechaza con `hit(f"altcha-used:{salt}", 1, 1200)`.
- **Copy público (inglés, exacto):**
  - título: "Help shape {{ product_name }}";
  - subtítulo: "Tell us what you'd test, or vote on what others asked for.";
  - aviso: "Votes help us decide what to build next. They aren't promises.";
  - gracias: "Thanks. We review every idea before it goes live, usually within a few days.";
  - vacío: "Nothing here yet. Be the first to suggest one.";
  - marca de equipo: "From the team";
  - error de captcha: "Please complete the check and try again.";
  - sin JS: "Please turn on JavaScript to send an idea. Voting works without it."
- **Commits:** con la identidad de git de André, mensaje en español y sin coautor. Rama `funciones-dic-12`.
- **Calidad:** `uv run pytest -q -W error` en verde al cerrar cada tarea.

*Ruling: la spec dice que el reto vence a los 5 minutos y aquí usamos 20. La investigación de seguridad recomienda 20 para que no venza mientras alguien escribe. Si es un error, una idea escrita despacio pediría un reto nuevo (el widget lo hace solo).*

## Review Focus

1. **Una idea con HTML, una URL larga o una palabra sin espacios:** el HTML sale escapado, nada se vuelve enlace y la tarjeta no se desborda (`overflow-wrap: anywhere`). Lo prueba la Tarea 3.
2. **Doble clic o dos votos simultáneos con el mismo token:** el resultado es 0 o 1 voto, nunca un 500 ni un voto doble. Lo prueba la Tarea 4.
3. **Un id de idea que no existe, que no es un número o que pertenece a una idea pendiente:** responde 404 o la página de error de siempre, nunca un 500. Lo prueba la Tarea 4.
4. **Un ALTCHA basura** (base64 roto, JSON inválido o un campo de otro tamaño): responde 400 con el mensaje de captcha, nunca un 500. Lo prueba la Tarea 2.
5. **Un título con emoji o acentos cerca del límite:** cuenta caracteres, no bytes. 90 emojis pasan y 91 no. Lo prueba la Tarea 3.

---

### Task 1: Tablas y métodos del tablero en el store

**Files:**
- Modify: `app/schema.sql` (al final)
- Modify: `app/store.py` (después de `add_waitlist`)
- Test: `tests/test_store.py`

**Interfaces:**
- Produces, en `Store`:
  - `add_idea(*, title: str, body: str, email: str | None, consent_text: str | None, ip_hash: str | None, from_team: bool = False, status: str = "pending") -> int`. Devuelve el id y fija `approved_at = now()` si el estado no es `pending`.
  - `public_ideas(*, sort: str = "top", status: str | None = None) -> list[dict]`. Solo estados públicos. Cada fila trae `id, title, body, status, from_team, approved_at, votes`. `top` ordena por `votes DESC, approved_at DESC, id DESC`; `new` por `approved_at DESC, id DESC`.
  - `idea(id: int) -> dict | None`, con todas las columnas y `votes`.
  - `toggle_vote(idea_id: int, voter_hash: str) -> tuple[bool, int] | None`. Devuelve `(votada_ahora, votos)`, o `None` si la idea no es pública.
  - `voted_idea_ids(voter_hash: str) -> list[int]`.
  - `pending_ideas() -> list[dict]` y `published_ideas_admin() -> list[dict]` (públicas, más recientes primero, con `votes` y `email`).
  - `count_pending_ideas() -> int`.
  - `set_idea_status(id: int, status: str) -> bool`. Al pasar de `pending` a público fija `approved_at`.
  - `update_idea(id: int, *, title: str, body: str) -> bool`.
  - `delete_idea(id: int) -> bool`.
  - `idea_titles() -> set[str]`, para la siembra idempotente.

- [ ] **Step 1: Escribir las pruebas que fallan** en `tests/test_store.py`, todas `@pytest.mark.db`:
  - `test_pending_idea_is_not_public`: `add_idea(...)` con el estado por omisión → `public_ideas() == []`. Tras `set_idea_status(id, "under_review")`, aparece con `votes == 0` y `approved_at` no nulo.
  - `test_toggle_vote_adds_then_removes`: `toggle_vote(i, "h1") == (True, 1)`, luego `toggle_vote(i, "h1") == (False, 0)`, y `toggle_vote(i, "h2")` seguido de `toggle_vote(i, "h3")` deja 2.
  - `test_toggle_vote_on_pending_or_missing_idea_is_none`: devuelve `None` para una idea `pending`, una `rejected` y el id `999999`.
  - `test_public_ideas_sort_and_filter`: tres ideas con 2, 0 y 1 votos. `sort="top"` da el orden 2, 1, 0. `sort="new"` ordena por `approved_at`. `status="planned"` deja solo las planeadas.
  - `test_delete_idea_removes_votes`: la fila de `feedback_vote` desaparece (`ON DELETE CASCADE`).
  - `test_concurrent_toggle_same_voter_never_double_counts`: `asyncio.gather` de dos `toggle_vote(i, "h")` → el conteo final está en `{0, 1}` y no hay excepción.

- [ ] **Step 2: Correrlas y ver que fallan.** `uv run pytest -q tests/test_store.py -k "idea or vote"` debe fallar con `AttributeError` o con la tabla inexistente.

- [ ] **Step 3: Implementar.**
  - **Tablas:** `feedback_idea` y `feedback_vote` en `app/schema.sql`, exactamente como la §5.6 de la spec.
  - **Métodos:** con `_fetchall`, `_fetchone` y `_execute` y parámetros `%s`. El conteo de votos sale de `LEFT JOIN … COUNT(v.voter_hash)`.
  - **`toggle_vote`:** en una sola transacción, primero `INSERT … ON CONFLICT DO NOTHING RETURNING`; si no insertó nada, `DELETE`. Antes comprueba que la idea sea pública.

- [ ] **Step 4: Correr las pruebas y ver que pasan.** El mismo comando de arriba debe dar PASS; después, la suite completa.

- [ ] **Step 5: Commit.** Mensaje: `Tablero: tablas feedback_idea y feedback_vote y sus métodos en el store (voto con interruptor atómico)`

### Task 2: ALTCHA autoalojado

**Files:**
- Create: `app/web/altcha.py`
- Modify: `app/config.py` (campo `altcha_hmac_key: str = ""`), `pyproject.toml` y `uv.lock` (`uv add "altcha>=1.0.0"`), `app/web/main.py` (incluir `altcha_router`)
- Create: `app/web/static/vendor/altcha.min.js` (build "external" del widget oficial, más su worker si el build lo separa) y una nota de versión en `app/web/static/vendor/README` (si existe; si no, en un comentario al inicio del JS)
- Test: `tests/test_web_altcha.py`

**Interfaces:**
- Produces:
  - `GET /altcha/challenge` → JSON del reto, con límite `altcha-challenge:{ip_hash}`. Si se pasa: 429.
  - `altcha_key(settings: Settings) -> bytes`.
  - `async def verify_altcha(request: Request, payload: str) -> bool`. Devuelve `True` solo si la firma es válida, el reto no venció y no se había usado. Lo marca como usado con `hits_of(request).hit(f"altcha-used:{salt}", 1, 1200)`. Cualquier entrada basura devuelve `False` sin lanzar excepción.
- Consumes: `hits_of`, `client_ip` y `settings_of` de `app/web/common.py` y `app/web/security.py`.

- [ ] **Step 1: Pruebas que fallan** en `tests/test_web_altcha.py`. El payload válido se arma con la función de resolver de la biblioteca (`altcha.solve_challenge` o la equivalente de la versión instalada):
  - `test_challenge_is_json_and_sets_no_cookie`.
  - `test_solved_challenge_verifies_once`: `verify_altcha` da `True` la primera vez y `False` la segunda (CVE-2025-68113).
  - `test_expired_challenge_fails`: un reto creado con `expires` en el pasado.
  - `test_garbage_payloads_fail_without_raising`: con `""`, `"%%%"`, base64 de `"{}"`, base64 de `"[]"` y un payload válido con la firma alterada, todo da `False`.
  - `test_challenge_rate_limit`: la petición 61 desde la misma IP da 429.
  - `test_altcha_key_derives_from_secret_when_empty`: es distinta de `secret_key.encode()` y estable entre llamadas.

- [ ] **Step 2: Ver que fallan.** `uv run pytest -q tests/test_web_altcha.py`

- [ ] **Step 3: Implementar.** `uv add "altcha>=1.0.0"`. Antes de escribir código, leer el README de la versión instalada: sacar de ahí los nombres exactos de crear, verificar y resolver, y qué versión del widget es compatible. Descargar ese widget (build "external") del registro de npm a `static/vendor/` y anotar la versión. El reto vence a los 20 min.

- [ ] **Step 4: Ver que pasan,** la suite completa incluida.

- [ ] **Step 5: Commit.** Mensaje: `Tablero: ALTCHA autoalojado (reto firmado de 20 min, un solo uso en Redis, widget local)`

### Task 3: Página pública y proponer ideas

**Files:**
- Create: `app/web/feedback.py` (`feedback_router`), `app/web/templates/feedback.html`, `app/web/templates/_feedback_idea.html`, `app/web/templates/feedback_done.html`
- Modify: `app/web/main.py` (incluir el router), `app/web/templates/public.html` (enlace "Feedback" en la navegación principal y en el footer), `app/web/static/style.css` (estilos mínimos y `.idea-body { overflow-wrap: anywhere; white-space: pre-line; }`)
- Test: `tests/test_web_feedback.py`

**Interfaces:**
- Consumes: `Store.add_idea` y `Store.public_ideas` (Tarea 1), `verify_altcha` (Tarea 2), y `_same_origin`, `_has_control_chars`, `EMAIL`, `EMAIL_MAX` y `EMAIL_MESSAGE` de `app/web/public.py`. Si se mueven a `common.py`, hay que dejar los nombres importables desde `public.py`.
- Produces:
  - `GET /feedback?sort=top|new&status=<público>`. Un valor desconocido se trata como el valor por omisión, no como error.
  - `POST /feedback/ideas`, con los campos de formulario `title`, `body`, `email`, `consent`, `leave_blank` y `altcha`.
  - El constante `FEEDBACK_CONSENT_TEXT = "I agree to be contacted about this idea and accept the privacy notice."`
  - El parcial `_feedback_idea.html`, que recibe `idea` y `voted: bool`. Lo reutiliza la Tarea 4.

- [ ] **Step 1: Pruebas que fallan** en `tests/test_web_feedback.py`. Usan el mismo patrón `_app` y `_client` que `test_web_public.py` y parchean `verify_altcha` con monkeypatch para que devuelva `True` o `False`.
  - `test_feedback_page_copy_no_cookies_no_forbidden`: el título, el subtítulo, el aviso y el mensaje de vacío exactos de las Global Constraints aparecen en la página; no hay `set-cookie`; ninguna palabra de `FORBIDDEN` aparece.
  - `test_submit_flow_keeps_idea_hidden_until_approved`: un POST válido da 200 con el texto de gracias exacto, la idea no aparece en `/feedback` y `store.pending_ideas()` tiene una.
  - **`test_submit_validation_order`** (parametrizada):
    - origen ajeno → 403;
    - envío 21 en una hora → 429 con `Retry-After: 3600`;
    - campo trampa lleno → página de gracias y nada guardado;
    - ALTCHA en `False` → 400 con "Please complete the check and try again.";
    - sin consentimiento → 400;
    - correo inválido → 400 con `EMAIL_MESSAGE`;
    - título de 3 o de 91 caracteres → 400;
    - descripción de 1,001 → 400;
    - título con `\x07` → 400.
  - `test_title_length_counts_characters`: 90 × "🙂" pasan y 91 no.
  - `test_idea_text_is_escaped_and_never_linked`: se aprueba una idea con título `<script>alert(1)</script>` y descripción `see https://spam.example`. La página no contiene `<script>alert(1)`, tampoco `href="https://spam.example`, y sí contiene el texto escapado.
  - `test_email_never_public`: el correo de la idea aprobada no aparece en `/feedback`.
  - `test_from_team_badge_and_status_label`: una idea del equipo muestra "From the team" y la etiqueta "In progress".
  - `test_unknown_sort_or_status_falls_back`: `?sort=zzz&status=pending` da 200 y no muestra ideas pendientes.

- [ ] **Step 2: Ver que fallan.** `uv run pytest -q tests/test_web_feedback.py`

- [ ] **Step 3: Implementar.**
  - **Orden de validación:** el de la §5.2 de la spec, igual que `join_waitlist`.
  - **Formulario:** sin JS, el widget no se monta y en su lugar aparece `<noscript>` con el mensaje exacto de "sin JS".
  - **Widget:** se carga solo en `/feedback`, con `<script src="/static/vendor/…" defer>` y `challengeurl="/altcha/challenge"`.
  - **Al guardar:** se usa `FEEDBACK_CONSENT_TEXT` y el `ip_hash`.

- [ ] **Step 4: Ver que pasan,** con la suite completa. `test_public_pages_set_no_cookies` sigue en verde. Si la lista `PAGES` de esa prueba es fija, se le agrega `/feedback`.

- [ ] **Step 5: Commit.** Mensaje: `Tablero: página /feedback y envío de ideas (origen, límite, trampa, ALTCHA, validación; ocultas hasta aprobar)`

### Task 4: Votar con un voto por navegador

**Files:**
- Modify: `app/web/feedback.py`, `app/web/templates/_feedback_idea.html`, `app/web/templates/feedback.html`
- Create: `app/web/static/feedback.js`
- Test: `tests/test_web_feedback.py`

**Interfaces:**
- Consumes: `Store.toggle_vote` y `Store.voted_idea_ids` (Tarea 1), y el parcial de la Tarea 3.
- Produces:
  - **`POST /feedback/ideas/{idea_id}/vote`** (campo `voter`, opcional):
    - con la cabecera `HX-Request` → el parcial del botón, con el conteo y el estado;
    - sin ella → 303 a `/feedback`.
  - **`POST /feedback/my-votes`** (campo `voter`, obligatorio) → `{"ids": [int, ...]}`.
  - **`static/feedback.js`:**
    - crea y guarda el token con la llave `localStorage["answershed-voter"]` (`crypto.randomUUID()`);
    - lo copia a cada `<input name="voter">`;
    - llama a `/feedback/my-votes` y marca las ideas votadas con la clase `voted` y `aria-pressed="true"`.

- [ ] **Step 1: Pruebas que fallan:**
  - `test_vote_toggles_per_token`: con el token A, dos POST dejan 0; con A y con B, desde la misma IP, quedan 2.
  - `test_vote_without_token_counts_per_network`: sin `voter`, dos IPs suman 2 y la misma IP dos veces deja 0.
  - `test_bad_token_is_400`: `voter="abc"` y un UUID en mayúsculas → 400.
  - `test_vote_missing_or_pending_or_non_numeric_is_404_not_500`: con `/feedback/ideas/999999/vote`, con una idea pendiente y con `/feedback/ideas/x/vote`, ninguno responde 5xx (404 o 422 con la página de error).
  - `test_vote_cross_origin_403_and_rate_limit_429`: el voto 301 da 429.
  - `test_vote_htmx_returns_partial_and_plain_redirects`.
  - `test_my_votes_lists_only_this_token`.
  - `test_double_submit_same_token_never_500`: un `asyncio.gather` de dos POST → los dos responden con status < 500 y el conteo final está en `{0, 1}`.
  - `test_vote_and_my_votes_set_no_cookie`.
  - `test_feedback_js_uses_local_storage_not_cookies`: el JS servido contiene `localStorage`, `randomUUID` y `answershed-voter`, y no contiene `document.cookie`.

- [ ] **Step 2: Ver que fallan.**

- [ ] **Step 3: Implementar.**
  - **Pasos del voto:** el de la §5.3 de la spec: el mismo origen, el límite de votos y la validación del token.
  - **Identidad:** `voter_hash` sale del token, o de la red si no hay token.
  - **Respuesta:** si `toggle_vote` devuelve `None`, 404.
  - **Formularios de voto:** `hx-post`, `hx-swap="outerHTML"` y un `<input type="hidden" name="voter">`.

- [ ] **Step 4: Ver que pasan,** con la suite completa.

- [ ] **Step 5: Commit.** Mensaje: `Tablero: votos con interruptor, un voto por navegador (token en localStorage, sin cookies) y por red sin JS`

### Task 5: Moderación en el admin

**Files:**
- Modify: `app/web/admin.py` (rutas bajo `admin_router`, que ya exige sesión), `app/web/templates/admin/_nav.html` (enlace "Feedback (N)")
- Create: `app/web/templates/admin/feedback.html`
- Test: `tests/test_web_admin.py`

**Interfaces:**
- Consumes: los métodos de admin del store (Tarea 1) y `csrf_token`/`verify_csrf`.
- Produces:
  - `GET /admin/feedback`;
  - **POST, todos con `csrf` y 303 de vuelta a `/admin/feedback`:**
    - `/admin/feedback/{id}/approve` → `under_review`;
    - `/admin/feedback/{id}/reject` → `rejected`;
    - `/admin/feedback/{id}/status` (campo `status` ∈ estados públicos);
    - `/admin/feedback/{id}/edit` (`title`, `body`, con las mismas reglas de la Tarea 3);
    - `/admin/feedback/{id}/delete`;
    - `/admin/feedback/team` (`title`, `body`, `status` ∈ públicos; `from_team=True`, sin correo, publicada directo);
  - el conteo de pendientes en la navegación, con `count_pending_ideas()`, inyectado al contexto del admin.

- [ ] **Step 1: Pruebas que fallan:**
  - `test_feedback_admin_requires_login`: sin sesión, el GET redirige al login.
  - `test_feedback_admin_actions_require_csrf`: un POST sin `csrf` da 403.
  - `test_feedback_admin_shows_pending_with_email`.
  - `test_approve_reject_status_edit_delete`: cada acción deja el estado esperado en el store y en `/feedback`.
  - `test_invalid_status_or_empty_title_is_400`.
  - `test_team_idea_is_published_with_badge`.
  - `test_admin_escapes_idea_text`: un título con `<img src=x onerror=…>` sale escapado en el admin.
  - `test_nav_shows_pending_count`: aparece "Feedback (2)".

- [ ] **Step 2: Ver que fallan.**

- [ ] **Step 3: Implementar.** Seguir el patrón de `resume_experiment` y `cancel_experiment` con `verify_csrf`.

- [ ] **Step 4: Ver que pasan,** con la suite completa.

- [ ] **Step 5: Commit.** Mensaje: `Tablero: moderación en el admin (aprobar, rechazar, estado, editar, borrar, ideas del equipo)`

### Task 6: Siembra, purga, aviso de privacidad y README

**Files:**
- Create: `scripts/seed_feedback.py`
- Modify: `scripts/purge_waitlist.sh`, `app/web/templates/privacy.html`, `tests/test_web_public.py` (las frases fijadas del aviso), `README.md`
- Test: `tests/test_scripts.py` (siembra y purga) y `tests/test_web_public.py`

**Interfaces:**
- Consumes: `Store.add_idea` e `idea_titles` (Tarea 1).
- Produces: `uv run python -m scripts.seed_feedback --yes [--shipped "Export the report to PDF" ...]`. Sin `--yes` solo imprime lo que haría. Los títulos que se pasan en `--shipped` entran como `shipped`; los demás, con el estado de la tabla.

- [ ] **Step 1: Pruebas que fallan:**
  - **`test_seed_feedback_is_idempotent` (db):** correrla dos veces deja 8 ideas, todas con `from_team`, 0 votos y los títulos y descripciones exactos de la §5.7 de la spec.
    - "Test ChatGPT too" entra como `in_progress`.
    - "Export the report to PDF" y "Measure a competitor's sources" entran como `planned` si no se pasa `--shipped`, y como `shipped` si se pasa.
    - Las demás entran como `under_review`.
  - `test_seed_feedback_has_no_forbidden_words`.
  - `test_purge_script_covers_feedback`: el texto del script contiene `UPDATE feedback_idea SET email = NULL` con `interval '12 months'` y `DELETE FROM feedback_idea WHERE status = 'rejected'` con `interval '30 days'`.
  - `test_privacy_mentions_feedback_board`: `/privacy` contiene los cinco párrafos fijos del Step 3.

- [ ] **Step 2: Ver que fallan.**

- [ ] **Step 3: Implementar.**
  - **Purga:** dos sentencias más en `purge_waitlist.sh`. Cada una escribe su propia línea de log, con el mismo formato y la misma regla de FAILED. Para las rechazadas se cuenta desde `created_at`.
  - **Aviso:** se agrega este texto a `privacy.html`, en la sección de datos que recopilamos:

    > **Feedback board.** When you suggest an idea we keep your email, the idea, the consent text you accepted, and a hashed form of your network address. We use them to review the idea and to contact you about it. Approved ideas are public without your email. We delete the email 12 months after you send the idea, or sooner if you ask; rejected ideas are deleted after 30 days.
    >
    > **Votes.** To count one vote per browser, the page stores a random identifier in your browser's local storage. It is not a cookie, it is not linked to you, we only store a hash of it, and you can clear it from your browser at any time.
    >
    > **Spam check.** Idea submissions use a check that runs on our own server and sets no cookies.
    >
    > **Where your data is stored.** Our server is rented from Hetzner in Helsinki, Finland.
    >
    > **Withdrawing consent.** If you withdraw consent for an idea, we delete your email and keep the idea without it.

  - **README:** describe el tablero, la siembra y la purga, en la sección de rutas públicas y de respaldos.
  - **Fuera de este plan:** el domicilio y el resto del aviso nuevo, en español e inglés, son parte del trabajo de privacidad y los revisa el abogado.

- [ ] **Step 4: Ver que pasan,** con `uv run pytest -q -W error` completo.

- [ ] **Step 5: Commit.** Mensaje: `Tablero: siembra de las 8 ideas del equipo, purga de correos y rechazadas, aviso de privacidad y README`

---

**Despliegue:** fuera del plan. André decide si va a producción antes del 14. Si va, después de desplegar se corre `scripts.seed_feedback --yes --shipped "Export the report to PDF" --shipped "Measure a competitor's sources"`, porque esas dos ya estarían en producción.
