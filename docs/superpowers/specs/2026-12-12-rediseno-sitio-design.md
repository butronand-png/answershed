# Rediseño del sitio público de Answershed · diseño

Estado: pasó la revisión del builder; faltan dos respuestas de André (§9) (12-dic-2026).
Rama: se construye sobre `logo-answershed`, que ya trae el logo. **El trabajo empieza cuando el tablero de feedback termine sus 6 tareas en `funciones-dic-12`.** El tablero ya está en marcha y no está bloqueado. Ahí se juntan las dos ramas y se corre la suite completa; entonces `/feedback` ya existe para la prueba de la navegación.

## 1. Intención

Hoy las maquetas del rediseño viven solo en el navegador de brainstorming, y el sitio real conserva el aspecto viejo. André quiere que el sitio de verdad, el mismo que corre el motor de experimentos, tenga el diseño nuevo **antes del ensayo del lunes 14 de diciembre**. Lo necesita para dos cosas:

- presentar el proyecto el 14 y entregarlo el 16;
- que la gente que llegue desde Reddit y los foros encuentre una página que explica el producto, lo compara con la competencia y deja reservar un experimento.

El motor, el reporte y el admin no cambian de comportamiento. Lo que cambia es lo que ve un visitante.

## 2. Metas, no-metas y anti-metas

**Metas**
- Una sola hoja de estilos nueva con los colores, las fuentes y el logo de Answershed, que todas las páginas heredan.
- Portada nueva (`/`) con el copy de `2026-12-12-rediseno/copy-portada.md`, con la estructura y la animación de la maqueta `maquetas/portada-v8.html`.
- Página nueva **`/compare`**, con el contenido de `maquetas/compare-v3.html`.
- Página nueva **`/why-answershed`**, con el copy de `copy-why.md` y la maqueta `maquetas/why-v1.html`.
- Las demás páginas públicas (metodología, estudio, privacidad, términos, feedback) toman el estilo nuevo sin cambiar su texto.

**No-metas**
- Rediseñar el acomodo del reporte o del admin. Solo heredan colores y fuentes.
- robots.txt, sitemap.xml, llms.txt e imágenes para compartir en redes. Es otro diseño, ya anotado como pendiente.
- Cobrar en línea. "Reserve an experiment" sigue llevando a la lista de espera.
- Agregar campos nuevos a la lista de espera. El copy proponía un "Which would you buy first?" opcional; queda fuera porque recogería un dato nuevo y habría que tocar el aviso de privacidad.
- Testimonios o casos. No existen todavía y no se inventan.

**Anti-metas** (fallas aunque todo "funcione")
- Que cualquier página pública le pida algo a un servidor de terceros (fuentes, scripts, imágenes). El aviso de privacidad dice que no hay terceros ni rastreo.
- Que aparezca una cookie en una página pública.
- Que el texto prometa que la IA va a recomendar al cliente, o diga "make AI recommend you" o algo equivalente. El encuadre aprobado es "where to invest your PR and legitimate reviews".
- Que aparezca alguna palabra de `tests/conftest.py::FORBIDDEN`, en particular el nombre del motor que usamos internamente además de Claude.
- Que el reporte o el motor se rompan. Son lo que se evalúa en el curso.
- Que la animación de la portada esconda el texto, si falla o si el visitante pidió reducir el movimiento.

## 3. Decisiones de André (12-dic-2026)

- **Enfoque A:** pasar el diseño al sitio actual (§4).
- **Alcance:** las tres páginas (portada, `/compare`, `/why-answershed`) antes del 14.
- **Titular de la portada:** "See which sources move AI recommendations about your brand."
- **Subtítulo de la portada:** "Put your budget where the answer comes from."
- **Precios:**
  - Pilot $190: una pregunta y hasta 3 fuentes. Se abona completo si mejora de plan en 30 días.
  - Experiment $490: el recomendado.
  - Experiment + Re-test $790.
  - Las ofertas gratis o con descuento se hacen en mensajes uno a uno, no en la página.
- **Logo:** los cuatro SVG de Claude Design, ya integrados en `app/web/static/brand/` (commit 261d9ee).
- **Fuentes:** SUSE para títulos, Funnel Sans para texto y Geist Mono para cifras. Azul #2f54eb y tinta #111318.

## 4. Enfoques considerados

