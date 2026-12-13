"""Almacenamiento en Postgres con SQL directo (psycopg 3, sin ORM).

Todos los métodos son `async`. Las filas salen como `dict`; los NUMERIC salen como `float`
(`::float8` en el SQL), nunca como `Decimal`.
"""
from __future__ import annotations

import math
import re
import secrets
from collections.abc import AsyncIterator, Iterable, Sequence
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from app.arms import ArmSpec
from app.engine import RunResult

SCHEMA_PATH = Path(__file__).with_name("schema.sql")

CANCELLED = "Cancelled by admin"  # el `error` que deja el botón Cancel del admin (R51)
CANCELLABLE = ("queued", "running", "paused_budget")  # los estados en los que Cancel aplica

# Tablero de feedback: los estados de una idea (el CHECK de feedback_idea) y los que se ven en /feedback.
IDEA_STATUSES = ("pending", "under_review", "planned", "in_progress", "shipped", "rejected")
PUBLIC_IDEA_STATUSES = ("under_review", "planned", "in_progress", "shipped")
_IDEA_SORTS = {"top": "votes DESC, i.approved_at DESC, i.id DESC", "new": "i.approved_at DESC, i.id DESC"}
_IDEA_COLS = ("i.id, i.title, i.body, i.email, i.status, i.from_team, i.consent_text, i.ip_hash, i.created_at, "
              "i.approved_at")


def _check_idea_status(status: str) -> None:
    """Un estado fuera de IDEA_STATUSES es un error del código, no del visitante: ValueError antes del CHECK."""
    if status not in IDEA_STATUSES:
        raise ValueError(f"unknown idea status {status!r}")


def is_cancelled(exp: dict) -> bool:
    """True si el admin lo canceló: el worker no lo corre y el pipeline se detiene al terminar la pasada."""
    return exp["status"] == "error" and exp.get("error") == CANCELLED

_EXPERIMENT_COLS = """id, public_token, query, brand, brand_aliases, competitors, sources, notes,
    status, phase, engine_mode, model, tool_version, est_cost_usd::float8 AS est_cost_usd,
    is_public, public_study, search_country, report, error, created_at, finished_at"""
# Sin `report` (pesado): la lista no lo necesita.
_EXPERIMENT_LIST_COLS = """id, public_token, query, brand, brand_aliases, competitors, sources, notes,
    status, phase, engine_mode, model, tool_version, est_cost_usd::float8 AS est_cost_usd,
    is_public, public_study, search_country, error, created_at, finished_at"""

_RUN_ORDER = "ORDER BY a.id, r.idx"


