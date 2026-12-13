import asyncio
import dataclasses

import pytest
from app.arms import CONTROL_BLOCK
from app.config import Settings
from app.engine import ReplayMiss, RunResult
from app.extract import BrandLabel
from app.limiter import NoopLimiter
from app.pipeline import run_experiment
from app.pricing import Usage
from app.store import CANCELLED
pytestmark = pytest.mark.db

class ScriptedEngine:
    """Devuelve marcas ya extraídas: no hace falta extractor."""
    def __init__(self, brands_for, fail_codes=()):
        self.brands_for, self.fail_codes, self.calls = brands_for, set(fail_codes), []
    async def run(self, req):
        self.calls.append((req.arm_code, req.idx))
        if req.arm_code in self.fail_codes:
            raise RuntimeError("boom")
        doms = ["g2.com", "reddit.com", "capterra.com"] if req.arm_code == "B0" else []
        return RunResult(text="t", results=[{"url": f"https://{d}/", "domain": d, "search": 0, "pos": 0, "title": ""} for d in doms],
                         cited=[], usage=Usage(1000, 100, int(req.search)), cost_usd=0.01 if req.search else 0.0005,
                         stop_reason="end_turn",
                         brands=[{"brand": b, "raw": b, "label": "recommended", "rank": i + 1}
                                 for i, b in enumerate(self.brands_for(req.arm_code, req.idx))])

class NeverExtractor:
    async def extract(self, q, t): raise AssertionError("no debe llamarse")

def S(**kw):
    base = dict(n_b0=10, n_sb=4, n_arm=5, max_concurrency=4, max_daily_usd=100.0, max_experiment_usd=100.0)
    return Settings(_env_file=None, **{**base, **kw})

async def _new(store, brand="monday", sources=("g2.com",)):
    eid, _ = await store.create_experiment(query="q", brand=brand, brand_aliases=[], competitors=[],
        sources=list(sources), engine_mode="replay", model="m", tool_version="t", est_cost_usd=1)
    await store.add_to_pool([f"p{i}.com" for i in range(20)])
    return eid

def _brands(code, i):
    return [] if code == "SRC:g2.com" else ["hubspot", "monday"]

async def test_full_experiment_and_resume_is_idempotent(store):
    eid = await _new(store); eng = ScriptedEngine(_brands)
    kw = dict(store=store, engine=eng, extractor=NeverExtractor(), limiter=NoopLimiter(), settings=S())
    assert await run_experiment(eid, **kw) == "done"
    report = (await store.get_experiment(eid))["report"]
    assert {s["source"]: s for s in report["sources"]}["g2.com"]["diff"] == pytest.approx(-1.0)
    n = len(eng.calls)
    assert n == len(set(eng.calls)) == (await store.progress(eid))["ok"]
    assert await run_experiment(eid, **kw) == "done" and len(eng.calls) == n

async def test_baseline_sends_the_control_block_and_placebos_fall_back_to_the_reserve(store, tmp_path):
    # Con el pool vacío (la base local del 13 dic) el experimento salió sin placebos. Ahora salen de la reserva,
    # data/domain_pool.txt, y B0 manda el bloqueo de control como cualquier otro brazo con búsqueda.
    eid, _ = await store.create_experiment(query="q", brand="monday", brand_aliases=[], competitors=[],
        sources=["g2.com"], engine_mode="replay", model="m", tool_version="t", est_cost_usd=1)
    reserve = tmp_path / "domain_pool.txt"
    reserve.write_text("\n".join(f"r{i}.com" for i in range(30)) + "\n", encoding="utf-8")
    kw = dict(store=store, engine=ScriptedEngine(_brands), extractor=NeverExtractor(), limiter=NoopLimiter())
    assert await run_experiment(eid, settings=S(domain_pool_path=str(reserve)), **kw) == "done"
    runs = await store.runs(eid)
    assert {tuple(r["blocked"]) for r in runs if r["code"] == "B0"} == {CONTROL_BLOCK}
    codes = {r["code"] for r in runs}
    assert len([c for c in codes if c.startswith("PL:r")]) == 2 and "P16" in codes
    assert "18 placebo domains came from the reserve list" in (await store.get_experiment(eid))["notes"]


