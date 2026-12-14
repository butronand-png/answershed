# Segundo motor (gpt-6-luna) · plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** gpt-6-luna queda como segundo motor del experimento, con su propio precio y su propio tope. El admin deja elegir el modelo, el reporte usa el nombre del modelo que probó y el sitio deja de decir "solo Claude" sin nombrar al segundo modelo. Todo se prueba sin red y sin gastar.

**Architecture:** La columna `experiment.model`, que ya existe, decide el motor. Cada experimento usa un solo modelo, y para los dos modelos se crean dos experimentos. Un registro nuevo (`app/models.py`) da el nombre y el proveedor de cada modelo. `app/pricing.py` da su precio, su costo por corrida y su tope. `make_engine(settings, model)` arma `ClaudeEngine` u `OpenAIEngine`, y el worker guarda un motor por modelo. El pipeline, la reanudación y el reporte no cambian de forma.

**Tech Stack:** Python 3, FastAPI y Jinja2, arq, Postgres, SDK `openai` (nuevo) sobre la Responses API, `httpx.MockTransport` en las pruebas.

**Spec:** `docs/superpowers/specs/2026-12-14-segundo-motor-design.md`

## Global Constraints

- **Rama `segundo-motor`, creada desde `origin/main` (e4b8ca8).** Los commits van con la identidad de git de André, en español y sin trailers ni coautor. Al final se hace push y se abre un PR (Task 7). André es quien une.
- **Nada gasta.**
  - Ningún paso corre en modo live ni llama a una API pagada.
  - Las pruebas de OpenAI usan `httpx.MockTransport` y un guardia que hace fallar cualquier conexión real.
  - Nunca se levanta el worker ni el stack completo con `docker compose up`: el `.env` local trae `ENGINE_MODE=live` y la llave, y al arrancar el worker vuelve a encolar los experimentos pendientes, que se pagarían. Para las pruebas basta `docker compose up -d db`.
- **Archivos.**
  - Se agregan por ruta solo los archivos de cada tarea. Nunca entran `reports/`, `research_notes/`, `.superpowers/`, `investigacion-distribucion/`, `docs/superpowers/specs/2026-12-14-copy-icp/` ni `data/replay/demo.*`.
  - Ningún archivo del repo lleva rutas absolutas locales.
- **Nombres.**
  - **Público:** portada, `/why-answershed`, `/compare`, `/terms`, `/privacy`, `/methodology`, `/study`, `/feedback` y pie de página. Nunca dicen "OpenAI", "ChatGPT" ni "gpt-", ni Perplexity. El segundo modelo es "a second model from another AI developer".
  - **Admin y reporte privado:** pueden decir "gpt-6-luna", nunca "OpenAI".
  - **README:** puede decir "OpenAI Responses API" y "gpt-6-luna", sin logo y sin "ChatGPT".
- **Valores de la spec:**
  - gpt-6-luna cuesta 0.10 de entrada y 0.50 de salida por millón de tokens. Con más de 272,000 tokens de entrada por petición, 0.20 y 0.75.
  - Cada `web_search_call` se cobra a `PRICE_SEARCH` (0.01).
  - Costo estimado por corrida con búsqueda: 0.0165 (Claude) y 0.023 (gpt-6-luna), con la extracción incluida. Sin búsqueda: `COST_RUN_NO_SEARCH` (0.0006) para los dos.
  - `MAX_DAILY_USD=100`, `MAX_EXPERIMENT_USD=40` (Claude), `MAX_EXPERIMENT_USD_OPENAI=55`, `OPENAI_MODEL=gpt-6-luna`, `OPENAI_API_KEY` vacío por omisión.
  - Petición: `reasoning.effort="low"`, `max_output_tokens=4096` (`settings.max_tokens`), `tool_choice="auto"`, `include=["web_search_call.action.sources"]`.
  - La extracción de marcas sigue siempre en Claude.
- **Idiomas:** los textos al usuario van en inglés. Los comentarios y docstrings, en español, como en el resto del repo.
- **Docker:** nunca `docker inspect`, `docker compose config` (salvo `-q`) ni `printenv`/`env` dentro de contenedores.
- **Pruebas:** `uv run pytest -q` con Postgres arriba. Toda la suite queda en verde al cerrar cada tarea.

## Review Focus

1. **Respuesta cortada de OpenAI.** Si llega `status: "incomplete"` por `max_output_tokens`, con solo un item `reasoning` y sin `message`, el texto queda vacío, `stop_reason` es `"max_tokens"` y no se lanza ninguna excepción. Así cuenta como recortada en la calidad del reporte (Task 2).
2. **`web_search_call` raros.** Un `web_search_call` sin `action`, o un `open_page` sin `sources`, cuenta como una búsqueda cobrada y no rompe la lectura (Task 2).
3. **Llave que falta.** Si se reanuda un experimento de gpt-6-luna en un worker sin `OPENAI_API_KEY`, el experimento queda en `error` con el motivo y el worker no se cae. Al poner la llave, Resume lo corre: el caché de motores no guarda fallas (Task 3).
4. **Modelo no ofrecido en el admin.** Un POST con un modelo que no se ofreció (gpt-6-luna en replay, o un id inventado) da 400 con mensaje y no crea ni encola nada (Task 4).
5. **Enlaces seguros.**
   - Una URL de resultado que no es `http(s)` nunca llega a un `href`, y el enlace cae a `https://<fuente>`.
   - Un reporte guardado antes de este cambio, sin `links`, también cae a `https://<fuente>` (Task 5).