def _json_safe(value: Any) -> Any:
    """Cambia NaN, +inf y -inf por None (JSONB de Postgres no los acepta), recursivamente."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {k: _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    return value


def _strip_nul(value: Any) -> Any:
    """Quita el carácter NUL de toda cadena, recursivamente: Postgres lo rechaza en TEXT y en JSONB."""
    if isinstance(value, str):
        return value.replace("\x00", "")
    if isinstance(value, dict):
        return {k: _strip_nul(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_strip_nul(v) for v in value]
    return value


def _jsonb(value: Any) -> Jsonb | None:
    return None if value is None else Jsonb(value)


DUMP_KEYS = ("public_token", "query", "brand", "brand_aliases", "competitors", "sources", "notes", "engine_mode",
             "model", "tool_version", "est_cost_usd", "report", "is_public", "public_study", "created_at",
             "finished_at")
# Opcional en un volcado: uno de antes no la trae y se importa con NULL ("not set"), como corrió.
OPTIONAL_DUMP_KEYS = ("search_country",)
_COUNTRY_CODE = re.compile(r"[A-Z]{2}")


def validate_dump(dump: Any) -> None:
    """Revisa que un volcado de `dump_experiment` esté completo y bien formado. Lanza `ValueError`.

    Solo se exportan experimentos del estudio (`scripts/create_study.py --export`, R90), así que `public_study` debe ser
    true: un volcado de otro experimento no se importa.
    """
    if not isinstance(dump, dict):
        raise ValueError("each dump must be a JSON object")
    for key in DUMP_KEYS:
        if key not in dump:
            raise ValueError(f"dump is missing the key {key!r}")
    for key in ("public_token", "query", "engine_mode", "model", "tool_version", "created_at"):
        if not isinstance(dump[key], str) or not dump[key]:
            raise ValueError(f"dump key {key!r} must be a non-empty string")
    for key in ("brand_aliases", "competitors", "sources", "notes"):
        if not isinstance(dump[key], list):
            raise ValueError(f"dump key {key!r} must be a list")
    if not isinstance(dump["report"], dict):
        raise ValueError("dump key 'report' must be an object")
    if not isinstance(dump["is_public"], bool):
        raise ValueError("dump key 'is_public' must be true or false")
    if dump["public_study"] is not True:
        raise ValueError("dump key 'public_study' must be true: only study experiments are exported")
    for key in ("created_at", "finished_at"):
        if dump[key] is not None:
            try:
                datetime.fromisoformat(dump[key])
            except (TypeError, ValueError):
                raise ValueError(f"dump key {key!r} is not an ISO date") from None
    country = dump.get("search_country")
    if country is not None and not (isinstance(country, str) and _COUNTRY_CODE.fullmatch(country)):
        raise ValueError("dump key 'search_country' must be null or a two-letter country code")


SCHEMA_LOCK_KEYS = (7301, 1)  # dos int4 para pg_advisory_xact_lock(int4, int4)


class Store:
    def __init__(self, pool: AsyncConnectionPool, dsn: str) -> None:
        self._pool = pool
        self.dsn = dsn

    # --- Conexión y esquema ---

    @classmethod
    async def open(cls, dsn: str) -> Store:
        pool = AsyncConnectionPool(dsn, open=False, min_size=1, max_size=10, kwargs={"row_factory": dict_row})
        await pool.open()
        return cls(pool, dsn)

    async def close(self) -> None:
        await self._pool.close()

    async def apply_schema(self) -> None:
        sql = SCHEMA_PATH.read_text(encoding="utf-8")
        async with self._pool.connection() as conn:
            # Una transacción con candado: web y worker pueden aplicar el esquema a la vez en el primer arranque
            # (IF NOT EXISTS no es seguro ante carreras). La forma de dos int4 vive en otro espacio que try_lock(id).
            async with conn.transaction():
                await conn.execute("SELECT pg_advisory_xact_lock(%s, %s)", (SCHEMA_LOCK_KEYS[0], SCHEMA_LOCK_KEYS[1]))
                await conn.execute(sql)  # type: ignore[arg-type]

    async def _fetchall(self, sql: str, params: Sequence[Any] | None = None) -> list[dict]:
        async with self._pool.connection() as conn:
            cur = await conn.execute(sql, params)  # type: ignore[arg-type]
            return await cur.fetchall()

    async def _fetchone(self, sql: str, params: Sequence[Any] | None = None) -> dict | None:
        async with self._pool.connection() as conn:
            cur = await conn.execute(sql, params)  # type: ignore[arg-type]
            return await cur.fetchone()

    async def _execute(self, sql: str, params: Sequence[Any] | None = None) -> None:
        async with self._pool.connection() as conn:
            await conn.execute(sql, params)  # type: ignore[arg-type]

    # --- Experimentos ---

    async def create_experiment(
        self, *, query: str, brand: str | None, brand_aliases: list[str] | None,
        competitors: list[str] | None, sources: list[str] | None, engine_mode: str, model: str,
        tool_version: str, est_cost_usd: float | None, public_study: bool = False,
        search_country: str | None = None,
    ) -> tuple[int, str]:
        """`public_study` solo lo pone `scripts/create_study.py`: sin él, el experimento nunca sale en el estudio
        público (R90). `search_country` llega ya validado (`app.countries`); None = sin user_location."""
        token = secrets.token_urlsafe(16)
        row = await self._fetchone(
            """INSERT INTO experiment (public_token, query, brand, brand_aliases, competitors, sources,
                                       engine_mode, model, tool_version, est_cost_usd, public_study, search_country)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
            (token, query, brand, Jsonb(brand_aliases or []), Jsonb(competitors or []),
             Jsonb(sources or []), engine_mode, model, tool_version, est_cost_usd, public_study, search_country),
        )
        assert row is not None
        return row["id"], token

    async def get_experiment(self, id: int) -> dict | None:
        return await self._fetchone(f"SELECT {_EXPERIMENT_COLS} FROM experiment WHERE id = %s", (id,))

    async def get_experiment_by_token(self, token: str) -> dict | None:
        return await self._fetchone(f"SELECT {_EXPERIMENT_COLS} FROM experiment WHERE public_token = %s", (token,))

    async def list_experiments(self, limit: int = 50) -> list[dict]:
        return await self._fetchall(
            f"SELECT {_EXPERIMENT_LIST_COLS} FROM experiment ORDER BY id DESC LIMIT %s", (limit,))

    async def resumable_experiment_ids(self) -> list[int]:
        rows = await self._fetchall("SELECT id FROM experiment WHERE status IN ('queued', 'running') ORDER BY id")
        return [r["id"] for r in rows]

    async def set_status(self, id: int, status: str, *, phase: str | None = None, error: str | None = None) -> bool:
        """Con `phase` o `error` en None conserva el valor actual. `done` y `error` fijan finished_at.

        No toca un experimento cancelado por el admin (solo `requeue` quita un cancel). True si lo cambió.
        """
        row = await self._fetchone(
            """UPDATE experiment
               SET status = %(status)s::text,
                   phase = COALESCE(%(phase)s::text, phase),
                   error = COALESCE(%(error)s::text, error),
                   finished_at = CASE WHEN %(status)s::text IN ('done', 'error') THEN now() ELSE finished_at END
               WHERE id = %(id)s AND NOT (status = 'error' AND error IS NOT DISTINCT FROM %(cancelled)s)
               RETURNING id""",
            {"id": id, "status": status, "phase": phase, "error": error, "cancelled": CANCELLED},
        )
        return row is not None

    async def cancel(self, id: int) -> bool:
        """El Cancel del admin, en un solo UPDATE condicional: solo si aún puede correr (CANCELLABLE). Un
        experimento que acaba de terminar (done) o que ya paró no cambia. True si lo canceló."""
        row = await self._fetchone(
            """UPDATE experiment SET status = 'error', error = %s, finished_at = now()
               WHERE id = %s AND status = ANY(%s) RETURNING id""",
            (CANCELLED, id, list(CANCELLABLE)),
        )
        return row is not None

    async def requeue(self, id: int) -> None:
        """Lo deja `queued` para reanudarlo (Resume): borra `error` y `finished_at` (set_status no puede, por el
        COALESCE) y conserva la fase. Es lo único que quita un cancel del admin.

        Sus corridas fallidas vuelven a `pending` con 0 intentos, así que se reintentan (hasta dos veces más): con
        2 intentos `pending_runs` ya no las tomaría y la fase volvería al mismo error. Conservan su costo, porque
        `finish_run` y `fail_run` le suman.
        """
        async with self._pool.connection() as conn:
            async with conn.transaction():
                await conn.execute(
                    "UPDATE experiment SET status = 'queued', error = NULL, finished_at = NULL WHERE id = %s", (id,))
                await conn.execute(
                    """UPDATE run SET status = 'pending', attempts = 0, error = NULL
                       WHERE experiment_id = %s AND status = 'error'""", (id,))

    async def set_brand(self, id: int, brand: str | None) -> None:
        await self._execute("UPDATE experiment SET brand = %s WHERE id = %s", (brand, id))

    async def add_notes(self, id: int, notes: Iterable[str]) -> None:
        """Agrega solo las notas que aún no están, en orden (idempotente al reanudar)."""
        async with self._pool.connection() as conn:
            async with conn.transaction():
                cur = await conn.execute("SELECT notes FROM experiment WHERE id = %s FOR UPDATE", (id,))
                row = await cur.fetchone()
                if row is None:
                    return
                current: list[str] = list(row["notes"])
                for note in notes:
                    if note not in current:
                        current.append(note)
                await conn.execute("UPDATE experiment SET notes = %s WHERE id = %s", (Jsonb(current), id))

    # --- Brazos y corridas ---

    async def ensure_arms(self, id: int, specs: Sequence[ArmSpec]) -> None:
        """Inserta brazos y sus corridas pendientes; repetirlo no cambia nada."""
        async with self._pool.connection() as conn:
            async with conn.transaction():
                for spec in specs:
                    await conn.execute(
                        """INSERT INTO arm (experiment_id, code, kind, blocked, target, dose, search, n_planned)
                           VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                           ON CONFLICT (experiment_id, code) DO NOTHING""",
                        (id, spec.code, spec.kind, Jsonb(list(spec.blocked)), spec.target, spec.dose,
                         spec.search, spec.n),
                    )
                    cur = await conn.execute(
                        "SELECT id FROM arm WHERE experiment_id = %s AND code = %s", (id, spec.code))
                    arm = await cur.fetchone()
                    assert arm is not None
                    async with conn.cursor() as c:
                        await c.executemany(
                            """INSERT INTO run (key, experiment_id, arm_id, idx) VALUES (%s, %s, %s, %s)
                               ON CONFLICT (key) DO NOTHING""",
                            [(f"{id}|{spec.code}|{i}", id, arm["id"], i) for i in range(spec.n)],
                        )

    async def arm_specs(self, id: int) -> list[ArmSpec]:
        """Los brazos del experimento como `ArmSpec`, en el orden en que se crearon."""
        rows = await self._fetchall(
            """SELECT code, kind, blocked, target, dose, search, n_planned FROM arm
               WHERE experiment_id = %s ORDER BY id""",
            (id,),
        )
        return [ArmSpec(r["code"], r["kind"], tuple(r["blocked"]), r["target"], r["dose"], r["search"],
                        r["n_planned"]) for r in rows]

    async def pending_runs(self, id: int, kinds: Iterable[str], max_attempts: int = 2) -> list[dict]:
        return await self._fetchall(
            f"""SELECT r.key, r.idx, a.code, a.kind, a.blocked, a.search
                FROM run r JOIN arm a ON a.id = r.arm_id
                WHERE r.experiment_id = %s AND a.kind = ANY(%s)
                  AND (r.status = 'pending' OR (r.status = 'error' AND r.attempts < %s))
                {_RUN_ORDER}""",
            (id, list(kinds), max_attempts),
        )

    async def finish_run(self, key: str, result: RunResult, brands: list[dict] | None, extract_cost: float) -> None:
        """Marca la corrida ok. SUMA result.cost_usd + extract_cost al costo ya acumulado."""
        await self._execute(
            """UPDATE run SET status = 'ok', error = NULL, finished_at = now(),
                   text = %s, results = %s, cited = %s, brands = %s, search_errors = %s, stop_reason = %s,
                   input_tokens = %s, output_tokens = %s, searches = %s,
                   cost_usd = cost_usd + %s
               WHERE key = %s""",
            (_strip_nul(result.text), Jsonb(_strip_nul(result.results)), Jsonb(_strip_nul(result.cited)),
             _jsonb(_strip_nul(brands)), Jsonb(_strip_nul(result.search_errors)), result.stop_reason,
             result.usage.input_tokens,
             result.usage.output_tokens, result.usage.searches, result.cost_usd + extract_cost, key),
        )

    async def fail_run(self, key: str, error: str, cost_usd: float = 0.0) -> None:
        """Marca la corrida en error, cuenta el intento y SUMA el costo parcial ya pagado."""
        await self._execute(
            """UPDATE run SET status = 'error', error = %s, attempts = attempts + 1,
                   cost_usd = cost_usd + %s, finished_at = now()
               WHERE key = %s""",
            (_strip_nul(error), cost_usd, key),
        )

    async def runs(self, id: int) -> list[dict]:
        return await self._fetchall(
            f"""SELECT r.key, r.idx, r.status, a.code, a.kind, a.target, a.dose, a.blocked, a.search,
                       r.text, r.results, r.cited, r.brands, r.searches, r.stop_reason,
                       r.cost_usd::float8 AS cost_usd, r.error
                FROM run r JOIN arm a ON a.id = r.arm_id
                WHERE r.experiment_id = %s
                {_RUN_ORDER}""",
            (id,),
        )

    async def export_runs(self, id: int) -> list[dict]:
        """Corridas `ok` con todo lo necesario para grabar una repetición (`RunResult`)."""
        return await self._fetchall(
            f"""SELECT a.code, r.idx, r.text, r.results, r.cited, r.brands, r.input_tokens, r.output_tokens,
                       r.searches, r.cost_usd::float8 AS cost_usd, r.stop_reason, r.search_errors
                FROM run r JOIN arm a ON a.id = r.arm_id
                WHERE r.experiment_id = %s AND r.status = 'ok'
                {_RUN_ORDER}""",
            (id,),
        )

    async def progress(self, id: int) -> dict:
        row = await self._fetchone(
            """SELECT
                 (SELECT COALESCE(SUM(n_planned), 0) FROM arm WHERE experiment_id = %(id)s)::int AS planned,
                 COUNT(*) FILTER (WHERE status = 'ok')::int AS ok,
                 COUNT(*) FILTER (WHERE status = 'error')::int AS error,
                 COALESCE(SUM(cost_usd), 0)::float8 AS cost_usd
               FROM run WHERE experiment_id = %(id)s""",
            {"id": id},
        )
        assert row is not None
        return row

    # --- Gasto ---

    async def spent_since(self, dt: datetime) -> float:
        row = await self._fetchone(
            "SELECT COALESCE(SUM(cost_usd), 0)::float8 AS spent FROM run WHERE finished_at >= %s", (dt,))
        assert row is not None
        return row["spent"]

    async def spent_experiment(self, id: int) -> float:
        row = await self._fetchone(
            "SELECT COALESCE(SUM(cost_usd), 0)::float8 AS spent FROM run WHERE experiment_id = %s", (id,))
        assert row is not None
        return row["spent"]

    # --- Pila de dominios ---

    async def add_to_pool(self, domains: Iterable[str]) -> None:
        unique = sorted({d for d in domains if d})
        if not unique:
            return
        async with self._pool.connection() as conn:
            async with conn.cursor() as cur:
                await cur.executemany(
                    """INSERT INTO domain_pool (domain) VALUES (%s)
                       ON CONFLICT (domain) DO UPDATE
                       SET times_seen = domain_pool.times_seen + 1, last_seen = now()""",
                    [(d,) for d in unique],
                )

    async def pool(self) -> list[str]:
        rows = await self._fetchall("SELECT domain FROM domain_pool ORDER BY domain")
        return [r["domain"] for r in rows]

    # --- Reportes ---

    async def save_report(self, id: int, report: dict) -> None:
        await self._execute("UPDATE experiment SET report = %s WHERE id = %s", (Jsonb(_json_safe(report)), id))

    async def set_public(self, id: int, public: bool) -> None:
        await self._execute("UPDATE experiment SET is_public = %s WHERE id = %s", (public, id))

    async def dump_experiment(self, id: int) -> dict:
        """Volcado JSON de un experimento terminado con reporte, para llevarlo a otra máquina."""
        e = await self.get_experiment(id)
        if e is None:
            raise ValueError(f"experiment {id} not found")
        if e["status"] != "done":
            raise ValueError(f"experiment {id} is not done (status {e['status']!r})")
        if e["report"] is None:
            raise ValueError(f"experiment {id} has no report")
        dump = {k: e[k] for k in DUMP_KEYS + OPTIONAL_DUMP_KEYS}
        for k in ("created_at", "finished_at"):
            dump[k] = e[k].isoformat() if e[k] is not None else None
        return dump

    async def import_experiment(self, dump: dict) -> bool:
        """Inserta un experimento `done` desde un volcado, con el MISMO public_token. True si se insertó."""
        validate_dump(dump)
        row = await self._fetchone(
            """INSERT INTO experiment (public_token, query, brand, brand_aliases, competitors, sources, notes,
                                       status, phase, engine_mode, model, tool_version, est_cost_usd, is_public,
                                       public_study, search_country, report, created_at, finished_at)
               VALUES (%s, %s, %s, %s, %s, %s, %s, 'done', 'report', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
               ON CONFLICT (public_token) DO NOTHING RETURNING id""",
            (dump["public_token"], dump["query"], dump["brand"], Jsonb(dump["brand_aliases"]),
             Jsonb(dump["competitors"]), Jsonb(dump["sources"]), Jsonb(dump["notes"]), dump["engine_mode"],
             dump["model"], dump["tool_version"], dump["est_cost_usd"], dump["is_public"], dump["public_study"],
             dump.get("search_country"), Jsonb(_json_safe(dump["report"])), datetime.fromisoformat(dump["created_at"]),
             datetime.fromisoformat(dump["finished_at"]) if dump["finished_at"] else None),
        )
        return row is not None

    async def public_experiments(self) -> list[dict]:
        return await self._fetchall(
            """SELECT id, public_token, query, brand, finished_at FROM experiment
               WHERE status = 'done' AND is_public ORDER BY finished_at DESC""")

    async def public_reports(self) -> list[dict]:
        """Los experimentos listados en el estudio (`/study`), con su reporte: terminados, públicos y con reporte, del
        más reciente al más viejo; uno importado sin fecha de fin va al final. `/study` muestra solo los que cumplen
        `app.study.is_publishable`, así que lleva `public_study`."""
        return await self._fetchall(
            """SELECT public_token, query, brand, finished_at, report, public_study FROM experiment
               WHERE status = 'done' AND is_public AND report IS NOT NULL
               ORDER BY finished_at DESC NULLS LAST, id DESC""")

    # --- Lista de espera ---

    async def add_waitlist(self, *, email: str, company: str | None, consent_text: str, ip_hash: str | None) -> bool:
        row = await self._fetchone(
            """INSERT INTO waitlist (email, company, consent_text, ip_hash) VALUES (%s, %s, %s, %s)
               ON CONFLICT (email) DO NOTHING RETURNING id""",
            (email.strip().lower(), company, consent_text, ip_hash),
        )
        return row is not None

    # --- Tablero de feedback ---

    async def add_idea(
        self, *, title: str, body: str, email: str | None, consent_text: str | None, ip_hash: str | None,
        from_team: bool = False, status: str = "pending",
    ) -> int:
        """Guarda una idea y devuelve su id. Una idea con estado público (las del equipo) queda aprobada desde ya:
        `approved_at = now()`. Las del formulario llegan `pending` y no se ven hasta que el admin las aprueba."""
        _check_idea_status(status)
        row = await self._fetchone(
            """INSERT INTO feedback_idea (title, body, email, status, from_team, consent_text, ip_hash, approved_at)
               VALUES (%s, %s, %s, %s, %s, %s, %s, CASE WHEN %s THEN now() END) RETURNING id""",
            (title, body, email, status, from_team, consent_text, ip_hash, status in PUBLIC_IDEA_STATUSES),
        )
        assert row is not None
        return row["id"]

    async def public_ideas(self, *, sort: str = "top", status: str | None = None) -> list[dict]:
        """Las ideas de /feedback, solo en estados públicos y sin correo. `top`: más votos primero y, si empatan, la
        aprobada más reciente; `new`: la aprobada más reciente primero. `status` filtra, pero nunca deja ver una idea
        pendiente ni rechazada."""
        order = _IDEA_SORTS.get(sort)
        if order is None:
            raise ValueError(f"unknown sort {sort!r}")
        return await self._fetchall(
            f"""SELECT i.id, i.title, i.body, i.status, i.from_team, i.approved_at, COUNT(v.voter_hash) AS votes
                FROM feedback_idea i LEFT JOIN feedback_vote v ON v.idea_id = i.id
                WHERE i.status = ANY(%s) AND (%s::text IS NULL OR i.status = %s::text)
                GROUP BY i.id ORDER BY {order}""",
            (list(PUBLIC_IDEA_STATUSES), status, status),
        )

    async def idea(self, id: int) -> dict | None:
        """Una idea con todas sus columnas (correo incluido: solo para el admin) y `votes`."""
        return await self._fetchone(
            f"""SELECT {_IDEA_COLS}, COUNT(v.voter_hash) AS votes
                FROM feedback_idea i LEFT JOIN feedback_vote v ON v.idea_id = i.id
                WHERE i.id = %s GROUP BY i.id""",
            (id,),
        )

    async def toggle_vote(self, idea_id: int, voter_hash: str) -> tuple[bool, int] | None:
        """El botón de voto es un interruptor: si el votante no había votado la idea, suma su voto; si ya, lo quita.
        Devuelve (votó ahora, votos de la idea), o None si la idea no existe o no es pública.

        Todo en una transacción: la idea se lee con FOR SHARE (no se borra ni cambia de estado a la mitad) y el voto
        se intenta con INSERT ... ON CONFLICT DO NOTHING; si no insertó nada, ya existía y se borra. Dos clics a la
        vez con el mismo votante esperan uno al otro en la llave primaria: quedan 0 o 1 votos, nunca 2 ni un error."""
        async with self._pool.connection() as conn:
            async with conn.transaction():
                cur = await conn.execute(
                    "SELECT 1 FROM feedback_idea WHERE id = %s AND status = ANY(%s) FOR SHARE",
                    (idea_id, list(PUBLIC_IDEA_STATUSES)),
                )
                if await cur.fetchone() is None:
                    return None
                cur = await conn.execute(
                    """INSERT INTO feedback_vote (idea_id, voter_hash) VALUES (%s, %s)
                       ON CONFLICT (idea_id, voter_hash) DO NOTHING RETURNING idea_id""",
                    (idea_id, voter_hash),
                )
                voted = await cur.fetchone() is not None
                if not voted:
                    await conn.execute(
                        "DELETE FROM feedback_vote WHERE idea_id = %s AND voter_hash = %s", (idea_id, voter_hash))
                cur = await conn.execute("SELECT COUNT(*) AS votes FROM feedback_vote WHERE idea_id = %s", (idea_id,))
                row = await cur.fetchone()
                assert row is not None
                return voted, row["votes"]

    async def voted_idea_ids(self, voter_hash: str) -> list[int]:
        """Los ids de las ideas públicas que votó este votante, para marcar "ya votaste" en /feedback."""
        rows = await self._fetchall(
            """SELECT v.idea_id FROM feedback_vote v JOIN feedback_idea i ON i.id = v.idea_id
               WHERE v.voter_hash = %s AND i.status = ANY(%s) ORDER BY v.idea_id""",
            (voter_hash, list(PUBLIC_IDEA_STATUSES)),
        )
        return [r["idea_id"] for r in rows]

    async def pending_ideas(self) -> list[dict]:
        """Las ideas por moderar, de la más vieja a la más nueva, con su correo."""
        return await self._fetchall(
            f"SELECT {_IDEA_COLS} FROM feedback_idea i WHERE i.status = 'pending' ORDER BY i.created_at, i.id")

    async def published_ideas_admin(self) -> list[dict]:
        """Las ideas públicas para el admin, la aprobada más reciente primero, con `votes` y correo. Las rechazadas no
        salen."""
        return await self._fetchall(
            f"""SELECT {_IDEA_COLS}, COUNT(v.voter_hash) AS votes
                FROM feedback_idea i LEFT JOIN feedback_vote v ON v.idea_id = i.id
                WHERE i.status = ANY(%s)
                GROUP BY i.id ORDER BY i.approved_at DESC NULLS LAST, i.id DESC""",
            (list(PUBLIC_IDEA_STATUSES),),
        )

    async def count_pending_ideas(self) -> int:
        row = await self._fetchone("SELECT COUNT(*) AS n FROM feedback_idea WHERE status = 'pending'")
        assert row is not None
        return row["n"]

    async def set_idea_status(self, id: int, status: str) -> bool:
        """Cambia el estado. La primera vez que la idea pasa a un estado público fija `approved_at`; los cambios
        siguientes lo conservan. True si la idea existe."""
        _check_idea_status(status)
        row = await self._fetchone(
            """UPDATE feedback_idea
               SET status = %(status)s::text,
                   approved_at = CASE WHEN approved_at IS NULL AND %(status)s::text = ANY(%(public)s) THEN now()
                                      ELSE approved_at END
               WHERE id = %(id)s RETURNING id""",
            {"id": id, "status": status, "public": list(PUBLIC_IDEA_STATUSES)},
        )
        return row is not None

    async def update_idea(self, id: int, *, title: str, body: str) -> bool:
        """El admin corrige el título o la descripción (por ejemplo, para quitar datos personales). True si existe."""
        row = await self._fetchone(
            "UPDATE feedback_idea SET title = %s, body = %s WHERE id = %s RETURNING id", (title, body, id))
        return row is not None

    async def delete_idea(self, id: int) -> bool:
        """Borra la idea; sus votos se van con ella (ON DELETE CASCADE). True si existía."""
        row = await self._fetchone("DELETE FROM feedback_idea WHERE id = %s RETURNING id", (id,))
        return row is not None

    async def idea_titles(self) -> set[str]:
        """Los títulos de todas las ideas, en cualquier estado: la siembra no repite una que ya existe."""
        rows = await self._fetchall("SELECT title FROM feedback_idea")
        return {r["title"] for r in rows}

    # --- Candado ---

    @asynccontextmanager
    async def try_lock(self, id: int) -> AsyncIterator[bool]:
        """Candado consultivo de Postgres por experimento, en una conexión propia (no del pool)."""
        conn = await psycopg.AsyncConnection.connect(self.dsn, autocommit=True)
        got = False
        try:
            cur = await conn.execute("SELECT pg_try_advisory_lock(%s)", (id,))
            row = await cur.fetchone()
            got = bool(row[0]) if row else False
            yield got
        finally:
            try:
                if got:
                    await conn.execute("SELECT pg_advisory_unlock(%s)", (id,))
            finally:
                await conn.close()
