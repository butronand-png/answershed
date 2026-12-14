# Segundo motor: un modelo de OpenAI (gpt-6-luna)

Fecha: 14-dic-2026. Estado: borrador para que André lo apruebe.
Base: el reporte interno "IAs con bloqueo de dominios" (13-dic, fuera del repo), las pruebas de motores del 13-dic (scripts fuera del repo) y el texto del sitio de `docs/superpowers/specs/2026-12-14-copy-icp/copy-sitio.md`.

## Para qué

Hoy el motor solo corre Claude. Para André, "tener solo una API nos quita mucho valor como SaaS". La competencia muestra de 2 a 26 asistentes, aunque solo observa. Nosotros probamos la causa, y para eso necesitamos modelos que dejen bloquear sitios en cada petición y cuyos términos dejen vender el resultado. El de OpenAI cumple las dos cosas:
- `filters.blocked_domains` acepta hasta 100 dominios;
- la prueba del 13-dic dio 0 % de fugas en 65 corridas;
- sus términos dejan vender y publicar.

## Qué entra para el miércoles 16-dic (opción 1, aprobada)

- El motor de OpenAI queda conectado en la app y probado sin red. **No se gasta nada.**
- El admin deja elegir el modelo de cada experimento.
- El reporte, la metodología, los términos y el resto del sitio dejan de decir que solo probamos Claude, sin nombrar al segundo modelo en público.

**No entra:**
- un experimento real con OpenAI (unos 42 USD);
- la prueba de la sola lista (1.76 USD, opcional y con OK de André);
- Bedrock, Grok y la capa de solo observar;
- el freno de línea base (ver "Después del 16-dic").

## Decisiones de André (14-dic)

1. **Modelo:** gpt-6-luna. Es el GPT-6 más barato. De sus 0.022 USD por corrida, 0.020 son las dos búsquedas, así que un modelo más chico no ahorra. Los modelos más viejos cobran más por token.
2. **Nombres en público:** el sitio nombra a Claude y no nombra al segundo modelo. No aparecen "OpenAI", "gpt-6-luna", su logo ni "ChatGPT". El segundo modelo es "a second model from another AI developer". Su nombre va solo en el reporte privado de cada cliente y en el admin. Razón: el §10 del Services Agreement de OpenAI prohíbe poner su nombre en nuestro sitio o marketing sin permiso escrito.
3. **Precios, opción B:**
   - el Pilot ($190) corre en un modelo;
   - el Experiment ($490) y el Re-test ($790) corren en los dos, con resultados separados;
   - nunca se promedian modelos.
4. **Repo público:** el README nombra la API como dato técnico ("OpenAI Responses API, gpt-6-luna"). El profesor necesita ver qué APIs usa el proyecto, y el código importa `openai` de todos modos. El sitio sigue sin nombrarla.
5. **Tope diario:** `MAX_DAILY_USD` sube a 100. Subirlo no gasta nada: cada experimento en vivo se lanza a mano y con la casilla de confirmación.

## Enfoques que se consideraron

| Enfoque | Qué implica | Por qué sí o no |
|---|---|---|
| **A. Un modelo por experimento, elegido en el admin (elegido)** | La columna `experiment.model`, que ya existe, decide el motor. "Los dos modelos" son dos experimentos. | Reusa el pipeline, los topes, el reporte y la reanudación tal cual. Cada reporte es de un modelo, que es justo lo que se vende ("resultados separados"). |
| B. Un experimento con brazos de los dos modelos | Duplica cada brazo por modelo dentro del mismo experimento. | Mezcla presupuestos, placebos y reporte. Habría que rehacer el cálculo y el reporte. No cabe antes del miércoles. |
| C. Dejar OpenAI en los scripts de prueba | Nada cambia en la app. | No se puede vender ni enseñar como parte del producto. |

## Diseño

### 1. Motor (`app/engine.py`)