---

## Mapa de archivos

| Archivo | Qué hace |
|---|---|
| `app/models.py` (nuevo) | Registro de modelos: nombre largo, nombre corto y proveedor. |
| `app/pricing.py` | Precios por modelo, umbral de tarifa alta por modelo, costo por corrida y tope por modelo. |
| `app/config.py`, `.env.example` | Ajustes nuevos y tope diario de 100. |
| `app/engine.py` | `OpenAIEngine` y `make_engine(settings, model)`. |
| `app/worker.py`, `app/pipeline.py`, `compose.yaml` | Un motor por modelo, con la reserva y el tope del modelo del experimento. La web no recibe la llave de OpenAI. |
| `app/inputs.py`, `app/queue.py`, `app/web/admin.py`, `admin/new.html`, `admin/_estimate.html` | Selector de modelo, sus validaciones, el estimado por modelo y el aviso del tope diario. |
| `app/report.py`, `app/web/report.py`, `report.html`, `_macros.html`, `_disclaimers.html` | Nombre del modelo en el reporte y dominios como enlaces. |
| Plantillas públicas, `scripts/seed_feedback.py`, `README.md` | Texto de dos modelos, sin nombrar al segundo. |

---

### Task 1: Registro de modelos, precios y topes

**Files:**
- Create: `app/models.py`, `tests/test_models.py`
- Modify: `app/pricing.py`, `app/config.py`, `.env.example`, `tests/test_pricing.py`, `tests/test_config.py` (líneas 22 y 84: el tope diario por omisión pasa a 100.0), `tests/test_deploy.py:452-463`
- También entran aquí la spec y este plan.

**Interfaces:**
- Produces:
  - `app/models.py`:
    - `ModelInfo(label: str, short: str, provider: str)`, frozen;
    - `MODELS = {"claude-haiku-5-5": ModelInfo("Claude Haiku 5.5", "Claude", "anthropic"), "gpt-6-luna": ModelInfo("gpt-6-luna", "gpt-6-luna", "openai")}`;
    - `model_label(model: str) -> str` y `model_short(model: str) -> str`, que dan el id tal cual si no está en `MODELS`;
    - `is_openai(model: str) -> bool`, que es `False` para cualquier id fuera de `MODELS`.
  - `app/pricing.py`:
    - `ModelPrices` gana `long_at: int = LONG_PROMPT` y `cost_run_search: float = COST_RUN_SEARCH`, así que las constantes se definen antes de la clase;
    - `PRICES["gpt-6-luna"]`;
    - `usage_cost` usa `prices.long_at`;
    - `cost_run_search(model: str) -> float` devuelve `COST_RUN_SEARCH` si el modelo no está en `PRICES`;
    - `estimate_experiment_cost(..., model: str = "claude-haiku-5-5")`;
    - `experiment_cap(model: str, settings) -> float`.
  - `Settings`: `openai_api_key: str = ""`, `openai_model: str = "gpt-6-luna"`, `max_experiment_usd_openai: float = 55.0`, `max_daily_usd: float = 100.0`.

- [ ] **Step 1: Crear la rama y subir la spec y el plan**

```bash
git switch -c segundo-motor origin/main
git add docs/superpowers/specs/2026-12-14-segundo-motor-design.md docs/superpowers/plans/2026-12-14-segundo-motor.md
git commit -m "Spec y plan del segundo motor (gpt-6-luna)"
```

- [ ] **Step 2: Escribir las pruebas que fallan**

```python
# tests/test_models.py
def test_names_and_provider():
    assert (model_label("claude-haiku-5-5"), model_short("claude-haiku-5-5")) == ("Claude Haiku 5.5", "Claude")
    assert model_label("gpt-6-luna") == model_short("gpt-6-luna") == "gpt-6-luna"
    assert model_label("mdl") == model_short("mdl") == "mdl"
    assert is_openai("gpt-6-luna") and not is_openai("claude-haiku-5-5") and not is_openai("mdl")

def test_every_priced_model_has_a_name_and_every_name_has_prices():
    assert set(MODELS) == set(PRICES)

# tests/test_pricing.py
def test_gpt_6_luna_prices_and_its_long_rate_above_272k():
    p = model_prices("gpt-6-luna")
    assert (p.input, p.output, p.input_long, p.output_long) == pytest.approx((0.10e-6, 0.50e-6, 0.20e-6, 0.75e-6))
    assert (p.long_at, model_prices("claude-haiku-5-5").long_at) == (272_000, 100_000)
    assert usage_cost(Usage(272_000, 1_000, 2), "gpt-6-luna") == pytest.approx(272_000 * 0.10e-6 + 1_000 * 0.50e-6 + 0.02)
    assert usage_cost(Usage(272_001, 1_000, 0), "gpt-6-luna") == pytest.approx(272_001 * 0.20e-6 + 1_000 * 0.75e-6)

def test_cost_per_run_estimate_and_cap_by_model():
    assert (cost_run_search("claude-haiku-5-5"), cost_run_search("gpt-6-luna"), cost_run_search("m")) == (0.0165, 0.023, COST_RUN_SEARCH)
    assert estimate_experiment_cost(10, model="gpt-6-luna") == pytest.approx(1900 * 0.023 + 20 * 0.0006)  # 43.712
    assert estimate_experiment_cost(10) == pytest.approx(31.362)
    s = Settings(_env_file=None)
    assert (s.max_daily_usd, s.max_experiment_usd, s.max_experiment_usd_openai) == (100.0, 40.0, 55.0)
    assert (s.openai_model, s.openai_api_key) == ("gpt-6-luna", "")
    assert (experiment_cap("gpt-6-luna", s), experiment_cap("claude-haiku-5-5", s), experiment_cap("m", s)) == (55.0, 40.0, 40.0)
```

