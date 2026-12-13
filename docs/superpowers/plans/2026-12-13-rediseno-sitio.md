# Rediseño del sitio público · plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** El sitio público de Answershed toma el diseño de las maquetas (portada v8, `/compare` y `/why-answershed`), con fuentes guardadas en el propio sitio y sin ningún recurso de terceros.

**Architecture:** Hoja de estilos nueva y plantillas públicas sobre la app FastAPI y Jinja2 de siempre. La portada lleva su propio JS estático (`landing.js`). Se agregan dos rutas nuevas en `app/web/public.py`. El reporte y el admin heredan los tokens y conservan su acomodo y sus clases.

**Tech Stack:** FastAPI, Jinja2 (autoescape), CSS propio, canvas 2D en JS vanilla, fuentes woff2 con licencia OFL.

**Spec:** `docs/superpowers/specs/2026-12-12-rediseno-sitio-design.md`. El copy y las maquetas están en `docs/superpowers/specs/2026-12-12-rediseno/`.

## Global Constraints

- **Rama `funciones-dic-12`.** Ya trae el logo (`app/web/static/brand/`) y el tablero de feedback.
- **Commits:** con la identidad de git existente, en español y sin trailers. No se hace push.
- **Ninguna página pública referencia otro dominio** en `<link>`, `<script>`, `<img>`, `<iframe>` ni en `url()` o `@import` del CSS. Solo cuentan como excepciones las URIs `data:` y los valores `xmlns`.
- **Cero `set-cookie`** en páginas públicas, incluidas `/compare` y `/why-answershed`.
- **Copy prohibido:**
  - ninguna palabra de `tests/conftest.py::FORBIDDEN` en plantillas, JS o CSS públicos;
  - nada que coincida con `re.compile(r"make (the )?ai recommend", re.I)` en el HTML público.
- **Textos exactos de la portada:**
  - titular H1: `See which sources move AI recommendations about your brand.`;
  - subtítulo: `Put your budget where the answer comes from.`;
  - precios: `$190`, `$490`, `$790`, con los nombres `Pilot`, `Experiment` y `Experiment + Re-test`;
  - `<title>`: `{{ product_name }} · See which sources move AI recommendations about your brand`.
- **Navegación pública:**
  - en este orden: `How it works` → `/#how`, `Compare` → `/compare`, `Why Answershed` → `/why-answershed`, `CRM study` → `/study`, `Methodology` → `/methodology`, `Feedback` → `/feedback`;
  - más un botón `Reserve an experiment` → `/#waitlist`;
  - pie: `Privacy`, `Terms`, `Feedback` y la línea `Not affiliated with or endorsed by Anthropic.`.
- **Fuentes, desde `app/web/static/fonts/` con `OFL.txt`:**
  - SUSE 600 y 700 (títulos), Funnel Sans 400, 500 y 600 (texto), Geist Mono 400 y 500 (cifras);
  - se bajan una vez desde Google Fonts o desde los paquetes `@fontsource` de npm (los dos son OFL), solo woff2 latin;
  - nada de Fontshare, Switzer, Funnel Display ni OffBit.
- **Logo (corrección de André):** solo el logo nuevo de `app/web/static/brand/` (la casita con dos barras azules). La maqueta v8 todavía trae el logo viejo de cuadritos en tres lugares, y los tres se reemplazan:
  - el encabezado (`.logo svg` con `rect`) usa `answershed-symbol.svg`, como ya hace `base.html`;
  - el favicon en `data:` de la maqueta no se copia: se queda `answershed-favicon.svg`;
  - la pantalla de carga (`.lmark`, los cuadritos que convergen) se rehace con el símbolo nuevo. Por ejemplo, la casita se dibuja y luego suben las dos barras azules. Ningún cuadrito del logo viejo queda en la pantalla de carga.
- **Tokens:** `--ink:#111318`, `--blue:#2f54eb`, `--blue-deep:#1d38a8`, `--muted:#5b6070`, `--line:#e3e7f0`, `--red:#e5484d`. Texto normal con contraste ≥ 4.5:1.
- **Animación:**
  - toda animación tiene alternativa con `prefers-reduced-motion: reduce`;
  - el texto está visible en el HTML sin JS, y el JS solo lo oculta justo antes de animarlo;
  - los canvas llevan `aria-hidden="true"`.
- **Formulario de la lista de espera sin cambios funcionales:** los mismos campos (`email`, `company`, `consent`, `leave_blank`), el mismo `POST /waitlist`, el mismo texto de consentimiento y el mismo aviso simplificado. La sección conserva `id="waitlist"`.
- **El reporte, el admin y la hoja de impresión del reporte siguen funcionando,** y sus pruebas pasan sin tocarlas.
- **Calidad:** `uv run pytest -q -W error` en verde al cerrar cada tarea.
- **Revisión visual de cada página tocada** a 1280 px y 390 px de ancho, y con movimiento reducido. Se levanta una vista previa propia en un puerto libre con la base `app_test_preview` y se apaga al terminar.