- **A. Pasar el diseño al sitio actual (elegido).** Hoja de estilos nueva, portada rehecha, dos páginas nuevas y el resto de las públicas restilizadas; reporte y admin solo heredan colores y fuentes. Queda un solo sitio y un solo diseño, y la lista de espera y el motor siguen intactos. Su costo es actualizar las pruebas que fijan textos de la portada.
- **B. Páginas de venta como HTML suelto y la app intacta.** Es lo más rápido, pero deja dos diseños: el cliente pasaría de una portada nueva a un reporte viejo, y la lista de espera habría que conectarla aparte. Se descartó.
- **C. Rediseñar todo, reporte y admin incluidos.** Es el doble de trabajo sobre lo que más pruebas tiene, y no cabe con seguridad antes del 14. Se descartó.

## 5. Diseño

### 5.1 Sistema visual

- **Tokens** en `:root` de `app/web/static/style.css`: tinta #111318, azul #2f54eb, azul oscuro #1d38a8 (el del logo), gris de texto #5b6070, línea #e3e7f0 y rojo #e5484d. Los valores salen de la maqueta v8.
- **Las fuentes se sirven desde el propio sitio,** en `app/web/static/fonts/`, como woff2 con `@font-face` y `font-display: swap`. SUSE, Funnel Sans y Geist Mono están en Google Fonts con licencia libre (SIL Open Font License), que permite guardar los archivos. El builder confirma la licencia de cada una al descargarlas y guarda el archivo `OFL.txt` junto a ellas.
  - Se usan solo los pesos que se usan en las maquetas: SUSE 600 y 700, Funnel Sans 400, 500 y 600, Geist Mono 400 y 500.
  - La maqueta también carga Switzer desde Fontshare y Funnel Display. **No se usan**: Fontshare queda fuera porque sus archivos no se pueden subir al repo, y Funnel Display no se eligió.
- **Contraste:** el texto normal debe tener al menos 4.5:1 contra su fondo.
- **Movimiento:** toda animación tiene alternativa con `prefers-reduced-motion: reduce`.

### 5.2 Plantillas compartidas

- `base.html` se queda con el favicon y el logo actuales.
- El **encabezado** usa el símbolo junto al nombre, con esta navegación: How it works (`/#how`), Compare (`/compare`), Why Answershed (`/why-answershed`), CRM study (`/study`), Methodology (`/methodology`), Feedback (`/feedback`).
- A la derecha del encabezado va un botón **"Reserve an experiment"** que lleva a `/#waitlist`. En móvil, la navegación se acomoda en varias líneas sin menú desplegable, como hoy.
- El **pie de página** lleva Privacy, Terms, Feedback y la línea "Not affiliated with or endorsed by Anthropic.", que hoy aparece en todas las páginas y se conserva.
- El reporte y el admin siguen usando `base.html`. Sus clases actuales (`.card`, tablas y alertas) se conservan con los colores y las fuentes nuevas.

### 5.3 Portada (`/`)

Las secciones van en el orden de `copy-portada.md`, con el aspecto de `portada-v8.html`:

1. **Hero:**
   - kicker "Source testing for AI recommendations";
   - H1: el titular elegido;
   - subtítulo: el elegido;
   - texto bajo el subtítulo: el que dice el copy;
   - botón primario "Reserve an experiment" (va a `#waitlist`);
   - enlace secundario "Read the methodology" (`/methodology`). El copy decía "See a sample report", pero todavía no hay un reporte público de muestra.
   - Debajo va el **flujo interactivo de la maqueta v8**, que se queda tal cual. Son 8 botones de fuente que se bloquean al pasar el cursor, al enfocarlos o al hacer clic, una tarjeta con el efecto y la demostración que cambia sola. Los botones son accesibles: `aria-pressed`, foco con teclado y el texto de la tarjeta en una región `aria-live="polite"`.
   - La tarjeta muestra números de ejemplo, así que lleva la etiqueta visible **"Illustrative example"**, igual que la gráfica de `/why-answershed`.
   - El terreno de fondo (`#ridge`) va detrás, como decoración, con `aria-hidden="true"`.
2. **Sound familiar?:** los cuatro dolores del copy.
3. **How it works** (`id="how"`): los tres pasos, con la animación de flujo de la maqueta.
4. **Report:** "A number you can defend."
5. **Compare (resumen):**
   - la tabla corta de la maqueta y un enlace "Full comparison →" a `/compare`;
   - la palabra "Monitoring" se usa como en la maqueta; donde aparezca como fila de capacidad, dice "Daily tracking" (ver §8).
