"""Pipeline de un experimento: línea base, elección de marca, intervenciones y reporte.

`run_experiment` se puede llamar otra vez después de una caída, una pausa por gasto o un reinicio:
nunca repite ni vuelve a pagar una corrida terminada, ni agrega brazos al reanudar. Las corridas que
estaban en vuelo cuando el worker se detuvo se corren, y se pagan, otra vez. No toma el candado del
experimento (lo toma el worker).
"""
from __future__ import annotations

import asyncio
import logging
import dataclasses
import random
from datetime import datetime, timezone

from app.arms import baseline_arms, intervention_arms
from app.domains import normalize_source, read_pool_file
from app.engine import ReplayMiss, RunRequest
from app.extract import AliasMap
from app.pricing import COST_RUN_SEARCH
from app.report import build_report, leader_brand
from app.store import is_cancelled

log = logging.getLogger(__name__)

BASELINE_KINDS = ("baseline", "no_search")
INTERVENTION_KINDS = ("source", "dose", "placebo", "placebo_dose")
MAX_FAILED_SHARE = 0.2

OK, PAUSED, ERROR = "ok", "paused_budget", "error"


class _Budget:
    """Gasto local de una fase. Cada corrida reserva `COST_RUN_SEARCH` antes de lanzarse."""

    def __init__(self, today: float, experiment: float, max_daily: float, max_experiment: float):
        self.today, self.experiment = today, experiment
        self.max_daily, self.max_experiment = max_daily, max_experiment
        self.paused = False  # un tope de gasto cortó la fase
        self.stopped = False  # no se pudo registrar una falla: no se lanza nada más

    def try_reserve(self) -> bool:
        """Sin `await`: la revisión y la reserva son atómicas entre tareas."""
        if self.paused or self.stopped:
            return False
        if (self.today + COST_RUN_SEARCH > self.max_daily
                or self.experiment + COST_RUN_SEARCH > self.max_experiment):
            self.paused = True
            return False
        self.today += COST_RUN_SEARCH
        self.experiment += COST_RUN_SEARCH
        return True

    def settle(self, actual: float) -> None:
        """Cambia la reserva por el costo real."""
        self.today += actual - COST_RUN_SEARCH
        self.experiment += actual - COST_RUN_SEARCH


def _midnight_utc() -> datetime:
    return datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)


async def _fail(store, budget: _Budget, key: str, error: str, cost: float) -> None:
    """Registra la falla de una corrida. Si ni eso se puede, detiene las corridas nuevas y propaga."""
    try:
        await store.fail_run(key, error, cost)
    except Exception:
        budget.stopped = True
        raise


async def _run_one(run: dict, *, query: str, country: str | None, store, engine, extractor, limiter,
                   budget: _Budget, charges: bool) -> None:
    key = run["key"]
    actual = 0.0  # lo ya pagado por esta corrida; reemplaza a la reserva al terminar
    try:
        await limiter.acquire()
        try:
            result = await engine.run(RunRequest(query, run["code"], run["idx"], tuple(run["blocked"]), run["search"],
                                                 country))
        except ReplayMiss:
            await _fail(store, budget, key, "not in replay recording", 0.0)
            return
        except Exception as e:  # una falla no cancela a las demás; CancelledError sí se propaga
            actual = (getattr(e, "partial_cost_usd", 0.0) or 0.0) if charges else 0.0
            await _fail(store, budget, key, f"{type(e).__name__}: {e}"[:300], actual)
            return

        if not charges:  # repetir una grabación es gratis: no se guarda el costo grabado
            result = dataclasses.replace(result, cost_usd=0.0)
        actual = result.cost_usd  # el motor ya cobró, pase lo que pase después
        try:
            brands, extract_cost = result.brands, 0.0
            if brands is None:
                labels, extract_cost = await extractor.extract(query, result.text)
                extract_cost = extract_cost if charges else 0.0
                actual += extract_cost
                brands = [b.to_json() for b in labels]
            await store.finish_run(key, result, brands, extract_cost)
        except Exception as e:
            await _fail(store, budget, key, f"{type(e).__name__}: {e}"[:300], actual)
    finally:
        if charges:
            budget.settle(actual)


async def _pass(exp_id: int, salt: str, kinds: tuple[str, ...], *, exp: dict, store, engine, extractor, limiter,
                settings, budget: _Budget, charges: bool) -> None:
    """Una pasada sobre las corridas pendientes de `kinds` (en orden barajado y con concurrencia acotada)."""
    pending = await store.pending_runs(exp_id, kinds)
    random.Random(f"{exp_id}:{salt}").shuffle(pending)
    sem = asyncio.Semaphore(settings.max_concurrency)

    async def task(run: dict) -> None:
        async with sem:
            if budget.stopped or (charges and not budget.try_reserve()):
                return
            await _run_one(run, query=exp["query"], country=exp.get("search_country"), store=store, engine=engine,
                           extractor=extractor, limiter=limiter, budget=budget, charges=charges)

    outcomes = await asyncio.gather(*(task(r) for r in pending), return_exceptions=True)
    failures = [o for o in outcomes if isinstance(o, BaseException)]
    if failures:
        raise failures[0]