In `tests/test_deploy.py::test_env_example_names_the_domain_and_holds_no_secrets`:
- `values["MAX_DAILY_USD"] == "100.0"`, `values["MAX_EXPERIMENT_USD_OPENAI"] == "55.0"`, `values["OPENAI_MODEL"] == "gpt-6-luna"`;
- `values["OPENAI_API_KEY"] == ""`, junto a las demás llaves vacías.

- [ ] **Step 3: Correr y ver que fallan.** `uv run pytest -q tests/test_models.py tests/test_pricing.py tests/test_config.py tests/test_deploy.py`. Esperado: `ModuleNotFoundError: app.models` y aserciones de 40.0.

- [ ] **Step 4: Implementar.**
  - `app/models.py`, la tabla de `PRICES` y las funciones de la sección Interfaces.
  - `experiment_cap` da `settings.max_experiment_usd_openai` si `is_openai(model)`; si no, `settings.max_experiment_usd`.
  - Actualizar el docstring de `app/pricing.py`, que dice "de Claude".
  - En `.env.example`: `OPENAI_API_KEY=` junto a `ANTHROPIC_API_KEY=`, `OPENAI_MODEL=gpt-6-luna`, `MAX_DAILY_USD=100.0` y `MAX_EXPERIMENT_USD_OPENAI=55.0`, cada uno con una línea de comentario.

- [ ] **Step 5: Correr toda la suite.** `uv run pytest -q`. Esperado: verde.

- [ ] **Step 6: Commit**

```bash
git add app/models.py app/pricing.py app/config.py .env.example tests/test_models.py tests/test_pricing.py tests/test_config.py tests/test_deploy.py
git commit -m "Precios, costo por corrida y tope de gpt-6-luna; tope diario de 100 USD"
```

### Task 2: `OpenAIEngine` y `make_engine` por modelo

**Files:**
- Modify: `app/engine.py`, `pyproject.toml` y `uv.lock` (con `uv add "openai>=3.68"`), `tests/test_engine.py`
- Create: `tests/test_engine_openai.py`

**Interfaces:**
- Consumes: `model_prices` y `usage_cost(Usage, model)` (Task 1), `is_openai` (Task 1), y los campos de `Settings`.
- Produces:
  - `OpenAIEngine(client, *, model: str, max_output_tokens: int, effort: str = "low")`, con `charges = True`, `tool(blocked, country) -> dict` y `async run(req: RunRequest) -> RunResult`.
  - `make_engine(settings, model: str | None = None) -> ClaudeEngine | OpenAIEngine | ReplayEngine`:
    - en replay devuelve `ReplayEngine` sea cual sea el modelo;
    - en live, sin modelo, usa `settings.engine_model`;
    - si `is_openai(model)`, pide `settings.openai_api_key`. Si falta, lanza `ValueError(f"OPENAI_API_KEY is required to run {model} in live mode.")`. Si está, arma `openai.AsyncOpenAI(api_key=..., max_retries=6, timeout=180.0)`;
    - si no es de OpenAI, sigue igual que hoy.

- [ ] **Step 1: Escribir las pruebas que fallan** en `tests/test_engine_openai.py`.
  - Un fixture autouse `no_network` cambia `socket.create_connection` y `socket.getaddrinfo` por funciones que lanzan `AssertionError`.
  - `_client(handler)` es `openai.AsyncOpenAI(api_key="sk-test-not-real", max_retries=0, http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))`. El handler guarda `json.loads(request.content)` y responde `httpx.Response(200, json=RESP)`.
  - `RESP` trae `status: "completed"`, `model: "gpt-6-luna"` y `output` con cuatro items:
    1. `reasoning`;
    2. `web_search_call` con `action: {"type": "search", "sources": [{"type": "url", "url": "https://www.g2.com/categories/crm"}, {"type": "url", "url": "https://reddit.com/r/crm"}]}`;
    3. `web_search_call` con `action: {"type": "open_page", "url": "https://capterra.com/crm"}`;
    4. `message` con `output_text` "Try HubSpot." y una anotación `url_citation` a la URL de g2, con título "Best CRM".
  - `usage` es `{"input_tokens": 19000, "output_tokens": 385, ...}`.

