# Tablero de feedback público · diseño

Fecha: 12-dic-2026 · Autor de las decisiones: André · Estado: listo para aprobación (pasó la revisión del builder)

## 1. Intención y porqué

Answershed necesita saber qué quieren sus futuros clientes antes de construir más. André quiere un **tablero de feedback abierto** en el sitio. Ahí cualquier visitante propone ideas, recomendaciones o funciones y vota las de otros. André decide qué construir con esos votos.

El tablero sirve para dos cosas:
1. **Validar demanda.** Los votos sobre las ideas sembradas (ChatGPT, fuentes del competidor, re-test trimestral, más preguntas) son evidencia para la presentación del 16-dic, junto a la de Reddit.
2. **Escuchar a usuarios futuros.** Lo que propongan quienes visiten el sitio.

Fechas: ensayo el lunes 14-dic y entrega el miércoles 16-dic de 2026.

## 2. Metas, no-metas y anti-metas

**Metas**
- Página pública `/feedback` con las ideas aprobadas, ordenables por votos o por fecha y filtrables por estado.
- Cualquiera propone una idea con título, descripción y correo. El correo no se muestra.
- Cualquiera vota sin registrarse: un voto por idea por navegador, y un segundo clic lo quita.
- Ninguna idea nueva se publica hasta que André la apruebe desde el admin.
- Captcha ALTCHA al proponer.
- El sitio arranca con las 8 ideas del equipo, marcadas "From the team".

**No-metas (por ahora)**
- Correos automáticos al autor cuando cambia el estado. La app no envía correos; André avisa a mano usando el correo guardado.
- Comentarios en las ideas, cuentas de usuario y una página por idea.
- El look del rediseño v8. El tablero usa la plantilla base actual y cambia de look cuando se haga el rediseño.

**Anti-metas (sería un fracaso aunque funcione)**
- Votos inflados o ideas inventadas como si fueran de usuarios. Las del equipo siempre llevan su marca y empiezan en 0 votos.
- Romper las promesas del aviso de privacidad: las páginas públicas no ponen cookies ni comparten datos con terceros.
- Un tablero que publique spam o enlaces: el texto se muestra plano y nunca se convierte en enlace.
- Mostrar el correo de quien propone en cualquier página pública.

## 3. Restricciones

- **Stack actual:** FastAPI, Jinja2 (autoescape), HTMX, Postgres 16 y Redis. Sin servicios nuevos ni dependencias de terceros en el navegador.
- **Sin cookies en páginas públicas.** Lo exige `tests/test_web_public.py::test_public_pages_set_no_cookies` y lo promete `privacy.html`. Vale también para `/feedback` y sus POST.
- **Palabras prohibidas** (`tests/conftest.py::FORBIDDEN`): "quitafuentes", "jen"+"ga", "get recommended", "perplexity". No pueden aparecer en las plantillas ni en las ideas sembradas.
- **Reutilizar lo que ya protege la lista de espera** (`app/web/public.py`):
  - `_same_origin` (la cabecera `Origin` y `Sec-Fetch-Site`);
  - `hits_of(request).hit(...)` (el límite en Redis);
  - el campo trampa `leave_blank`;
  - `_has_control_chars`;
  - el hash de red `sha256(secret_key + client_ip)`.
- **Admin:** sesión y CSRF con `require_admin`, `csrf_token` y `verify_csrf` de `app/web/security.py`. Navegación en `admin/_nav.html`.
- **Esquema:** `app/schema.sql` usa `CREATE TABLE IF NOT EXISTS` y no hay migraciones. Las tablas nuevas siguen ese patrón.
- **Commits** con la identidad de git de André, en español y sin coautor. Sin "Perplexity" en nada público.

## 4. Enfoques considerados

| Enfoque | Qué implica | Costo | Decisión |
|---|---|---|---|
| **A. Ya, dentro del sitio actual** | Módulo propio (`app/web/feedback.py`, plantillas `feedback*.html`, tablas nuevas, pantalla de admin) que extiende `base.html` | Unos días con el look viejo, hasta el rediseño | **Elegido por André**: está listo para el ensayo del 14 y no depende del rediseño |
| B. Después del rediseño v8 | Se construye una sola vez con el look nuevo | Depende de que el rediseño esté listo; arriesga el 16 | Descartado |
| C. Herramienta abierta autoalojada (Fider) | Otro contenedor y otra base de datos | Admin separado y más superficie que mantener | Descartado: André eligió FastAPI y Postgres |