async def test_missing_reserve_file_leaves_the_placebos_short_without_failing(store, tmp_path):
    eid, _ = await store.create_experiment(query="q", brand="monday", brand_aliases=[], competitors=[],
        sources=["g2.com"], engine_mode="replay", model="m", tool_version="t", est_cost_usd=1)
    kw = dict(store=store, engine=ScriptedEngine(_brands), extractor=NeverExtractor(), limiter=NoopLimiter())
    settings = S(domain_pool_path=str(tmp_path / "missing.txt"))
    assert await run_experiment(eid, settings=settings, **kw) == "done"
    e = await store.get_experiment(eid)
    assert "only 0 placebo domains available for PL arms" in e["notes"]
    assert "No placebo arm ran, so the method check can't be done. Don't send this report." in e["report"]["quality"]["alerts"]


async def test_budget_pause_then_resume_without_duplicates(store):
    eid = await _new(store); eng = ScriptedEngine(_brands)
    kw = dict(store=store, engine=eng, extractor=NeverExtractor(), limiter=NoopLimiter())
    assert await run_experiment(eid, settings=S(max_experiment_usd=0.05), **kw) == "paused_budget"
    p = await store.progress(eid)
    assert p["ok"] < p["planned"]
    assert await run_experiment(eid, settings=S(), **kw) == "done"
    assert len(eng.calls) == len(set(eng.calls))

async def test_study_mode_picks_leader(store):
    eid = await _new(store, brand=None, sources=())
    eng = ScriptedEngine(lambda c, i: ["hubspot"] + (["monday"] if i % 2 else []))
    await run_experiment(eid, store=store, engine=eng, extractor=NeverExtractor(), limiter=NoopLimiter(), settings=S())
    e = await store.get_experiment(eid)
    assert e["brand"] == "hubspot" and e["report"]["mode"] == "study"

# R51: si el admin cancela a media fase, la pasada en curso termina y no se lanza nada más. Ni el tope de gasto
# (paused_budget) ni la regla del 20 % pisan el mensaje, y las intervenciones no se crean.
@pytest.mark.parametrize("cap", [100.0, 0.05])
async def test_admin_cancel_stops_the_experiment_when_the_pass_ends(store, cap):
    eid = await _new(store)

    class CancellingEngine(ScriptedEngine):
        async def run(self, req):
            if not self.calls:
                await store.set_status(eid, "error", error=CANCELLED)
            return await super().run(req)

    eng = CancellingEngine(_brands, fail_codes={"SB"})
    kw = dict(store=store, engine=eng, extractor=NeverExtractor(), limiter=NoopLimiter())
    assert await run_experiment(eid, settings=S(max_experiment_usd=cap), **kw) == "error"
    e = await store.get_experiment(eid)
    assert (e["status"], e["error"]) == ("error", CANCELLED)
    assert {code for code, _ in eng.calls} <= {"B0", "SB"}
    assert (await store.progress(eid))["planned"] == 14  # 10 B0 + 4 SB: sin intervenciones
    assert sum(1 for code, _ in eng.calls if code == "SB") <= 4  # sin la pasada de reintento

async def test_too_many_failures_mark_error(store):
    eid = await _new(store, sources=("g2.com", "reddit.com", "capterra.com"))
    eng = ScriptedEngine(_brands, fail_codes={"SRC:g2.com", "SRC:reddit.com", "SRC:capterra.com"})
    status = await run_experiment(eid, store=store, engine=eng, extractor=NeverExtractor(), limiter=NoopLimiter(), settings=S())
    e = await store.get_experiment(eid)
    assert status == "error" and "failed runs" in e["error"]


# --- Pruebas adicionales: reserva de gasto, intervenciones calculadas una vez, costos y fallas ---

class YieldingEngine(ScriptedEngine):
    """Cede el control en cada corrida, como una llamada de red: las corridas se solapan."""
    async def run(self, req):
        await asyncio.sleep(0)
        return await super().run(req)

class PartialCostError(RuntimeError):
    partial_cost_usd = 0.003

class FailingEngine(ScriptedEngine):
    def __init__(self, brands_for, exc, fail_code="SB"):
        super().__init__(brands_for)
        self.exc, self.fail_code = exc, fail_code
    async def run(self, req):
        if req.arm_code == self.fail_code:
            self.calls.append((req.arm_code, req.idx))
            raise self.exc
        return await super().run(req)