```python
async def test_request_body_and_parsing():
    r = await _engine(handler).run(RunRequest("best crm?", "SRC:g2.com", 0, ("g2.com", "www.g2.com"), True, "US"))
    assert sent[0] == {"model": "gpt-6-luna", "input": "best crm?",
        "tools": [{"type": "web_search", "filters": {"blocked_domains": ["g2.com", "www.g2.com"]},
                   "user_location": {"type": "approximate", "country": "US"}}],
        "tool_choice": "auto", "reasoning": {"effort": "low"}, "max_output_tokens": 4096,
        "include": ["web_search_call.action.sources"]}
    assert [(x["search"], x["pos"], x["domain"]) for x in r.results] == [(0, 0, "g2.com"), (0, 1, "reddit.com"), (1, 0, "capterra.com")]
    assert r.cited == [{"url": "https://www.g2.com/categories/crm", "domain": "g2.com", "title": "Best CRM"}]
    assert (r.text, r.stop_reason, r.usage) == ("Try HubSpot.", "end_turn", Usage(19000, 385, 2))
    assert r.cost_usd == pytest.approx(19000 * 0.10e-6 + 385 * 0.50e-6 + 0.02)

async def test_no_block_list_or_country_sends_neither():  # tools == [{"type": "web_search"}]
async def test_no_search_sends_no_tools():                # sin "tools", "tool_choice" ni "include"
async def test_cut_off_answer_is_max_tokens_with_empty_text():   # status "incomplete", reason "max_output_tokens", solo reasoning
    assert (r.text, r.stop_reason, r.results) == ("", "max_tokens", [])
async def test_search_call_without_action_counts_and_does_not_break():  # usage.searches == 1, results == []
async def test_two_messages_join_with_a_blank_line():     # "A" y "B" -> "A\n\nB"
async def test_http_error_carries_zero_partial_cost():    # respuesta 500: la excepción lleva partial_cost_usd == 0.0 y partial_usage == Usage()
```

In `tests/test_engine.py`:
- `make_engine(live_settings, "gpt-6-luna")` sin `openai_api_key` lanza `ValueError`, con match `"OPENAI_API_KEY is required to run gpt-6-luna"`.
- Con la llave da un `OpenAIEngine` con `.model == "gpt-6-luna"`.
- En replay, con ese modelo, da un `ReplayEngine`.
- `test_only_live_engine_charges` también revisa `OpenAIEngine.charges is True`.

- [ ] **Step 2: Correr y ver que fallan.** `uv run pytest -q tests/test_engine_openai.py tests/test_engine.py`. Esperado: `ImportError: OpenAIEngine`.

- [ ] **Step 3: Implementar.**
  - Agregar la dependencia: `uv add "openai>=3.68"`.
  - Portar la lectura de `OpenAIEngine.parse` de los scripts de prueba del 13-dic, sobre el cuerpo JSON crudo (`client.responses.with_raw_response.create(**body)` y `.http_response.json()`). Así no se pierden campos que los tipos del SDK no traen, como `action.sources`. `blocked_domains` va como diccionario.
  - **Resultados:**
    - cada `web_search_call` es una búsqueda (`search` = su índice entre las llamadas);
    - sus `action.sources` dan los resultados con `pos`;
    - un `open_page` con `url` da un resultado más;
    - `title` es `None`.
  - **Uso y costo:**
    - `Usage(input_tokens, output_tokens, número de web_search_call)`;
    - el costo es `usage_cost(usage, self.model)`: una sola petición por corrida, y los tokens en caché a tarifa completa, que sobreestima.
  - **`stop_reason`:** `"end_turn"` si `status == "completed"`; `"max_tokens"` si viene `incomplete` por `max_output_tokens`; si no, el `status` tal cual.
  - **Errores:** como en `ClaudeEngine`, toda excepción sale con `partial_cost_usd = 0.0` y `partial_usage = Usage()`.
  - `blocked` se manda tal como llega, con `www.`: D16 suma 32 entradas, bajo el tope de 100.

- [ ] **Step 4: Correr toda la suite.** `uv run pytest -q`. Esperado: verde.

- [ ] **Step 5: Commit**

```bash
git add app/engine.py pyproject.toml uv.lock tests/test_engine.py tests/test_engine_openai.py
git commit -m "OpenAIEngine: gpt-6-luna por la Responses API con filters.blocked_domains, probado sin red"
```

### Task 3: Worker y pipeline por modelo

**Files:**
- Modify: `app/worker.py`, `app/pipeline.py`, `compose.yaml`, `tests/test_worker.py`, `tests/test_pipeline.py`, `tests/test_deploy.py:128-139`

**Interfaces:**
- Consumes: `make_engine(settings, model)` (Task 2); `cost_run_search(model)` y `experiment_cap(model, settings)` (Task 1).
- Produces:
  - `_Budget(today, experiment, max_daily, max_experiment, reserve: float = COST_RUN_SEARCH)`;
  - `engine_for(ctx: dict, model: str)` en `app/worker.py`, que deja pasar el `ValueError` de `make_engine`;
  - `experiment_job` devuelve `"no_engine"` cuando falta la llave.

- [ ] **Step 1: Escribir las pruebas que fallan**

```python
# tests/test_worker.py
async def test_a_missing_key_leaves_only_that_experiment_in_error_and_resume_works_once_it_is_set(calls):
    store = LockStore(True, exp={"id": 7, "status": "queued", "engine_mode": "live", "model": "gpt-6-luna"})
    settings = Settings(_env_file=None, engine_mode="live", anthropic_api_key="sk-a")
    ctx = {**_ctx(store, mode="live"), "settings": settings, "engines": {}}
    assert await w.experiment_job(ctx, 7) == "no_engine" and calls == []
    assert store.statuses == [(7, "error", None, "Cannot run this experiment: OPENAI_API_KEY is required to run gpt-6-luna in live mode.")]
    ctx["settings"] = settings.model_copy(update={"openai_api_key": "sk-o"})
    assert await w.experiment_job(ctx, 7) == "done" and calls == [7]
    assert isinstance(ctx["engines"]["gpt-6-luna"], OpenAIEngine)

# tests/test_pipeline.py
def test_budget_reserves_the_cost_of_the_experiments_model():
    b = _Budget(0.0, 0.0, 1.0, 0.05, reserve=0.023)
    assert b.try_reserve() and b.try_reserve() and not b.try_reserve()

async def test_a_gpt_6_luna_experiment_pauses_at_its_own_cap(store):
    # Se crea como _new, pero con model="gpt-6-luna".
    assert await run_experiment(eid, settings=S(max_experiment_usd=100.0, max_experiment_usd_openai=0.05), **_kw(store, eng)) == "paused_budget"
```