Captcha (decidido por André, por recomendación): **ALTCHA autoalojado**. reCAPTCHA pone cookies. hCaptcha y Turnstile mandan datos a terceros. Las tres rompen el aviso de privacidad actual.

## 5. Diseño

### 5.1 Lo que ve el visitante (`GET /feedback`)

```
Help shape Answershed
Tell us what you'd test, or vote on what others asked for.
Votes help us decide what to build next. They aren't promises.
[ Suggest an idea ]

Top · New      All · Under review · Planned · In progress · Shipped

[▲ 12]  Test ChatGPT too                         In progress · From the team
        Run the same experiment on OpenAI's model.
[▲ 3 ✓] Export the report to PDF                 Under review
        ...
```

- Por omisión ordena por **Top** (votos, y la más nueva primero cuando empatan). **New** ordena por fecha de aprobación. Los filtros por estado son parámetros de la URL (`?sort=top&status=planned`), así que funcionan sin JavaScript.
- El botón de voto es un formulario POST. Con HTMX cambia solo el contador; sin JS, el servidor redirige de vuelta con 303.
- El estado "ya votaste" (✓) lo marca el JS de la página después de cargar, con `POST /feedback/my-votes`, que manda el token del navegador y recibe los ids de las ideas votadas. No usa cookies y el token nunca va en la URL.
- Si no hay ideas en el filtro: "Nothing here yet. Be the first to suggest one."
- Enlace "Feedback" en la navegación pública y en el footer.

### 5.2 Proponer una idea (`POST /feedback/ideas`)

Formulario: título (4–90 caracteres), descripción (opcional, hasta 1,000), correo de trabajo (obligatorio, mismas reglas que la lista de espera), casilla de consentimiento con enlace al aviso de privacidad, campo trampa `leave_blank` y widget ALTCHA.

El orden de las validaciones es fijo y copia el de la lista de espera:
1. Mismo origen. Si falla: 403 con la página de error.
2. Límite de **20 ideas por hora por red**, igual que la lista de espera, porque en el salón todos comparten la red. Si se pasa: 429 con `Retry-After`.
3. Campo trampa lleno: responde la página de gracias sin guardar nada.
4. ALTCHA válido y no reutilizado. Si falla: 400 con "Please complete the check and try again".
5. Consentimiento, correo, título y descripción: longitudes y sin caracteres de control.
6. Se guarda con `status = 'pending'` y se responde la página de gracias: "Thanks. We review every idea before it goes live, usually within a few days."

Sin JavaScript, ALTCHA no puede resolverse y el envío se rechaza con un mensaje que pide activar JavaScript. Votar sí funciona sin JS.

### 5.3 Votar (`POST /feedback/ideas/{id}/vote`)

1. Mismo origen. Si falla: 403.
2. Límite de **300 votos por hora por red**.
3. Solo se puede votar una idea pública (estado distinto de `pending` o `rejected`). Si no lo es: 404.
4. Funciona como interruptor: si ya existe el voto `(idea_id, voter_hash)`, se borra; si no, se crea.
   - **Identidad del votante (decidido por André el 12-dic): un voto por navegador.**
     - **De dónde sale el token:** al cargar `/feedback`, `static/feedback.js` crea un token aleatorio con `crypto.randomUUID()` y lo guarda en `localStorage`. Cada formulario de voto lo manda en un campo oculto `voter`.
     - **Cómo se guarda:** el servidor exige que el token tenga formato UUID y guarda `voter_hash = sha256(secret_key + token + ":vote")`. El token en claro nunca se guarda.
     - **Sin JavaScript** no hay token, y el voto usa el hash de la red (`sha256(secret_key + client_ip + ":vote")`), con la limitación de un voto por red.
   - **Límite aceptado:** quien borre el `localStorage` puede volver a votar. El límite por red lo acota, y se acepta a cambio de que en el salón cada persona cuente.
5. Responde el fragmento del botón (HTMX) o redirige con 303.

Todo voto requiere el mismo origen y el límite. No lleva captcha, para que votar sea un clic.

Con el token por navegador, varias personas detrás de la misma red (el salón, una oficina) votan cada una por separado.

### 5.4 ALTCHA