## Review Focus

1. **Móvil de 390 px:** ni el titular largo ni las tablas de `/compare` desbordan la pantalla. Las tablas se desplazan dentro de su contenedor. Lo prueba la Tarea 3 (revisión visual y la clase `table-scroll` fijada en prueba).
2. **Sin JavaScript o con un error a medias:** los títulos y todo el texto de la portada se ven y el formulario funciona. Lo prueba la Tarea 2 (el H1 completo está en el HTML servido y ningún título lleva `opacity:0` ni la clase de oculto en el HTML).
3. **Visita con caché:** no aparece la pantalla de carga. Sin JS no existe. Lo prueba la Tarea 2 (el HTML servido no contiene el elemento de la pantalla de carga; lo crea `landing.js`, y el JS contiene el umbral de 200 ms y el tope de 2300 ms).
4. **Error en la lista de espera** (correo inválido o límite): la portada nueva vuelve a mostrar el formulario con su error en `#waitlist`. Lo prueban las pruebas existentes de la lista de espera, que deben seguir pasando; la Tarea 2 solo ajusta las que fijaban marcas viejas.
5. **El reporte con los estilos nuevos** se sigue viendo e imprimiendo. Lo prueba la Tarea 1 (las pruebas de `test_web_report.py` sin cambios, más la revisión visual de un reporte de ejemplo).

---

### Task 1: Sistema visual, fuentes locales y plantilla pública

**Files:**
- Create: `app/web/static/fonts/*.woff2`, `app/web/static/fonts/OFL.txt`
- Modify: `app/web/static/style.css` (tokens, `@font-face`, encabezado, navegación, pie, componentes base), `app/web/templates/public.html` (navegación y pie de las Global Constraints), `app/web/templates/base.html` (bloque `header_cta` para el botón; el logo y el favicon ya están)
- Test: `tests/test_web_public.py`

**Interfaces:**
- Produces:
  - `PUBLIC_NAV = [("How it works","/#how"),("Compare","/compare"),("Why Answershed","/why-answershed"),("CRM study","/study"),("Methodology","/methodology"),("Feedback","/feedback")]` como constante en `tests/test_web_public.py`;
  - las clases CSS `.btn` y `.btn-primary` (botones), `.table-scroll` (contenedor de tablas anchas) y `.section`, más los tokens de las Global Constraints. Las clases actuales (`.card`, `.alert`, `.table-wrap`, `.hint`, `.muted`, `.field`, `.check`, `.hp`) se conservan.

- [ ] **Step 1: Pruebas que fallan:**
  - `test_public_nav_and_cta_on_every_public_page`: cada página de `PAGES` más `/study` y `/feedback` contiene los seis enlaces en orden y `href="/#waitlist"` con el texto `Reserve an experiment`.
  - `test_public_pages_reference_no_other_origin`: con un `HTMLParser`, junta `href`/`src` de `link`, `script`, `img` e `iframe`. Ninguno empieza con `http:`, `https:` ni `//`. Además, el CSS servido (`/static/style.css`) no contiene `url(http`, `url(//` ni `@import`.
  - `test_fonts_are_served_locally`: `/static/fonts/OFL.txt` responde 200, el CSS declara `@font-face` para `SUSE`, `Funnel Sans` y `Geist Mono` con `url(/static/fonts/…woff2)`, y cada woff2 referenciado responde 200 con `font/woff2`.
  - `test_footer_keeps_the_affiliation_line`.
- [ ] **Step 2: Ver que fallan.** `uv run pytest -q tests/test_web_public.py -k "nav or origin or fonts or affiliation"`.
- [ ] **Step 3: Implementar.**
  - Si `/static/fonts/*.woff2` no se sirve como `font/woff2`, se registra el tipo con `mimetypes.add_type("font/woff2", ".woff2")` en `app/web/main.py`.
  - El estilo de los componentes se toma de `maquetas/portada-v8.html`.
- [ ] **Step 4: Ver que pasan,** con la suite completa. Revisión visual de `/methodology`, `/privacy` y un reporte de ejemplo (`/r/<token>` creado con el helper `_done` de `tests/test_web_report.py` en la base de la vista previa, o el que haya en ella) a 1280 y 390 px.
- [ ] **Step 5: Commit.** Mensaje: `Rediseño: sistema visual, fuentes locales (OFL) y encabezado con la navegación nueva`

### Task 2: Portada nueva con sus animaciones