class NoBrandsEngine(ScriptedEngine):
    """Como el motor en vivo: no trae marcas, hay que extraerlas."""
    async def run(self, req):
        r = await super().run(req)
        r.brands = None
        return r

class FakeExtractor:
    def __init__(self): self.calls = 0
    async def extract(self, q, t):
        self.calls += 1
        return [BrandLabel("monday", "Monday", "recommended", 1)], 0.002

class BrokenExtractor:
    async def extract(self, q, t): raise RuntimeError("bad json")

def _kw(store, eng, extractor=None):
    return dict(store=store, engine=eng, extractor=extractor or NeverExtractor(), limiter=NoopLimiter())

async def test_reservation_keeps_concurrent_runs_under_the_cap(store):
    eid = await _new(store)
    eng = YieldingEngine(_brands)
    status = await run_experiment(eid, settings=S(max_concurrency=12, max_experiment_usd=0.05), **_kw(store, eng))
    assert status == "paused_budget"
    assert (await store.get_experiment(eid))["status"] == "paused_budget"
    assert await store.spent_experiment(eid) <= 0.05
    assert 0 < len(eng.calls) < 12

async def test_daily_cap_pauses_too(store):
    eid = await _new(store)
    eng = YieldingEngine(_brands)
    status = await run_experiment(eid, settings=S(max_concurrency=12, max_daily_usd=0.05), **_kw(store, eng))
    assert status == "paused_budget" and await store.spent_experiment(eid) <= 0.05
    assert (await store.get_experiment(eid))["report"] is None

async def test_intervention_arms_are_computed_once(store):
    eid = await _new(store)
    eng = ScriptedEngine(_brands)
    # Con 1 corrida a la vez, 0.14 alcanza para la línea base (0.102) y solo 3 corridas de intervención.
    assert await run_experiment(eid, settings=S(max_concurrency=1, max_experiment_usd=0.14), **_kw(store, eng)) == "paused_budget"
    before = {r["code"] for r in await store.runs(eid)}
    assert any(c.startswith("SRC:") for c in before)
    planned_before = (await store.progress(eid))["planned"]
    # El pool crece entre llamadas: recalcular cambiaría los placebos.
    await store.add_to_pool([f"aaa{i}.com" for i in range(30)])
    assert await run_experiment(eid, settings=S(max_concurrency=1), **_kw(store, eng)) == "done"
    assert {r["code"] for r in await store.runs(eid)} == before
    assert (await store.progress(eid))["planned"] == planned_before
    assert len(eng.calls) == len(set(eng.calls))

async def test_engine_partial_cost_is_recorded(store):
    eid = await _new(store)
    eng = FailingEngine(_brands, PartialCostError("cut"))
    status = await run_experiment(eid, settings=S(), **_kw(store, eng))
    assert status == "error"
    # Cada corrida de SB se intenta dos veces en la llamada (pasada y reintento), con 0.003 parcial cada vez.
    assert await store.spent_experiment(eid) == pytest.approx(10 * 0.01 + 4 * 2 * 0.003)
    sb = [r for r in await store.runs(eid) if r["code"] == "SB"]
    assert all(r["status"] == "error" and r["error"] == "PartialCostError: cut" for r in sb)

async def test_replay_miss_stores_its_own_message(store):
    eid = await _new(store)
    eng = FailingEngine(_brands, ReplayMiss("no recorded run for arm"))
    assert await run_experiment(eid, settings=S(), **_kw(store, eng)) == "error"
    sb = [r for r in await store.runs(eid) if r["code"] == "SB"]
    assert {r["error"] for r in sb} == {"not in replay recording"}

async def test_extraction_path_stores_dict_brands_and_cost(store):
    eid = await _new(store)
    ext = FakeExtractor()
    eng = NoBrandsEngine(_brands)
    assert await run_experiment(eid, settings=S(n_b0=2, n_sb=1, n_arm=2), **_kw(store, eng, ext)) == "done"
    assert ext.calls == len(eng.calls) > 0
    b0 = [r for r in await store.runs(eid) if r["code"] == "B0"]
    assert b0[0]["brands"] == [{"brand": "monday", "raw": "Monday", "label": "recommended", "rank": 1}]
    assert b0[0]["cost_usd"] == pytest.approx(0.01 + 0.002)