async def _run_phase(exp_id: int, phase: str, kinds: tuple[str, ...], *, exp: dict, store, engine, extractor,
                     limiter, settings) -> str:
    """Una pasada y un solo reintento de lo que falló. Devuelve ok, paused_budget o error."""
    charges = getattr(engine, "charges", True)
    budget = _Budget(await store.spent_since(_midnight_utc()), await store.spent_experiment(exp_id),
                     settings.max_daily_usd, settings.max_experiment_usd)
    for salt in (phase, f"{phase}:retry"):
        await _pass(exp_id, salt, kinds, exp=exp, store=store, engine=engine, extractor=extractor,
                    limiter=limiter, settings=settings, budget=budget, charges=charges)
        # Lo canceló el admin a media pasada (R51): no se lanza nada más ni se pisa su mensaje.
        if is_cancelled(await store.get_experiment(exp_id)):
            return ERROR
        if budget.paused:
            await store.set_status(exp_id, "paused_budget")
            return PAUSED

    runs = [r for r in await store.runs(exp_id) if r["kind"] in kinds]
    n, m = len(runs), sum(1 for r in runs if r["status"] == "error")
    if m > MAX_FAILED_SHARE * n:
        await store.set_status(exp_id, "error", error=f"{m} of {n} failed runs in {phase}")
        return ERROR
    return OK


def _reserve(settings) -> list[str]:
    """La reserva de placebos (`DOMAIN_POOL_PATH`, data/domain_pool.txt): ninguna si el archivo no está."""
    try:
        return read_pool_file(settings.domain_pool_path)
    except OSError:
        return []


def _b0_domains(runs: list[dict]) -> list[set[str]]:
    return [{x["domain"] for x in r["results"] or []} for r in runs if r["code"] == "B0" and r["status"] == "ok"]


async def run_experiment(exp_id: int, *, store, engine, extractor, limiter, settings) -> str:
    """Lleva un experimento hasta `done`, `error` o `paused_budget`. Se puede reanudar llamándolo otra vez."""
    exp = await store.get_experiment(exp_id)
    if exp is None:
        raise ValueError(f"experiment {exp_id} not found")
    if exp["status"] == "done":
        return "done"
    deps = dict(store=store, engine=engine, extractor=extractor, limiter=limiter, settings=settings)
    # Cada fase empieza escribiendo "running". set_status no pisa un cancel del admin: si no aplicó, el admin lo
    # canceló (a media pasada o entre fases) y la fase no corre.

    # 1. Línea base: B0 y SB.
    if not await store.set_status(exp_id, "running", phase="baseline"):
        return ERROR
    if (await store.progress(exp_id))["planned"] == 0:  # al reanudar no se agregan corridas aunque cambie N_B0
        await store.ensure_arms(exp_id, baseline_arms(settings.n_b0, settings.n_sb))
    outcome = await _run_phase(exp_id, "baseline", BASELINE_KINDS, exp=exp, **deps)
    if outcome != OK:
        return outcome

    # 2. Modo estudio: la marca es la más recomendada en B0.
    if exp["brand"] is None:
        b0_ok = [r for r in await store.runs(exp_id) if r["code"] == "B0" and r["status"] == "ok"]
        leader = leader_brand(b0_ok, AliasMap.for_experiment(None, [], exp["competitors"] or []))
        if leader is None:
            await store.set_status(exp_id, "error", error="no brands recommended in baseline")
            return ERROR
        await store.set_brand(exp_id, leader)
        exp = await store.get_experiment(exp_id)

    # 3. Intervenciones. Los brazos se calculan una sola vez: el pool crece y cambiaría los placebos.
    if not await store.set_status(exp_id, "running", phase="interventions"):
        return ERROR
    runs = await store.runs(exp_id)
    if not any(r["kind"] in INTERVENTION_KINDS for r in runs):
        b0_domains = _b0_domains(runs)
        await store.add_to_pool(set().union(*b0_domains))
        arms, notes = intervention_arms(
            sources=[normalize_source(s) for s in exp["sources"] or []],
            b0_domains=b0_domains, pool=await store.pool(), seed=exp["query"], n_arm=settings.n_arm,
            reserve=_reserve(settings),
        )
        await store.add_notes(exp_id, notes)  # antes que los brazos: una caída entre ambos no pierde notas
        await store.ensure_arms(exp_id, arms)
    outcome = await _run_phase(exp_id, "interventions", INTERVENTION_KINDS, exp=exp, **deps)
    if outcome != OK:
        return outcome

    # 4. Reporte.
    if not await store.set_status(exp_id, "running", phase="report"):
        return ERROR
    exp = await store.get_experiment(exp_id)
    aliases = AliasMap.for_experiment(exp["brand"], exp["brand_aliases"] or [], exp["competitors"] or [])
    report = build_report(exp, await store.runs(exp_id), aliases=aliases)
    await store.save_report(exp_id, report)
    return "done" if await store.set_status(exp_id, "done") else ERROR  # cancelado mientras se armaba el reporte