- `OpenAIEngine`, con la misma interfaz que `ClaudeEngine` (`run(RunRequest) -> RunResult`), sobre el SDK oficial `openai` (nueva dependencia).
- Se porta de `OpenAIEngine` de los scripts de prueba del 13-dic, que ya funcionó en vivo.
- **Petición:** Responses API, `model` = gpt-6-luna, `tools: [{"type": "web_search", "filters": {"blocked_domains": [...]}, "user_location": {"type": "approximate", "country": ...}}]`. Además, `tool_choice: "auto"` (igual que Claude), `reasoning: {"effort": "low"}`, `max_output_tokens: 4096` e `include: ["web_search_call.action.sources"]`.
- El SDK no trae `blocked_domains` en sus tipos: se manda como diccionario, y una prueba revisa el cuerpo que sale.
- **Sin búsqueda (brazo SB):** sin `tools`.
- **Lectura de la respuesta:**
  - `text` es el texto de salida;
  - `results` son las fuentes de cada `web_search_call`, con `search` = número de llamada y `pos` = orden dentro de la lista;
  - `cited` son las anotaciones `url_citation`.
  - **Mi decisión:** "leído en B0" se mide con las fuentes, igual que en Claude, donde cuenta todo lo que devolvió la búsqueda y no solo lo citado. En la prueba del 13-dic, gpt-6-luna consultó unos 22 dominios por corrida y citó unos 2. Por eso la lista de "más leídos", las dosis y las fugas de OpenAI se arman sobre un grupo más amplio que el de Claude. El reporte lo dice en la metodología de cada modelo.
- **Uso y costo:** tokens de entrada y salida de `usage` (la salida incluye el razonamiento). Cada `web_search_call` se cobra a 0.01, también `open_page` y `find_in_page`: sobreestima, que es lo seguro para el tope.
- **Errores:** igual que Claude, la excepción lleva `partial_cost_usd`.
- **Reintentos:** los del SDK, como Claude.

### 2. Precios y topes (`app/pricing.py`, `app/config.py`, `app/pipeline.py`)

- `PRICES` suma gpt-6-luna: 0.10 de entrada y 0.50 de salida por millón; con más de 272k de entrada, 0.20 y 0.75.
- El costo estimado por corrida pasa a ser por modelo: Claude 0.0165 (como hoy) y gpt-6-luna 0.023, que incluye unos 0.0005 de extraer marcas con Claude.
- `estimate_experiment_cost` y la reserva de `_Budget` lo toman del modelo del experimento.
- Tope por experimento y por modelo:
  - `MAX_EXPERIMENT_USD`, para Claude, sigue en 40;
  - `MAX_EXPERIMENT_USD_OPENAI` nuevo, en 55 (un Experiment estima unos 44).
- `MAX_DAILY_USD` sube de 40 a 100 en `config.py` y en `.env.example` (decisión de André). Alcanza para los dos modelos el mismo día (unos 72). Si el `.env` del servidor lo define, se cambia al desplegar.
- El admin avisa, sin bloquear, cuando el estimado pasa de lo que queda del tope diario de hoy: "This experiment will pause when today's spending limit is reached, and you can resume it tomorrow."
- **Nuevos ajustes:**
  - `OPENAI_API_KEY`;
  - `OPENAI_MODEL` = gpt-6-luna, para cambiar de modelo sin tocar código;
  - `.env.example` documenta los dos.

### 3. Worker (`app/worker.py`)

- En vivo, el worker arma el motor según `experiment.model` y guarda uno por modelo.
- Si falta la llave del modelo elegido, ese experimento queda en `error` con un mensaje claro. El worker no se cae al arrancar.
- En replay no cambia nada.

### 4. Admin