6. **Pricing:** los tres planes con los precios de §3. Lleva también la garantía del método, la línea "We measure. We never promise that an AI will recommend you.", la letra chica con el modelo probado y la línea que ya existe: "We aren't taking payments yet. Join the waitlist and we'll contact you."
7. **FAQ:** las cinco preguntas del copy.
8. **Cierre y lista de espera** (`id="waitlist"`): titular "Know what moves AI answers before you spend." con el formulario actual sin cambios: los mismos campos, el campo trampa, el texto de consentimiento, el aviso simplificado con el responsable, la misma ruta `POST /waitlist` y el mismo manejo de errores. El botón dice "Reserve an experiment" y la microcopia "No payment now. We'll email you when we open."

**Meta de la portada:**
- title: "Answershed · See which sources move AI recommendations about your brand";
- description: la del copy.

**Animaciones:** el JavaScript de las maquetas se pasa a archivos estáticos (`app/web/static/landing.js`), no en línea.
- Las animaciones son decoración: sin JavaScript, o con movimiento reducido, todo el texto se ve igual y la página funciona.
- El canvas lleva `aria-hidden="true"`.
- La animación no debe trabar el desplazamiento en un teléfono de gama media: se pausa cuando no está en pantalla y usa como máximo `devicePixelRatio` 2, como en la maqueta.

### 5.4 `/compare`

- **Contenido:** el de `compare-v3.html`:
  - la matriz "What each tool does, feature by feature" de 11 herramientas, con su leyenda (✓ lo ofrece, ◐ parcial, ✕ no aparece en sus páginas públicas, – no lo muestran públicamente);
  - "What a year costs", "Side by side" y "When to use them, when to use us".
- **Fecha de los datos:** cada dato de un competidor sale de su página pública y la sección lo dice: "Competitor details from their public pages, December 2026."
- **Nuestra fila** usa los precios de §3 en lugar de los de la maqueta.
- **Las tablas anchas** van dentro de un contenedor con desplazamiento horizontal en móvil. La primera columna queda fija si es sencillo; si no, basta el desplazamiento.
- **Meta:** title "Answershed vs AI visibility tools · Compare", con una descripción de una frase.

### 5.5 `/why-answershed`

- **Contenido:** el copy completo de `copy-why.md`, con el aspecto de `why-v1.html`, sección por sección.
- **Dos líneas del copy se corrigen antes de publicar** por las reglas de honestidad y de encuadre:
  - la FAQ sobre G2 dice "Being cited and changing the answer can differ", en lugar de afirmar que a algunas marcas G2 no les cambia nada. Esa afirmación venía de una prueba de 2 preguntas y el estudio de CRMs no ha corrido;
  - la fila de la tabla "Does G2, or that press placement, actually make the AI recommend us?" pasa a "Does G2, or that press placement, actually change the AI's answer?".
- **Primer botón del hero:** "Find your question ↓" baja a la tabla.
- **Segundo enlace:** lleva a `/methodology`, por la misma razón que en la portada.
- **Gráfica ilustrativa:** la de la sección "Why it pays…" conserva su etiqueta "Illustrative" en la página. No es un dato medido.
- **Meta:** title y description del copy.
- **Enlace de entrada:** desde la tabla de `/compare` con "Not sure which tool you need?" y desde la navegación.

**Pantalla de carga (decisión de André): solo mientras la página de verdad está cargando,** como en una primera visita sin caché. Nunca se muestra como adorno en visitas que cargan rápido. Funciona así:
- El script la muestra solo si la página no terminó de cargar (evento `load`) en ~200 ms. Una visita con caché carga antes y no la ve.
- Si se muestra, se quita en cuanto termina la carga, después de completar la animación del logo (unos 0.8 s como mínimo, para que no parpadee). Pasados 2.3 s se quita aunque la carga no haya terminado.
- No guarda nada en el navegador: ni cookies ni localStorage. Así no hace falta tocar el aviso de privacidad.
- La agrega el JavaScript, no el HTML: sin JavaScript no existe. Con movimiento reducido no se muestra.

**Títulos que aparecen letra por letra ("dither"): se quedan (decisión de André).** Los títulos se ven desde el principio en el HTML. El script solo los oculta justo antes de animarlos, para que nunca queden ocultos si el script falla. Además, con movimiento reducido no hay animación.

### 5.6 Las demás páginas públicas

Metodología, estudio, privacidad, términos y feedback cambian solo de estilo. Sus textos no cambian, porque varias pruebas los fijan y el aviso de privacidad tiene valor legal.