- **Endpoint:** `GET /altcha/challenge` devuelve un reto firmado con HMAC. La llave es una variable nueva `ALTCHA_HMAC_KEY` en el `.env`; si falta, se deriva de `SECRET_KEY`. El reto vence a los **20 minutos** (recomendación de la investigación de seguridad, para que no venza mientras alguien escribe).
- **Verificación en el servidor:** firma, vencimiento y que el reto **no se haya usado antes**. Esto último se guarda en Redis con una llave `altcha:{salt}` que vence cuando vence el reto.
- **Widget:** el JS se guarda en `app/web/static/vendor/`, como `htmx.min.js`, sin CDN.
- **Biblioteca y versión:** las elige el builder según la documentación oficial de ALTCHA. Debe ser el widget web oficial y, si existe y está mantenida, la biblioteca oficial de Python; si no, la verificación HMAC se escribe a mano siguiendo la especificación publicada. Versión fija en `pyproject.toml` y `uv.lock`.
- **CSP:** hoy Caddy solo envía `frame-ancestors 'none'`. Si se endurece la CSP más adelante, hay que permitir los web workers del widget (`worker-src 'self' blob:`).

### 5.5 Moderación (admin)

- **Pantalla:** `GET /admin/feedback`, enlazada desde `admin/_nav.html` con el número de pendientes ("Feedback (3)").
- **Secciones:** primero **Pending**, con correo, título, descripción y fecha. Después **Published**, con su estado y votos. Las rechazadas no se muestran.
- **Acciones:** todas son POST con CSRF.
  - Aprobar: pasa a `under_review` y guarda `approved_at`.
  - Rechazar: pasa a `rejected` y queda oculta.
  - Cambiar estado: `under_review`, `planned`, `in_progress` o `shipped`.
  - Eliminar: borra la idea y sus votos.
- **Desde el admin André puede:**
  - crear una idea del equipo (`from_team = true`), que se publica directo;
  - corregir el título o la descripción de cualquier idea, por ejemplo para quitarle datos personales que alguien escribió.

### 5.6 Datos (`app/schema.sql`)

```sql
CREATE TABLE IF NOT EXISTS feedback_idea (
    id           BIGSERIAL PRIMARY KEY,
    title        TEXT NOT NULL,
    body         TEXT NOT NULL DEFAULT '',
    email        TEXT,                -- NULL en las ideas del equipo
    status       TEXT NOT NULL DEFAULT 'pending'
                 CHECK (status IN ('pending','under_review','planned','in_progress','shipped','rejected')),
    from_team    BOOLEAN NOT NULL DEFAULT false,
    consent_text TEXT,                -- el texto que aceptó, como en la lista de espera
    ip_hash      TEXT,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    approved_at  TIMESTAMPTZ
);
CREATE TABLE IF NOT EXISTS feedback_vote (
    idea_id    BIGINT NOT NULL REFERENCES feedback_idea(id) ON DELETE CASCADE,
    voter_hash TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (idea_id, voter_hash)
);
```

- **Consultas:** los métodos nuevos en `app/store.py` siguen el patrón actual de SQL con parámetros (`%s`). El conteo de votos sale de `COUNT(*)` agrupado; no se guarda un contador aparte.
- **Retención propuesta:** el correo de quien propone se borra 12 meses después de enviar la idea, o antes si lo pide. Se agrega una línea al script de purga existente, junto a la de la lista de espera. *Llamada mía:* el plazo final lo fija la investigación de privacidad (`.superpowers/brainstorm/privacidad-investigacion.md`).

### 5.7 Ideas sembradas

Se cargan con un script idempotente, `scripts/seed_feedback.py --yes`, que no duplica si ya existen (busca por título). Todas llevan `from_team = true` y 0 votos.

| Título | Descripción | Estado |
|---|---|---|
| Test ChatGPT too | Run the same experiment on OpenAI's model. | in_progress |
| Test Gemini and Google AI Mode | See which sources move Google's AI answers. | under_review |
| Compare engines side by side | The same sources, tested on two AIs in one report. | under_review |
| Measure a competitor's sources | See which sites carry a rival's recommendation. | shipped si ya está en producción al sembrar; si no, planned |
| Automatic re-test every quarter | Get alerted if a source stops mattering. | under_review |
| Test more questions at once | Run several buying questions in one experiment. | under_review |
| Test pages, not just domains | Block one G2 page or one article instead of the whole site. | under_review |
| Export the report to PDF | A version you can send to your boss. | shipped si ya está en producción al sembrar; si no, planned |

### 5.8 Aviso de privacidad