- El formulario nuevo tiene un selector de modelo: "Claude Haiku 5.5" y "gpt-6-luna".
- El estimado de corridas y costo usa el modelo elegido.
- **En replay solo se ofrece Claude.** La grabación de la demo es de Claude: un experimento "de OpenAI" en replay enseñaría datos de Claude con otro nombre.
- **Con gpt-6-luna, las fuentes con ruta (`g2.com/categories`) se rechazan:** "This model blocks whole domains only." Sus filtros no documentan rutas.
- `tool_version` se guarda como `web_search` para OpenAI.
- La aviso de modo live dice: "Live mode: every run calls the API of the model you pick and costs money."
- **Mi decisión:** para correr los dos modelos, el admin crea dos experimentos. Una casilla "both models" puede venir después.

### 5. Reporte privado

- El encabezado y los textos usan el nombre del modelo del experimento: "{modelo} via API · 1,920 runs", "Who {modelo} recommends", "{modelo} did not recommend…".
- El reporte puede decir "gpt-6-luna". Nunca dice "OpenAI".
- **Los dominios del reporte se vuelven enlaces** a una página que el modelo leyó de ese dominio. Si no hay ninguna, el enlace va a `https://dominio`. La guía de búsqueda de OpenAI pide citas como enlaces cuando se muestra información de la búsqueda. Se aplica a todos los modelos, por sencillez.

### 6. Texto público

- **Portada y Why:** este trabajo no depende del texto nuevo del ICP (`docs/superpowers/specs/2026-12-14-copy-icp/copy-sitio.md`), que sigue sin commit y tiene decisiones abiertas. El cambio se aplica al texto que esté en vivo cuando entre el motor:
  - Si el texto del ICP ya está en `main`, se usa su tabla "Si entra el segundo modelo".
  - Si no, se cambian estas líneas del texto actual:
    - Portada, tabla comparativa: "today tests Claude" → "tests 2 AI models".
    - Portada, texto de precios: "Early-access pricing, in US dollars. One experiment is one buying question on one date. A Pilot tests one AI model. An Experiment and a Re-test run on both models we test, with separate results for each. We have no published case studies yet, which is why prices are low. If prices go up, we'll post the new ones here 30 days before they take effect."
    - Portada, nota bajo precios: "Models tested today: Claude Haiku 5.5 and a second model from another AI developer, both through their APIs with web search. Each report names the model it tested."
    - Portada y Why, pregunta "Which AI do you test?": "Two models today, through their APIs with web search: Claude Haiku 5.5 and a second model from another AI developer. Each report names the model it tested. Each model runs the full experiment and gets its own results. They search the web with different tools, so a site that moves one can leave the other unchanged. Answers in consumer apps can differ."
    - Why, "Pick something else": el título "You need ChatGPT, Gemini and Google AI Mode covered today." pasa a "You need many AI assistants covered today.", porque nombra un producto de OpenAI. El texto pasa a "We test two AI models through their APIs. Monitoring tools cover many more." La cifra "2 to 11" se quita: Peec llega a 26 en Enterprise.
- **Pie de página (`base.html`):** "Not affiliated with or endorsed by Anthropic or any other AI developer."
- **Términos, apertura:** "{{ product_name }} runs experiments on AI models through their APIs with web search: today, Claude Haiku 5.5 and a second model from another AI developer. Each report names the model it tested. For each source you give us, it measures how that model's recommendation rate for your brand changes when the source is blocked."
- **Términos, cierre:** "Claude is a product of Anthropic. We only measure the models we test."
- **Metodología:**
  - Apertura: "An experiment asks an AI model one buying question many times with web search… When an experiment covers two models, each runs the full design on its own and gets its own results. We never average across models."
  - Donde se describe el método, "Claude" pasa a "the model". La prueba del 13-dic queda como "in a test with Claude…" y termina con "every arm with web search sends a block list, for every model we test."
  - Límites: "We measure AI models through their APIs with web search: Claude Haiku 5.5 and a second model from another AI developer, named in each report. We do not measure consumer AI apps, and a result for one model says little about another."
  - Línea nueva: "Sources in a report link to the page the model read."