### 5.7 Pruebas

- **Se actualizan** las pruebas que fijan textos de la portada vieja: el titular, la sección "What one experiment is", los precios viejos ($499 y $1,490) y el texto del botón. Cada una se reemplaza por una que fije el texto nuevo equivalente.
- **El formulario de la lista de espera** conserva todas sus pruebas sin tocarlas.
- **Nuevas:**
  - `/compare` y `/why-answershed` responden 200, tienen título y no mandan cookies;
  - ninguna página pública contiene las palabras de `FORBIDDEN` ni el encuadre prohibido. La prueba busca un patrón sin distinguir mayúsculas, `make (the )?ai recommend`, para que una variante tampoco pase;
  - **ninguna página pública referencia otro dominio** en `<link>`, `<script>`, `<img>` o `@import`/`url()` del CSS: solo rutas relativas;
  - los archivos de fuentes se sirven con su tipo;
  - la portada lleva los tres precios de §3 y el titular y subtítulo exactos;
  - la navegación de toda página pública tiene los seis enlaces de §5.2 y el botón a `/#waitlist`.
- `test_public_pages_set_no_cookies` incluye las dos rutas nuevas.
- Al final, `uv run pytest -q -W error` debe pasar completo.

### 5.8 Revisión visual

Antes de dar por terminada cada página, el builder la abre en el navegador a 1280 px y a 390 px de ancho, y con movimiento reducido. Revisa que no haya texto desbordado, que las tablas se puedan desplazar y que la animación no tape el texto.

## 6. Restricciones

- Commits con la identidad de git de André, en español y sin coautor. No se publica su dirección postal en ninguna página.
- Sitio en inglés.
- Sin archivos de Fontshare ni de OffBit en el repo.
- Los cambios en el CSS del reporte no deben cambiar su contenido: las pruebas del reporte siguen pasando sin tocarlas.
- La hoja de impresión que ya existe (`@media print`) sigue funcionando para el reporte.

## 7. Lo que queda al builder

- Cómo partir el CSS: un solo archivo o uno base más uno de portada. Que no se cargue el JS de la portada en otras páginas.
- La extracción exacta de las animaciones desde la maqueta, siempre que cumpla §5.3.
- Los nombres de clases, evitando chocar con las existentes del reporte y del admin.

## 8. Decisiones mías (revísalas)

- **"Monitoring":** en la matriz, la fila "Continuous daily monitoring" pasa a "Daily tracking" porque se entiende mejor. La categoría "Monitoring tools" se queda, porque es como la busca la gente.
- **El enlace "See a sample report" pasa a "Read the methodology"** hasta que haya un reporte público de muestra.
- **Sin el campo opcional de plan** en la lista de espera (§2).
- **Fuentes guardadas en el sitio** en lugar de Google Fonts o Fontshare, para cumplir el aviso de privacidad.
- **URL `/why-answershed`**, como proponía el copy, porque le ayuda al SEO.
- **Frases cambiadas en el copy de la portada:** quité "get recommended" (está en la lista prohibida) y cambié el título de la página para que no diga "make AI recommend you".
- **El flujo interactivo de la portada se queda** como en la maqueta v8, que André eligió, con la etiqueta "Illustrative example" en la tarjeta (§5.3).
- **Dos líneas del copy de `/why-answershed` se corrigen** por honestidad y encuadre (§5.5).
- **La prueba del encuadre prohibido busca un patrón,** no solo una frase exacta (§5.7).
- **La pantalla de carga se decide midiendo el tiempo de carga,** sin guardar nada en el navegador, para no tocar el aviso de privacidad (§5.3).
- **El trabajo espera a que el tablero termine** sus 6 tareas, en lugar de juntar las ramas a medias.
- **Lo resuelve el builder,** porque no cambia lo que se construye: dibujar en el servidor la gráfica de la comparación y las filas del reporte de ejemplo; diseñar las secciones sin maqueta (Sound familiar?, FAQ y la tercera tarjeta de precios); y cómo trata la prueba de dominios externos el `data:` SVG del grano y los `xmlns`.

## 9. Pendiente de André

1. ¿El rediseño se despliega al servidor antes del ensayo del 14? Si sí, el plan agrega una tarea de despliegue y otra para regresar a la versión anterior si algo falla.
2. ~~Pantalla de carga y títulos letra por letra~~. Resuelto el 12-dic: la pantalla de carga sale solo mientras la página carga de verdad, y los títulos letra por letra se quedan (§5.3).