**Files:**
- Modify: `app/web/templates/landing.html` (reescrita), `app/web/static/style.css` (o un `landing.css` que solo cargue la portada)
- Create: `app/web/static/landing.js`
- Test: `tests/test_web_public.py` (`LANDING_TEXTS` y las pruebas que fijaban marcas viejas)

**Interfaces:**
- Consumes: las clases y la navegación de la Tarea 1.
- Produces: `landing.js`, que solo carga en `/`, y las anclas `#how` y `#waitlist`.

- [ ] **Step 1: Pruebas que fallan.**
  - **`LANDING_TEXTS` se reemplaza** por los textos nuevos: H1, subtítulo, kicker `Source testing for AI recommendations`, `Sound familiar?`, `A number you can defend.`, `Pay per decision.`, `We measure. We never promise that an AI will recommend you.`, `We aren't taking payments yet. Join the waitlist and we'll contact you.`, `Know what moves AI answers before you spend.`, `No payment now. We'll email you when we open.` y `CONSENT`.
  - **`test_landing_has_the_three_plans`:** aparecen `Pilot`, `$190`, `Experiment`, `$490`, `Experiment + Re-test` y `$790`, y no aparecen `$499`, `$990` ni `$1,490`.
  - **`test_landing_text_is_visible_without_js`:**
    - el H1 completo está en el HTML servido;
    - ningún `<h1>`/`<h2>` del HTML lleva `style=` con `opacity`;
    - el HTML no contiene el contenedor de la pantalla de carga (`id="loader"`);
    - los `<canvas` llevan `aria-hidden="true"`.
  - **`test_no_old_logo_anywhere`:** ni el HTML de las páginas públicas ni `landing.js` contienen `lmark` ni el SVG de cuadritos de la maqueta (`<rect class="k"`). La pantalla de carga que crea `landing.js` referencia `/static/brand/answershed-symbol.svg` o los mismos trazos del símbolo.
  - **`test_landing_js_only_on_home`:** `/` incluye `<script src="/static/landing.js" defer>` y `/methodology` no.
  - **`test_landing_js_guards`:** el JS servido contiene `prefers-reduced-motion`, `200` y `2300` (umbral y tope de la pantalla de carga), `aria-pressed` y `Illustrative example`; no contiene `localStorage`, `sessionStorage` ni `document.cookie`.
  - **`test_waitlist_section_keeps_its_form`:** la sección con `id="waitlist"` contiene `name="email"`, `name="company"`, `name="consent"`, `name="leave_blank"` y `action="/waitlist#waitlist"`. Esta prueba reemplaza la aserción de `<section class="card" id="waitlist">`, que se actualiza.
  - **Botones:** la línea 477 (`"Join the waitlist" in r.text`) pasa a `"Reserve an experiment" in r.text`.
- [ ] **Step 2: Ver que fallan.**
- [ ] **Step 3: Implementar.**
  - **Secciones y copy:** en el orden y con el copy de `copy-portada.md`, con el aspecto de `portada-v8.html`.
  - **Diferencias que pide la spec respecto de la maqueta:**
    - el segundo botón del hero dice `Read the methodology` y lleva a `/methodology`;
    - los precios y planes son los de §3;
    - sin selector de fuentes ni botón "Ver loader".
  - **Hero:** el flujo interactivo de 8 fuentes se queda (botones con `aria-pressed` y teclado; la tarjeta con `aria-live="polite"` y la etiqueta visible `Illustrative example`), y el terreno `#ridge` va detrás. El JS de la maqueta pasa a `landing.js`.
  - **Pantalla de carga:** la crea `landing.js` solo si `load` no ocurrió en 200 ms. Se quita al cargar, después de al menos ~800 ms de animación, y como máximo a los 2300 ms. Con movimiento reducido no se muestra. No guarda nada.
  - **Títulos letra por letra:** el JS oculta cada título justo antes de animarlo. Con movimiento reducido, o si `IntersectionObserver` no existe, no hace nada.
  - **Rendimiento:** las animaciones se pausan fuera de pantalla y usan como máximo `devicePixelRatio` 2.
- [ ] **Step 4: Ver que pasan,** con la suite completa. Revisión visual a 1280 y 390 px, con movimiento reducido y con JS desactivado. También se envía el formulario con un correo inválido y se confirma que el error sale en `#waitlist`.
- [ ] **Step 5: Commit.** Mensaje: `Rediseño: portada nueva (titular, precios, flujo interactivo, pantalla de carga solo mientras carga)`

### Task 3: Página `/compare`

**Files:**
- Modify: `app/web/public.py` (ruta `GET /compare`)
- Create: `app/web/templates/compare.html`
- Test: `tests/test_web_public.py`

**Interfaces:**
- Consumes: la Tarea 1.
- Produces: la ruta `GET /compare`, que renderiza `compare.html` y extiende `public.html`.