- **Compare:** motores cubiertos "1 · Claude" → "2 · via API"; nota "source testing · today: Claude" → "source testing · 2 AI models".
- **Avisos (`_disclaimers.html`):**
  - en el reporte, "Measures {modelo} through the API with web search. It does not measure consumer AI apps, and a result for one model says little about another.";
  - en metodología, términos y estudio, la versión sin nombre del segundo modelo.
- **Lo que no cambia:** el ejemplo de CRM y el estudio público siguen diciendo Claude, porque sus datos son de Claude.
- **Revisión gratis y pilotos gratis:** corren en Claude, porque es lo más barato y el caso que se publica solo nombra a Claude. Contesta el [NEED] de copy-sitio.md: "The free check runs on Claude."
- **Cuándo:** el texto de "dos modelos" sale junto con el motor. Hasta entonces, el sitio dice "Claude only".

### 7. README del repo

- Donde dice que el producto mide "only Claude Haiku 5.5", pasa a decir que mide dos modelos por API con búsqueda web: Claude Haiku 5.5 (Anthropic Messages API) y gpt-6-luna (OpenAI Responses API).
- La fila "10. APIs" de la tabla de la rúbrica suma la Responses API de OpenAI, con `web_search` y `filters.blocked_domains`.
- Agrega los ajustes nuevos (`OPENAI_API_KEY`, `OPENAI_MODEL`, `MAX_EXPERIMENT_USD_OPENAI`) y el tope diario de 100.
- Sin logo y sin decir "ChatGPT".

### 8. Pruebas

- Todas sin red: transporte simulado y un guardia que hace fallar cualquier conexión real, como en los scripts del 13-dic.
- Qué cubren:
  - el cuerpo de la petición (lista cruda, `user_location`, `include`, SB sin herramientas);
  - la lectura de fuentes, citas y texto;
  - el costo y el costo parcial ante errores;
  - los precios y topes por modelo;
  - el worker con llave faltante;
  - el admin: selector, replay solo Claude, rechazo de rutas;
  - las etiquetas y los enlaces del reporte.
- Toda la suite actual debe seguir en verde.

## Riesgos

- **El filtro de OpenAI solo está en la guía, no en la referencia formal ni en el SDK.** Podría cambiar sin aviso. Lo cubre la revisión de fugas de cada reporte, que ya alerta si pasan de 2 %.
- **No se sabe si la sola lista cambia las respuestas de OpenAI**, como pasó con Claude. El bloqueo de control en B0 ya aplica a todos los modelos, así que los brazos se comparan igual. La prueba de 1.76 USD lo mediría.
- **gpt-6-luna nombró solo unas 2 marcas por respuesta** en la prueba de contraseñas del 13-dic. Claude nombra de 5 a 7. Con la opción C del ICP (vender solo a marcas que Claude ya nombra), la mitad OpenAI de un Experiment puede salir en cero para muchas retadoras.
- **Los costos de OpenAI salen de una sola pregunta** (contraseñas, unas 2 búsquedas por corrida). Con CRM pueden cambiar.

## Después del 16-dic

- **Freno de línea base:** si la marca sale en menos del 5 % de las corridas de B0 de un modelo, el experimento se detiene y entrega solo la línea base de ese modelo. Así la mitad OpenAI cuesta unos 5 USD en vez de unos 43 cuando no hay nada que mover. El umbral es mi propuesta.
- **Antes de vender con OpenAI:** la prueba de la sola lista (1.76 USD) y comparar gpt-6-luna contra gpt-6.1-terra en la pregunta de CRM (unos 1.30 USD), para ver si un modelo mayor nombra más marcas. Las dos solo con el OK de André.
- **Tercer motor:** Bedrock, primero con gpt-6-luna como control y luego Amazon Ergo-1.0.

## Lo que decide quien construya

- Nombres de clases, ajustes y módulos.
- Cómo se cuenta cada acción de búsqueda cobrada.
- Qué URL usar por dominio en el reporte.
- Si la variante `www.` se sigue mandando: con OpenAI sobra, pero D16 queda en 32 entradas, dentro del tope de 100.
- El orden de los commits.