`privacy.html` suma un párrafo sobre el tablero. Dice:
- qué se guarda: correo, idea, consentimiento y la red con hash;
- para qué: moderar y contactar sobre la idea;
- cuánto tiempo se guarda;
- que la idea aprobada es pública sin el correo;
- que el captcha corre en nuestro servidor y no pone cookies;
- que, para contar un voto por navegador, se guarda un identificador aleatorio en el almacenamiento local del navegador. No es una cookie, no se liga a la persona, solo se guarda en el servidor como hash y se puede borrar desde el navegador. Es necesario para la función que la persona pide (votar);
- que el servidor está en **Helsinki, Finlandia** (Hetzner), dato confirmado por André el 12-dic.

El texto parte del borrador de `.superpowers/brainstorm/privacidad-investigacion.md`, que ya existe. El domicilio queda como [PLACEHOLDER] hasta que el abogado diga si sirve una oficina virtual: nunca se publica la dirección personal de André.

La prueba que fija el texto del aviso (`test_web_public.py` ~l.282 y ~l.297) se actualiza con el párrafo nuevo. El texto final sale de la investigación de privacidad y lo revisa un abogado antes del lanzamiento.

## 6. Pruebas que deben existir

- `/feedback` y todos sus POST no ponen cookies. Las palabras de `FORBIDDEN` no aparecen en `/feedback`.
- Una idea pendiente no aparece en `/feedback`. Al aprobarla, sí aparece. Una rechazada desaparece.
- Proponer:
  - origen ajeno → 403;
  - sin ALTCHA, o con un ALTCHA vencido o reutilizado → 400;
  - campo trampa lleno → página de gracias y nada guardado;
  - sexto envío en una hora → 429;
  - título de 3 o de 91 caracteres → 400.
- El correo nunca aparece en el HTML de `/feedback`. Un título con `<script>` sale escapado y una URL en la descripción no se convierte en enlace.
- Votar: dos votos seguidos con el mismo token dejan 0 (interruptor); tokens distintos desde la misma red suman; un token con formato inválido se rechaza con 400; sin token cuenta por red; votar una idea pendiente da 404; origen ajeno da 403.
- Admin: sin sesión redirige al login; sin CSRF da 403; cada acción cambia el estado que debe.
- El script de siembra corrido dos veces deja 8 ideas.

## 7. Lo que queda al builder

- El nombre exacto de las funciones de `store.py` y de los fragmentos HTMX.
- La biblioteca de ALTCHA y su versión, según la §5.4.
- El estilo visual, que sigue `style.css` actual y es mínimo, porque el rediseño lo reemplaza.
- Si conviene sacar `_same_origin` y el hash de red de `public.py` a `common.py` para compartirlos.
- Cómo se despliega en el VPS: el mismo flujo de siempre (`git pull` y reconstruir los contenedores). El `CREATE TABLE IF NOT EXISTS` crea las tablas solo.

## 8. Respuestas a la revisión del builder (12-dic)

**Llamadas mías** (André puede corregirlas):
- **Rama:** `funciones-dic-12`, creada desde `construccion`. Ya trae el botón de PDF y la sección de competidores del reporte (commit bb414f7), así que esas dos ideas se siembran como `shipped` o `planned` (ver §5.7).
- **Retiro del consentimiento:** se borra el correo y la idea publicada se queda sin autor. Si la idea trae datos personales en el texto, André la edita o la borra.
- **Ideas rechazadas:** se borran completas a los 30 días. La línea de purga hace DELETE para las rechazadas y UPDATE (correo en NULL) para las publicadas de más de 12 meses.
- **El aviso menciona el hash de voto** como un uso más de la red con hash: limitar votos repetidos. El párrafo final sale de la investigación de privacidad (`privacidad-investigacion.md`, en curso). Lo revisa un abogado antes del lanzamiento.
- **IPv6:** el hash de red (límites y voto sin JS) usa la dirección completa, como la lista de espera.
- **Pruebas en producción:** nunca se vota ni se proponen ideas de prueba en producción. Las pruebas son locales. Si hiciera falta probar en vivo, se borran esas filas antes de contar votos.

## 9. Decisiones de André tras la revisión

1. **Votos:** un voto por navegador (opción A, 12-dic). Ya está en §5.3.
2. **Servidor:** Hetzner Helsinki, Finlandia. Va en el aviso (§5.8).
3. **Despliegue a producción antes del ensayo del 14:** se decide al terminar la construcción. No cambia el diseño.