async def test_extraction_failure_keeps_engine_cost(store):
    eid = await _new(store)
    eng = NoBrandsEngine(_brands)
    status = await run_experiment(eid, settings=S(n_b0=2, n_sb=1), **_kw(store, eng, BrokenExtractor()))
    assert status == "error"
    runs = await store.runs(eid)
    assert all(r["status"] == "error" and r["error"] == "RuntimeError: bad json" for r in runs)
    # Dos intentos por corrida (pasada y reintento): el motor cobró cada vez.
    assert await store.spent_experiment(eid) == pytest.approx(2 * (2 * 0.01 + 0.0005))

async def test_study_mode_without_brands_ends_in_error(store):
    eid = await _new(store, brand=None, sources=())
    eng = ScriptedEngine(lambda c, i: [])
    assert await run_experiment(eid, settings=S(), **_kw(store, eng)) == "error"
    e = await store.get_experiment(eid)
    assert e["status"] == "error" and e["error"] == "no brands recommended in baseline"
    assert e["report"] is None and e["brand"] is None
    assert all(r["kind"] in ("baseline", "no_search") for r in await store.runs(eid))


# --- Ronda de correcciones: costo tras fallas al guardar, repetición gratis, un reintento por fase ---

class NulEngine(ScriptedEngine):
    async def run(self, req):
        r = await super().run(req)
        r.text = "a\x00b"
        r.results = [{**x, "title": "ti\x00tle"} for x in r.results]
        return r

async def test_nul_characters_do_not_break_a_paid_run(store):
    eid = await _new(store)
    assert await run_experiment(eid, settings=S(n_b0=2, n_sb=1, n_arm=2), **_kw(store, NulEngine(_brands))) == "done"
    runs = await store.runs(eid)
    assert all(r["status"] == "ok" and r["text"] == "ab" for r in runs)
    b0 = [r for r in runs if r["code"] == "B0"]
    assert {x["title"] for r in b0 for x in r["results"]} == {"title"}

async def test_store_failure_after_paid_engine_records_cost_and_retries(store, monkeypatch):
    eid = await _new(store)
    real, boom = store.finish_run, []
    async def flaky(key, *a, **k):
        if key.endswith("|B0|0") and not boom:
            boom.append(key)
            raise RuntimeError("disk full")
        return await real(key, *a, **k)
    monkeypatch.setattr(store, "finish_run", flaky)
    eng = ScriptedEngine(_brands)
    assert await run_experiment(eid, settings=S(n_b0=4, n_sb=1, n_arm=2), **_kw(store, eng)) == "done"
    row = await store._fetchone("SELECT status, attempts, cost_usd::float8 AS c FROM run WHERE key = %s", (boom[0],))
    # El primer intento falló al guardar (se cobró 0.01 y cuenta como intento); el reintento terminó ok.
    assert row["status"] == "ok" and row["attempts"] == 1 and row["c"] == pytest.approx(0.02)
    assert eng.calls.count(("B0", 0)) == 2

async def test_unrecordable_failure_stops_new_runs_and_propagates(store, monkeypatch):
    eid = await _new(store)
    async def broken(*a, **k): raise RuntimeError("db down")
    monkeypatch.setattr(store, "finish_run", broken)
    monkeypatch.setattr(store, "fail_run", broken)
    eng = ScriptedEngine(_brands)
    with pytest.raises(RuntimeError, match="db down"):
        await run_experiment(eid, settings=S(max_concurrency=1), **_kw(store, eng))
    assert len(eng.calls) == 1

class FreeReplayEngine(ScriptedEngine):
    charges = False
    async def run(self, req):
        r = await super().run(req)
        return dataclasses.replace(r, cost_usd=0.02)

async def test_replay_engine_is_free_and_never_hits_the_cap(store):
    eid = await _new(store)
    eng = FreeReplayEngine(_brands)
    status = await run_experiment(eid, settings=S(max_concurrency=12, max_experiment_usd=0.05, max_daily_usd=0.05),
                                  **_kw(store, eng))
    assert status == "done"
    assert await store.spent_experiment(eid) == 0.0
    assert len(eng.calls) == (await store.progress(eid))["planned"]