En `tests/test_deploy.py::test_web_gets_no_api_key_because_only_the_worker_calls_the_api`:
- `services["web"]["environment"]["OPENAI_API_KEY"] == ""`;
- `"OPENAI_API_KEY" not in services["worker"]["environment"]`;
- `"openai_api_key"` se suma a los nombres que el código web no puede contener.

- [ ] **Step 2: Correr y ver que fallan.** `uv run pytest -q tests/test_worker.py tests/test_pipeline.py tests/test_deploy.py`.

- [ ] **Step 3: Implementar.**
  - **`startup`:**
    - pone `ctx["engines"] = {}`;
    - en replay arma de una vez `ctx["engines"]["replay"] = make_engine(settings)`, para que el aviso del archivo faltante salga al arrancar, como hoy;
    - en live no arma nada.
  - **`engine_for`:**
    - la llave del caché es `"replay"` fuera de live y el `model` en live;
    - solo guarda los motores que sí se armaron.
  - **`experiment_job`:**
    - después de la guarda de modo, `except ValueError` deja el experimento en error con `f"Cannot run this experiment: {e}"` y devuelve `"no_engine"`;
    - si el motor se armó, se pasa a `run_experiment`.
  - **`_run_phase`:** arma `_Budget` con `experiment_cap(exp["model"], settings)` y `reserve=cost_run_search(exp["model"])`.
  - **`compose.yaml`:** el servicio `web` agrega `OPENAI_API_KEY: ""` junto a `ANTHROPIC_API_KEY: ""`.
  - **Pruebas que ya existían:**
    - en `tests/test_worker.py`, `_ctx` agrega `"engines": {"replay": None}`;
    - las pruebas en live llenan `engines` con el modelo de su `exp`;
    - `test_startup_requeues_resumable_experiments` revisa `ctx["engines"] == {"replay": "engine"}`.

- [ ] **Step 4: Correr toda la suite.** `uv run pytest -q`. Esperado: verde.

- [ ] **Step 5: Commit**

```bash
git add app/worker.py app/pipeline.py compose.yaml tests/test_worker.py tests/test_pipeline.py tests/test_deploy.py
git commit -m "Worker con un motor por modelo y presupuesto con la reserva y el tope del modelo del experimento"
```

### Task 4: Entradas, cola y admin con selector de modelo

**Files:**
- Modify: `app/inputs.py`, `app/queue.py`, `app/web/admin.py`, `app/web/templates/admin/new.html`, `app/web/templates/admin/_estimate.html`, `tests/test_inputs.py`, `tests/test_web_admin.py` (incluida la línea 517)

**Interfaces:**
- Consumes: `is_openai` y `model_label` (Task 1); `estimate_experiment_cost(..., model=)` y `experiment_cap` (Task 1).
- Produces:
  - `allowed_models(settings) -> list[str]`: `[settings.engine_model]` en replay; `[settings.engine_model, settings.openai_model]` en live.
  - `validate_experiment_inputs(..., model: str | None = None)`: con `None` o `""` se usa `settings.engine_model`.
  - `ExperimentInputs.model: str`, campo nuevo sin valor por omisión, después de `est_cost_usd`.
  - `ExperimentForm.model: str = ""`.
  - `create_and_enqueue` guarda `model=inputs.model` y `tool_version="web_search" if is_openai(inputs.model) else settings.search_tool_version`.

- [ ] **Step 1: Escribir las pruebas que fallan**

Mensajes exactos de `validate_experiment_inputs`, en este orden:

| Caso | Mensaje |
|---|---|
| Modelo de OpenAI en replay | `f"Replay mode only has recorded runs of {model_label(settings.engine_model)}."` |
| Cualquier otro modelo que no esté en `allowed_models` | `"Pick one of the listed models."` |
| Modelo de OpenAI con una fuente con ruta | `"This model blocks whole domains only."` |
| Costo sobre el tope | El texto de siempre, con `experiment_cap(model, settings)` en lugar de `max_experiment_usd` |

```python
# tests/test_inputs.py
def test_model_defaults_to_claude_and_gpt_6_luna_uses_its_own_estimate_and_cap():
    live = _settings(engine_mode="live", max_experiment_usd_openai=1.0)
    assert _ok(sources_text="g2.com", settings=live).model == live.engine_model
    with pytest.raises(ValueError, match="exceeds the 1.00 USD limit"):
        validate(..., sources_text="g2.com", model="gpt-6-luna", settings=live)
    got = validate(..., sources_text="g2.com", model="gpt-6-luna", settings=_settings(engine_mode="live"))
    assert got.est_cost_usd == pytest.approx(estimate_experiment_cost(1, model="gpt-6-luna"))
def test_gpt_6_luna_rejects_path_sources():        # "g2.com/categories/crm" -> "This model blocks whole domains only."
def test_replay_only_offers_the_recorded_model():  # model="gpt-6-luna" en replay -> "Replay mode only has recorded runs of"
```

