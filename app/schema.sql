-- Esquema de Postgres 16. Todo con IF NOT EXISTS: se puede aplicar en cada arranque, y una columna nueva va también
-- en un ALTER TABLE ... ADD COLUMN IF NOT EXISTS, para que una base que ya existe la reciba al arrancar (R93).

CREATE TABLE IF NOT EXISTS experiment (
    id            BIGSERIAL PRIMARY KEY,
    public_token  TEXT UNIQUE NOT NULL,
    query         TEXT NOT NULL,
    brand         TEXT,                                  -- NULL = modo estudio
    brand_aliases JSONB NOT NULL DEFAULT '[]'::jsonb,
    competitors   JSONB NOT NULL DEFAULT '[]'::jsonb,
    sources       JSONB NOT NULL DEFAULT '[]'::jsonb,
    notes         JSONB NOT NULL DEFAULT '[]'::jsonb,
    status        TEXT NOT NULL DEFAULT 'queued'
                  CHECK (status IN ('queued', 'running', 'done', 'error', 'paused_budget')),
    phase         TEXT,
    engine_mode   TEXT NOT NULL,
    model         TEXT NOT NULL,
    tool_version  TEXT NOT NULL,
    est_cost_usd  NUMERIC(10, 4),
    is_public     BOOLEAN NOT NULL DEFAULT FALSE,
    public_study  BOOLEAN NOT NULL DEFAULT FALSE,             -- lo creó scripts/create_study.py (R90)
    search_country TEXT,                                      -- user_location (app/countries.py); NULL = no se fijó
    report        JSONB,
    error         TEXT,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at   TIMESTAMPTZ
);
ALTER TABLE experiment ADD COLUMN IF NOT EXISTS public_study BOOLEAN NOT NULL DEFAULT FALSE;
-- Sin DEFAULT ni relleno: los experimentos de antes corrieron sin user_location y se quedan en NULL ("not set").
ALTER TABLE experiment ADD COLUMN IF NOT EXISTS search_country TEXT;

CREATE TABLE IF NOT EXISTS arm (
    id            BIGSERIAL PRIMARY KEY,
    experiment_id BIGINT NOT NULL REFERENCES experiment (id) ON DELETE CASCADE,
    code          TEXT NOT NULL,
    kind          TEXT NOT NULL,
    blocked       JSONB NOT NULL DEFAULT '[]'::jsonb,
    target        TEXT,
    dose          INT,
    search        BOOLEAN NOT NULL,
    n_planned     INT NOT NULL,
    UNIQUE (experiment_id, code)
);

-- key = "{experiment_id}|{code}|{idx}". cost_usd incluye la extracción y los intentos fallidos.
CREATE TABLE IF NOT EXISTS run (
    key           TEXT PRIMARY KEY,
    experiment_id BIGINT NOT NULL REFERENCES experiment (id) ON DELETE CASCADE,
    arm_id        BIGINT NOT NULL REFERENCES arm (id) ON DELETE CASCADE,
    idx           INT NOT NULL,
    status        TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'ok', 'error')),
    attempts      INT NOT NULL DEFAULT 0,
    text          TEXT,
    results       JSONB,
    cited         JSONB,
    brands        JSONB,
    input_tokens  INT,
    output_tokens INT,
    searches      INT,
    cost_usd      NUMERIC(12, 6) NOT NULL DEFAULT 0,
    stop_reason   TEXT,
    search_errors JSONB NOT NULL DEFAULT '[]'::jsonb,
    error         TEXT,
    finished_at   TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS run_experiment_status_idx ON run (experiment_id, status);
CREATE INDEX IF NOT EXISTS run_finished_at_idx ON run (finished_at);

CREATE TABLE IF NOT EXISTS domain_pool (
    domain     TEXT PRIMARY KEY,
    times_seen INT NOT NULL DEFAULT 1,
    last_seen  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS waitlist (
    id           BIGSERIAL PRIMARY KEY,
    email        TEXT UNIQUE NOT NULL,
    company      TEXT,
    consent_text TEXT NOT NULL,
    consent_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    ip_hash      TEXT
);

-- Tablero de feedback (/feedback). Una idea nueva queda `pending` hasta que el admin la aprueba; los votos se cuentan
-- con COUNT sobre feedback_vote, sin un contador aparte. voter_hash nunca es el token en claro del navegador.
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