async def test_replay_engine_extraction_cost_is_not_charged_either(store):
    eid = await _new(store)
    class NoBrandsFree(NoBrandsEngine): charges = False
    assert await run_experiment(eid, settings=S(n_b0=2, n_sb=1, n_arm=2), **_kw(store, NoBrandsFree(_brands), FakeExtractor())) == "done"
    assert await store.spent_experiment(eid) == 0.0

class FlakyOnce(ScriptedEngine):
    """Falla la primera vez que se pide (B0, 3)."""
    async def run(self, req):
        if (req.arm_code, req.idx) == ("B0", 3) and ("B0", 3) not in self.calls:
            self.calls.append(("B0", 3))
            raise RuntimeError("transient")
        return await super().run(req)

async def test_failed_run_gets_one_retry_in_the_same_call(store):
    eid = await _new(store)
    eng = FlakyOnce(_brands)
    assert await run_experiment(eid, settings=S(), **_kw(store, eng)) == "done"
    assert eng.calls.count(("B0", 3)) == 2
    assert all(r["status"] == "ok" for r in await store.runs(eid))

async def test_fully_failed_arm_is_retried_once_and_flagged_in_report(store):
    eid = await _new(store, sources=("g2.com", "reddit.com", "capterra.com"))
    eng = ScriptedEngine(_brands, fail_codes={"SRC:g2.com"})
    # 5 de 35 corridas de intervención fallan (14 %): bajo el 20 %, el experimento termina.
    assert await run_experiment(eid, settings=S(), **_kw(store, eng)) == "done"
    assert sorted(i for c, i in eng.calls if c == "SRC:g2.com") == [0, 0, 1, 1, 2, 2, 3, 3, 4, 4]
    alerts = (await store.get_experiment(eid))["report"]["quality"]["alerts"]
    assert "Only 0 of 5 runs succeeded in SRC:g2.com" in alerts
    # Reanudar no repite lo que ya agotó sus dos intentos.
    n = len(eng.calls)
    assert await run_experiment(eid, settings=S(), **_kw(store, eng)) == "done" and len(eng.calls) == n

async def test_resume_with_larger_n_b0_adds_no_runs(store):
    eid = await _new(store)
    eng = ScriptedEngine(_brands)
    assert await run_experiment(eid, settings=S(max_experiment_usd=0.05), **_kw(store, eng)) == "paused_budget"
    assert await run_experiment(eid, settings=S(n_b0=20), **_kw(store, eng)) == "done"
    runs = await store.runs(eid)
    assert sum(1 for r in runs if r["code"] == "B0") == 10 and len(eng.calls) == len(set(eng.calls))


# --- R59: un cancel nunca se pisa ---

# Un cancel que cae entre fases (después del último chequeo de la pasada, antes de que la fase siguiente escriba
# "running") detiene el experimento: la fase siguiente no corre y su mensaje se queda.
@pytest.mark.parametrize("nth_read, phase", [(1, "baseline"), (3, "interventions"), (4, "report")])
async def test_a_cancel_between_phases_is_never_overwritten(store, monkeypatch, nth_read, phase):
    eid = await _new(store)
    real_runs, reads = store.runs, []
    async def runs_then_cancel(exp_id):
        rows = await real_runs(exp_id)
        reads.append(exp_id)
        if len(reads) == nth_read:  # 1: la regla del 20 % de la línea base; 3: la de las intervenciones; 4: el reporte
            assert await store.cancel(exp_id) is True
        return rows
    monkeypatch.setattr(store, "runs", runs_then_cancel)
    eng = ScriptedEngine(_brands)
    assert await run_experiment(eid, settings=S(), **_kw(store, eng)) == "error"
    e = await store.get_experiment(eid)
    assert (e["status"], e["error"], e["phase"]) == ("error", CANCELLED, phase)
    if phase == "baseline":  # ni una corrida ni un brazo de intervención
        assert {code for code, _ in eng.calls} == {"B0", "SB"} and (await store.progress(eid))["planned"] == 14
    if phase == "interventions":
        assert e["report"] is None

async def test_a_cancelled_experiment_does_not_start(store):
    eid = await _new(store)
    assert await store.cancel(eid) is True
    eng = ScriptedEngine(_brands)
    assert await run_experiment(eid, settings=S(), **_kw(store, eng)) == "error"
    e = await store.get_experiment(eid)
    assert (e["status"], e["error"]) == ("error", CANCELLED) and eng.calls == []
    assert (await store.progress(eid))["planned"] == 0