En `tests/test_web_admin.py`, con `_app(...)`:
- **Replay:** `/admin/new` tiene un solo `<option` en `#model` y no contiene `gpt-6-luna`.
- **Live:** ofrece `mdl` y `gpt-6-luna`, y muestra `"Live mode: every run calls the API of the model you pick and costs money."`.
- **Live, crear con `model=gpt-6-luna`, `sources=g2.com` y la casilla marcada:** el experimento queda con `model == "gpt-6-luna"`, `tool_version == "web_search"` y `est_cost_usd == approx(estimate_experiment_cost(1, model="gpt-6-luna"))`.
- **Live, `model=claude-opus-5-5`:** 400 con `"Pick one of the listed models."` y `queue.ids == []`.
- **Replay, `model=gpt-6-luna`:** 400 y `queue.ids == []`.
- **Estimado en live con `max_daily_usd=1.0`:** el fragmento trae `"This experiment will pause when today's spending limit is reached, and you can resume it tomorrow."`. Con `max_daily_usd=1000.0` no lo trae.
- **Línea 517:** la casilla ahora dice `"I understand this experiment makes real API calls and spends money, up to the limit shown above."`.

- [ ] **Step 2: Correr y ver que fallan.** `uv run pytest -q tests/test_inputs.py tests/test_web_admin.py`.

- [ ] **Step 3: Implementar.**
  - **`_estimate_context`:**
    - pasa a ser `async` y recibe el `request`;
    - el gasto de hoy es `await store.spent_since(...)`, con la medianoche UTC de hoy, la misma ventana que `_Budget` (`app.pipeline._midnight_utc`);
    - agrega `model_label`, `cap` y `pauses_today` (live y estimado > `max_daily_usd` − gasto de hoy).
  - **`_new_page`:**
    - pasa `models = [(m, model_label(m)) for m in allowed_models(settings)]`;
    - queda seleccionado `form.model` o el primero.
  - **`new.html`:** `<label for="model">AI model</label>` con `<select id="model" name="model">` antes de "Search country"; el aviso de modo live y la casilla con el texto de arriba.
  - **`_estimate.html`:**
    - en live, `"Live mode: launching spends real money through the {{ model_label }} API, up to {{ "%.2f"|format(cap) }} USD per experiment."`;
    - si `pauses_today`, el aviso del tope diario en `<p class="estimate-warn">`;
    - el texto de modo estudio dice "the model" en lugar de "Claude".
  - El admin nunca importa `make_engine` ni lee `openai_api_key` (`tests/test_deploy.py` lo revisa).

- [ ] **Step 4: Correr toda la suite.** `uv run pytest -q`. Esperado: verde.

- [ ] **Step 5: Commit**

```bash
git add app/inputs.py app/queue.py app/web/admin.py app/web/templates/admin/new.html app/web/templates/admin/_estimate.html tests/test_inputs.py tests/test_web_admin.py
git commit -m "Admin: elegir el modelo de cada experimento, con su estimado, su tope y el aviso del tope diario"
```

### Task 5: Reporte privado con el nombre del modelo y dominios como enlaces

**Files:**
- Modify: `app/report.py`, `app/web/report.py`, `app/web/study.py`, `app/web/templates/report.html`, `app/web/templates/_macros.html`, `app/web/templates/_disclaimers.html`, `tests/test_report.py`, `tests/test_web_report.py` (incluida la línea 33), `tests/test_web_public.py:36`

**Interfaces:**
- Consumes: `model_label` y `model_short` (Task 1).
- Produces:
  - `_links(b0_ok: list[dict], labels: list[str]) -> dict[str, str]` en `app/report.py`. Para cada etiqueta da la primera URL `http(s)` de los resultados de B0 (en orden de corrida, luego de resultado) con `is_blocked(url, [label])`. Si no hay ninguna, la etiqueta no entra.
  - `build_report` agrega `"links"`, con las etiquetas de `report["sources"]`.
  - `report_view` agrega `model_label`, `model_short`, `disclaimer_model` (= `model_label`) y `links`, este último resuelto para cada fuente como `report.get("links", {}).get(label) or f"https://{label}"`.
  - Las funciones de frases de `app/web/report.py` que hoy escriben "Claude" ganan `model: str = "Claude"`. El estudio usa el valor por omisión.
  - Macro `domain_link(name, url)` en `_macros.html`: `<a href="{{ url }}" rel="nofollow noopener">{{ domain(name) }}</a>`.

- [ ] **Step 1: Escribir las pruebas que fallan**

```python
# tests/test_report.py
def test_links_take_the_first_http_page_read_in_the_baseline():
    def b0(i, *urls):
        return {**run("B0", "baseline", i, []), "results": [{"url": u, "domain": "g2.com"} for u in urls]}
    runs = [b0(0, "ftp://g2.com/x", "https://www.g2.com/categories/crm"), b0(1, "https://g2.com/y")]
    assert _links(runs, ["g2.com", "nobody.example"]) == {"g2.com": "https://www.g2.com/categories/crm"}

# tests/test_web_report.py
async def test_a_gpt_6_luna_report_names_its_model_and_never_claude_or_openai(store, tmp_path):
    _, token = await _done(store, {**EXP, "model": "gpt-6-luna"})
    main = page.split("<main", 1)[1].split("</main>", 1)[0]
    assert "gpt-6-luna via API · " in main and "Who gpt-6-luna recommends" in main
    assert ("Measures gpt-6-luna through the API with web search. It does not measure consumer AI apps, and a "
            "result for one model says little about another.") in main
    assert "Claude" not in main and "openai" not in page.lower()
async def test_sources_link_to_a_page_read_or_to_the_domain(store, tmp_path):
    # Fuente con página leída: su URL. "nobody.example": href="https://nobody.example".
    # Un reporte guardado sin "links": href="https://<fuente>" en todas.
```