- [ ] **Step 1: Pruebas que fallan:**
  - `test_compare_page`:
    - responde 200 y su `<title>` contiene `{product_name}` y `Compare`;
    - contiene `What each tool does, feature by feature`, la leyenda con `✓`, `◐`, `✕` y `–`, y `Competitor details from their public pages, December 2026.`;
    - la fila de capacidad dice `Daily tracking` y no `Continuous daily monitoring`;
    - nuestra fila lleva `$190` y `$490`;
    - hay un enlace a `/why-answershed`.
  - `test_compare_tables_scroll_on_mobile`: cada `<table` está dentro de un contenedor con la clase `table-scroll`.
  - Se agregan `/compare` a `PAGES`. Así entra en las pruebas de cookies, palabras prohibidas, título y navegación.
- [ ] **Step 2: Ver que fallan.**
- [ ] **Step 3: Implementar.** El contenido sale de `maquetas/compare-v3.html` y se dibuja en el servidor, sin JS: matriz, costos anuales, comparación lado a lado y "cuándo usar cada uno". La gráfica de costos se hace con HTML y CSS.
- [ ] **Step 4: Ver que pasan,** con la suite completa. Revisión visual a 1280 y 390 px.
- [ ] **Step 5: Commit.** Mensaje: `Rediseño: página /compare con la matriz de 11 herramientas, fechada y con nuestros precios`

### Task 4: Página `/why-answershed`

**Files:**
- Modify: `app/web/public.py` (ruta `GET /why-answershed`)
- Create: `app/web/templates/why.html`
- Test: `tests/test_web_public.py`

**Interfaces:**
- Consumes: la Tarea 1.
- Produces: la ruta `GET /why-answershed`.

- [ ] **Step 1: Pruebas que fallan:**
  - `test_why_page`:
    - responde 200 con el `<title>` del copy, `Answershed vs Profound, Peec AI, Otterly and Semrush · When to use each`, donde "Answershed" sale de `product_name`;
    - lleva el H1 `Pick the tool that answers your question.`, la etiqueta `Illustrative` junto a la gráfica y un enlace `Find your question` a la tabla;
    - el texto `Being cited and changing the answer can differ` está presente;
    - el texto `Does G2, or that press placement, actually change the AI's answer?` está presente.
  - `test_why_page_has_one_h3_per_competitor`: hay un `<h3>` por competidor de la sección "Answershed vs each alternative" del copy.
  - Se agrega `/why-answershed` a `PAGES`.
- [ ] **Step 2: Ver que fallan.**
- [ ] **Step 3: Implementar.**
  - **Contenido:** el copy de `copy-why.md` sección por sección, con el aspecto de `maquetas/why-v1.html`, con las dos correcciones de la spec §5.5. El `<meta name="description">` es la del copy.
  - **Enlaces:** el segundo enlace del hero lleva a `/methodology`.
- [ ] **Step 4: Ver que pasan,** con la suite completa. Revisión visual a 1280 y 390 px.
- [ ] **Step 5: Commit.** Mensaje: `Rediseño: página /why-answershed (cuándo usarnos y cuándo no), con el copy corregido`

### Task 5: Pulido de las demás páginas públicas y README

**Files:**
- Modify: `app/web/static/style.css` (ajustes para metodología, estudio, privacidad, términos, feedback y páginas de "gracias"), `README.md` (las rutas `/compare` y `/why-answershed`, y las fuentes locales con su licencia)
- Test: `tests/test_web_public.py`

- [ ] **Step 1: Prueba que falla:**
  - `test_no_banned_framing_on_any_public_page`: recorre `PAGES`, `/study` y `/feedback` y comprueba que ninguna coincide con `make (the )?ai recommend` (sin distinguir mayúsculas) ni contiene una palabra de `FORBIDDEN`.
  - `test_readme_lists_new_pages`: el README menciona `/compare` y `/why-answershed`.
- [ ] **Step 2: Ver que falla.**
- [ ] **Step 3: Implementar.** Los textos de estas páginas no cambian (spec §5.6); solo se ajusta el CSS que haga falta para que se vean bien con el sistema nuevo. Después se agrega lo del README.
- [ ] **Step 4: Ver que pasan,** con `uv run pytest -q -W error` completo. Revisión visual de todas las páginas públicas, `/feedback` incluida, y de `/admin/login`, a 1280 y 390 px.
- [ ] **Step 5: Commit.** Mensaje: `Rediseño: pulido de las páginas públicas restantes y README`

---

**Despliegue:** fuera de este plan; lo decide André (spec §9.1). Si dice que sí, se agrega una tarea con el despliegue y con el paso para regresar a la versión anterior.