- Los avisos de las líneas 33 de `test_web_report.py` y 36 de `test_web_public.py` cambian al texto nuevo.
- El reporte de Claude dice "Measures Claude Haiku 5.5 through the API with web search. It does not measure consumer AI apps, and a result for one model says little about another."
- Metodología y términos (`test_web_public.py:36`) llevan la versión sin nombre: "Measures Claude Haiku 5.5 and a second model from another AI developer through their APIs with web search. It does not measure consumer AI apps, and a result for one model says little about another."

- [ ] **Step 2: Correr y ver que fallan.** `uv run pytest -q tests/test_report.py tests/test_web_report.py`.

- [ ] **Step 3: Implementar.**
  - **`report.html`:** cada "Claude" pasa a `{{ model_short }}`, y la línea de datos a `{{ model_label }} via API · …`. Las dos `{{ domain(s.source) }}` (líneas 61 y 95) pasan a `{{ domain_link(s.source, links[s.source]) }}`.
  - **`_disclaimers.html`:** con `disclaimer_model` muestra la versión con nombre; sin él, la versión sin nombre.
  - **Estudio:** `app/web/study.py` pasa `disclaimer_model="Claude Haiku 5.5"`, porque sus datos son de Claude (ver la nota al final).

- [ ] **Step 4: Correr toda la suite.** `uv run pytest -q`. Esperado: verde.

- [ ] **Step 5: Commit**

```bash
git add app/report.py app/web/report.py app/web/study.py app/web/templates/report.html app/web/templates/_macros.html app/web/templates/_disclaimers.html tests/test_report.py tests/test_web_report.py tests/test_web_public.py
git commit -m "Reporte: el nombre del modelo probado y cada fuente enlazada a una página que leyó"
```

### Task 6: Texto público, idea sembrada y README

> **Hecho el 14-dic (noche), salvo el README.**
> - **Ya está:** las plantillas públicas, `_disclaimers.html`, `scripts/seed_feedback.py` (ahora renombra la idea vieja) y sus pruebas. Se aplicó el copy del ICP de la opción C ya adaptado a dos modelos, que está en `docs/superpowers/specs/2026-12-14-copy-icp/copy-final.md`, con las decisiones de André: pilotos gratis solo para marcas que Claude ya recomienda, revisión gratis en 3 días hábiles por correo y kicker "For software brands Claude already recommends".
> - **Falta, step 4:** solo el README y `NOT_AFFILIATED` de `tests/test_deploy.py`.
> - **Se publicó antes del motor**, con las líneas de modelos en "Claude hoy, el segundo pronto". Al cerrar el motor, hay que regresarlas a la versión de dos modelos: la tabla está al final de `copy-final.md`.
> - **Task 5:** debe cambiar la constante temporal `REPORT_MODEL` de `app/web/report.py` por el modelo de cada experimento.

**Files:**
- Modify:
  - plantillas `app/web/templates/{landing,why,compare,terms,methodology,base}.html`;
  - `scripts/seed_feedback.py:23` y `README.md`;
  - pruebas `tests/test_web_public.py` (líneas 70, 168, 309 y 1171), `tests/test_study.py:53`, `tests/test_deploy.py` (líneas 28 y 612) y `tests/test_scripts.py:755`.

**Interfaces:** solo texto. El texto del ICP (`copy-sitio.md`) no está en `origin/main`, así que se usan las líneas de la spec, §6, sin cambios.

- [ ] **Step 1: Escribir las pruebas que fallan** en `tests/test_web_public.py`.

```python
SECOND_MODEL_NAMES = ("openai", "chatgpt", "gpt-")
async def test_public_pages_never_name_the_second_model(...):
    for path in ("/", "/why-answershed", "/compare", "/terms", "/privacy", "/methodology", "/study", "/feedback"):
        assert not [w for w in SECOND_MODEL_NAMES if w in (await c.get(path)).text.lower()], path
```

Más aserciones de que cada línea nueva de la spec, §6, aparece:
- la nota de la portada, la respuesta "Which AI do you test?" en la portada y en `/why-answershed`, y el texto de precios;
- `"tests 2 AI models"`;
- en `/why-answershed`, `"You need many AI assistants covered today."` y `"We test two AI models through their APIs. Monitoring tools cover many more."`;
- en `/compare`, la nota `"source testing · 2 AI models"`;
- en términos, la apertura y el cierre;
- en metodología, la apertura, los límites y `"Sources in a report link to the page the model read."`;
- el pie `"Not affiliated with or endorsed by Anthropic or any other AI developer."`.

Ese pie se pone en las constantes `NOT_AFFILIATED` de las tres pruebas. En `SEEDED_IDEAS`, la primera idea queda así: `"Test a second AI model": ("Run the same experiment on a second model from another AI developer.", "in_progress")`.

- [ ] **Step 2: Correr y ver que fallan.** `uv run pytest -q tests/test_web_public.py tests/test_study.py tests/test_deploy.py tests/test_scripts.py`.

- [ ] **Step 3: Cambiar las plantillas** con las líneas exactas de la spec, §6:
  - **Portada:** línea 132 (nota de la tabla), 150 (texto de precios), 169 (nota bajo los precios) y 179 (pregunta "Which AI do you test?").
  - **`why.html`:** líneas 48, 149 y 150.
  - **`compare.html`:** en la línea 41, `"#1|Claude"` pasa a `"#2|via API"`; en la 129, la nota.
  - **`terms.html`:** líneas 7 y 30.
  - **`base.html`:** línea 38.
  - **`methodology.html`:**
    - La apertura, los límites y la línea de enlaces, como dice la spec.
    - Regla para el resto: donde se describe el método, "Claude" pasa a "the model". Donde una frase da un resultado medido con Claude, se queda "Claude": "in a test with Claude on 13 December 2026…", "in our validation with Claude on 13 December 2026…".
    - El párrafo de la línea 29 termina con "every arm with web search sends a block list, for every model we test.".
    - Después de la línea 31 va una línea nueva: "Retrieved means every page the model's search returned or opened, cited or not. Models read different numbers of pages per answer, so retrieval counts are not comparable across models."
  - **Lo que no cambia:** el ejemplo de CRM (portada, líneas 53, 55 y 92; `why.html`, líneas 81 y 102) y el estudio.

- [ ] **Step 4: Cambiar la idea sembrada y el README.**
  - **`scripts/seed_feedback.py:23`:** la tupla de arriba.
  - **README, cambios:**
    - **Línea 3 y resumen en español (341–345):** mide dos modelos por API con búsqueda web: Claude Haiku 5.5 (Anthropic Messages API) y gpt-6-luna (OpenAI Responses API).
    - **Línea 5:** el pie nuevo.
    - **Líneas 55 y 67–68:** `OPENAI_API_KEY` para correr gpt-6-luna; el texto de la casilla nuevo.
    - **Línea 75:** la petición de gpt-6-luna (`web_search` con `filters.blocked_domains`, `reasoning.effort` low, `max_output_tokens` 4096). La extracción siempre va en Claude.
    - **Línea 76:**
      - la frase exacta de los topes queda así: "Three caps in USD: `MAX_DAILY_USD=100` for what this installation's experiments spent since 00:00 UTC, `MAX_EXPERIMENT_USD=40` for each Claude experiment and `MAX_EXPERIMENT_USD_OPENAI=55` for each gpt-6-luna experiment";
      - `tests/test_deploy.py:612` busca la parte `"`MAX_DAILY_USD=100` for what this installation's experiments spent since 00:00 UTC"`.
    - **Línea 78:** también un límite de gasto en el proyecto de OpenAI.
    - **Línea 93:** "Claude or OpenAI API, in live mode".
    - **Línea 126:** `MAX_DAILY_USD=100`.
    - **Línea 209:** `OPENAI_API_KEY: ""` también.
    - **Fila "10. APIs" (308):** suma la Responses API con `web_search` y `filters.blocked_domains`, en `app/engine.py`.
    - **Límites (319) y avisos (327):** el texto nuevo.
    - Los ajustes nuevos van donde el README lista los de `.env`.
  - **El README no lleva:** "ChatGPT" ni ninguna palabra de `FORBIDDEN`.

- [ ] **Step 5: Correr toda la suite.** `uv run pytest -q`. Esperado: verde.

- [ ] **Step 6: Commit**

```bash
git add app/web/templates/landing.html app/web/templates/why.html app/web/templates/compare.html app/web/templates/terms.html app/web/templates/methodology.html app/web/templates/base.html scripts/seed_feedback.py README.md tests/test_web_public.py tests/test_study.py tests/test_deploy.py tests/test_scripts.py
git commit -m "Sitio: dos modelos probados sin nombrar al segundo; idea del tablero y README al día"
```

### Task 7: Revisión final y PR

- [ ] **Step 1: Suite completa.** `uv run pytest -q`. Esperado: todo en verde y sin pruebas saltadas por falta de base.
- [ ] **Step 2: Revisar los nombres.** Cada comando debe dar cero líneas:
  - `git grep -n -i -E "openai|chatgpt|gpt-" -- app/web/templates app/web/static`
  - `git grep -n -i perplexity -- app README.md`
  - `git grep -n "/Users/" -- . ':!uv.lock'`
- [ ] **Step 3: Push y PR.**
  - `git push -u origin segundo-motor` y `gh pr create --base main --title "Segundo motor: gpt-6-luna" --body-file - <<'EOF'`, con un cuerpo en español, sin trailers y sin `@` sueltas.
  - El cuerpo dice qué entra, que no se gastó nada y qué hace André después de unirlo:
    1. En `/admin/feedback`, editar la idea "Test ChatGPT too": el título pasa a "Test a second AI model" y la descripción a la nueva. La idea sembrada nombra a OpenAI y a ChatGPT en el tablero público.
    2. Si el `.env` del servidor define `MAX_DAILY_USD`, ponerlo en 100.
    3. Poner `OPENAI_API_KEY` en el `.env` del servidor solo cuando decida correr gpt-6-luna en vivo.

## Notas de quien escribió el plan

- **Avisos del estudio:** el estudio público lleva el aviso con nombre ("Measures Claude Haiku 5.5…"), no la versión sin nombre que la spec, §6, pone en metodología, términos y estudio. Sus datos son solo de Claude, y la misma spec dice que el estudio "sigue diciendo Claude". Es mi decisión.
- **Idea del tablero:** "Test ChatGPT too / Run the same experiment on OpenAI's model." no estaba en la spec. Se agregó porque contradice la decisión 2 de André.
