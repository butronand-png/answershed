import asyncio
import psycopg
import pytest
from datetime import datetime, timedelta, timezone
from app.arms import CONTROL_BLOCK, baseline_arms
from app.engine import RunResult
from app.pricing import Usage
from app.store import CANCELLED, Store
pytestmark = pytest.mark.db

def _result(cost=0.0152):
    return RunResult(text="t", results=[{"url": "https://g2.com/x", "domain": "g2.com"}], cited=[],
                     usage=Usage(1000, 100, 1), cost_usd=cost, stop_reason="end_turn")

async def test_experiment_roundtrip(store):
    eid, tok = await store.create_experiment(query="best crm?", brand="monday", brand_aliases=["monday.com"],
        competitors=["HubSpot"], sources=["g2.com"], engine_mode="replay", model="m", tool_version="t", est_cost_usd=9.417)
    e = await store.get_experiment(eid)
    assert e["status"] == "queued" and e["sources"] == ["g2.com"] and len(tok) >= 20
    assert e["public_study"] is False  # solo scripts/create_study.py crea experimentos del estudio (R90)
    assert (await store.get_experiment_by_token(tok))["id"] == eid
    assert eid in await store.resumable_experiment_ids()
    study, _ = await store.create_experiment(query="best crm?", brand=None, brand_aliases=None, competitors=None,
        sources=None, engine_mode="replay", model="m", tool_version="t", est_cost_usd=6.94, public_study=True)
    assert (await store.get_experiment(study))["public_study"] is True

async def test_the_schema_applies_again_and_adds_public_study_to_an_older_table(store):
    await store.apply_schema()  # el fixture ya lo aplicó: cada arranque lo vuelve a aplicar
    # Una base de antes de la columna (R93): la tabla sin public_study y con un experimento.
    await store._execute("ALTER TABLE experiment DROP COLUMN public_study")
    await store._execute("""INSERT INTO experiment (public_token, query, engine_mode, model, tool_version)
                            VALUES ('older', 'best crm?', 'live', 'm', 't')""")
    await store.apply_schema()
    assert (await store.get_experiment_by_token("older"))["public_study"] is False

async def test_ensure_arms_is_idempotent(store, exp):
    specs = baseline_arms(3, 2)
    await store.ensure_arms(exp, specs)
    await store.ensure_arms(exp, specs)
    assert (await store.progress(exp))["planned"] == 5
    assert {r["key"] for r in await store.pending_runs(exp, {"baseline"})} == {f"{exp}|B0|{i}" for i in range(3)}

async def test_finish_fail_and_spend(store, exp):
    await store.ensure_arms(exp, baseline_arms(3, 2))
    await store.finish_run(f"{exp}|B0|0", _result(), [{"brand": "hubspot", "label": "recommended", "rank": 1}], 0.0002)
    await store.fail_run(f"{exp}|B0|1", "boom")
    await store.fail_run(f"{exp}|B0|1", "boom")
    pending = {r["key"] for r in await store.pending_runs(exp, {"baseline"})}
    assert pending == {f"{exp}|B0|2"}
    assert await store.spent_experiment(exp) == pytest.approx(0.0154)
    assert await store.spent_since(datetime.now(timezone.utc) - timedelta(hours=1)) == pytest.approx(0.0154)
    p = await store.progress(exp)
    assert (p["ok"], p["error"]) == (1, 1)

async def test_pool_waitlist_and_lock(store, exp):
    await store.add_to_pool(["b.com", "a.com", "a.com"])
    assert await store.pool() == ["a.com", "b.com"]
    assert await store.add_waitlist(email="x@y.com", company=None, consent_text="ok", ip_hash=None) is True
    assert await store.add_waitlist(email="x@y.com", company=None, consent_text="ok", ip_hash=None) is False
    async with store.try_lock(exp) as got:
        assert got is True
        async with store.try_lock(exp) as again:
            assert again is False

# --- Pruebas adicionales ---

async def test_failed_attempt_cost_accumulates_with_finish(store, exp):
    await store.ensure_arms(exp, baseline_arms(2, 1))
    key = f"{exp}|B0|0"
    await store.fail_run(key, "timeout", 0.01)
    assert await store.spent_experiment(exp) == pytest.approx(0.01)
    await store.finish_run(key, _result(0.0152), [], 0.0002)
    assert await store.spent_experiment(exp) == pytest.approx(0.0254)
    rows = {r["key"]: r for r in await store.runs(exp)}
    assert rows[key]["status"] == "ok" and rows[key]["error"] is None
    assert rows[key]["cost_usd"] == pytest.approx(0.0254)

async def test_add_notes_is_idempotent_and_ordered(store, exp):
    await store.add_notes(exp, ["a", "b"])
    await store.add_notes(exp, ["b", "c", "a"])
    assert (await store.get_experiment(exp))["notes"] == ["a", "b", "c"]

async def test_save_report_replaces_nan_with_null(store, exp):
    report = {"rho": float("nan"), "nested": {"x": [1.5, float("inf"), {"y": float("-inf")}]}, "ok": 2}
    await store.save_report(exp, report)
    got = (await store.get_experiment(exp))["report"]
    assert got == {"rho": None, "nested": {"x": [1.5, None, {"y": None}]}, "ok": 2}

async def test_none_lists_become_empty(store):
    eid, _ = await store.create_experiment(query="q", brand=None, brand_aliases=None, competitors=None,
        sources=None, engine_mode="replay", model="m", tool_version="t", est_cost_usd=0)
    e = await store.get_experiment(eid)
    assert e["brand_aliases"] == [] and e["competitors"] == [] and e["sources"] == [] and e["notes"] == []
    assert e["brand"] is None

async def test_lock_can_be_retaken_after_release(store, exp):
    async with store.try_lock(exp) as first:
        assert first is True
    async with store.try_lock(exp) as second:
        assert second is True

async def test_set_status_finished_and_public_listing(store, exp):
    e = await store.get_experiment(exp)
    assert e["finished_at"] is None
    await store.set_status(exp, "running", phase="B0")
    e = await store.get_experiment(exp)
    assert (e["status"], e["phase"], e["finished_at"]) == ("running", "B0", None)
    await store.set_status(exp, "error", error="x")
    e = await store.get_experiment(exp)
    assert e["finished_at"] is not None and e["phase"] == "B0" and e["error"] == "x"
    await store.set_public(exp, True)
    assert await store.public_experiments() == []          # público pero no done
    await store.set_status(exp, "done")
    rows = await store.public_experiments()
    assert [r["id"] for r in rows] == [exp]
    assert set(rows[0]) == {"id", "public_token", "query", "brand", "finished_at"}
    await store.set_public(exp, False)
    assert await store.public_experiments() == []          # done pero no público

async def test_public_reports_lists_done_public_experiments_with_their_report_newest_first(store):
    async def make(query, *, status="done", public=True, report=True, day=13):
        eid, _ = await store.create_experiment(query=query, brand=None, brand_aliases=None, competitors=None,
            sources=None, engine_mode="replay", model="m", tool_version="t", est_cost_usd=6.94)
        if report:
            await store.save_report(eid, {"query": query, "sources": []})
        await store.set_public(eid, public)
        await store.set_status(eid, status)
        await store._execute("UPDATE experiment SET finished_at = %s WHERE id = %s",
                             (datetime(2026, 12, day, tzinfo=timezone.utc), eid))
        return eid
    await make("old", day=13)
    await make("new", day=15)
    await make("imported without date", day=14)
    await store._execute("UPDATE experiment SET finished_at = NULL WHERE query = 'imported without date'")
    await make("running", status="running", day=16)
    await make("private", public=False, day=16)
    await make("done without report", report=False, day=16)
    rows = await store.public_reports()
    assert [r["query"] for r in rows] == ["new", "old", "imported without date"]  # sin fecha, al final
    assert set(rows[0]) == {"public_token", "query", "brand", "finished_at", "report", "public_study"}
    assert rows[0]["report"] == {"query": "new", "sources": []}

async def test_runs_shape_and_floats(store, exp):
    await store.ensure_arms(exp, baseline_arms(1, 1))
    await store.finish_run(f"{exp}|B0|0", _result(), [{"brand": "x"}], 0.0)
    rows = await store.runs(exp)
    assert [r["key"] for r in rows] == [f"{exp}|B0|0", f"{exp}|SB|0"]
    assert set(rows[0]) == {"key", "idx", "status", "code", "kind", "target", "dose", "blocked", "search",
                            "text", "results", "cited", "brands", "searches", "stop_reason", "cost_usd", "error"}
    assert isinstance(rows[0]["cost_usd"], float) and rows[0]["searches"] == 1
    assert rows[0]["blocked"] == list(CONTROL_BLOCK) and rows[1]["blocked"] == [] and rows[0]["brands"] == [{"brand": "x"}]
    pr = await store.pending_runs(exp, {"no_search"})
    assert set(pr[0]) == {"key", "idx", "code", "kind", "blocked", "search"} and pr[0]["search"] is False

async def test_numeric_values_are_floats(store, exp):
    e = await store.get_experiment(exp)
    assert isinstance(e["est_cost_usd"], float)
    assert isinstance((await store.progress(exp))["cost_usd"], float)
    assert (await store.list_experiments())[0]["id"] == exp

async def test_set_brand_and_list_order(store, exp):
    eid2, _ = await store.create_experiment(query="q2", brand=None, brand_aliases=[], competitors=[],
        sources=[], engine_mode="replay", model="m", tool_version="t", est_cost_usd=0)
    await store.set_brand(eid2, "acme")
    assert (await store.get_experiment(eid2))["brand"] == "acme"
    assert [e["id"] for e in await store.list_experiments(limit=1)] == [eid2]
    assert [e["id"] for e in await store.list_experiments()] == [eid2, exp]


async def test_nul_characters_are_stripped_everywhere(store, exp):
    await store.ensure_arms(exp, baseline_arms(2, 1))
    res = RunResult(text="a\x00b", results=[{"url": "https://g2.com/x", "domain": "g2.com", "title": "t\x00t"}],
                    cited=[{"url": "https://g2.com/\x00", "title": "c\x00"}], usage=Usage(1000, 100, 1),
                    cost_usd=0.01, stop_reason="end_turn", search_errors=["e\x00r"])
    await store.finish_run(f"{exp}|B0|0", res, [{"brand": "h\x00ub", "raw": "h\x00ub", "label": "recommended", "rank": 1}], 0.0)
    await store.fail_run(f"{exp}|B0|1", "bo\x00om")
    runs = {r["key"]: r for r in await store.runs(exp)}
    ok = runs[f"{exp}|B0|0"]
    assert ok["status"] == "ok" and ok["text"] == "ab" and ok["results"][0]["title"] == "tt"
    assert ok["cited"][0]["title"] == "c" and ok["brands"][0]["brand"] == "hub"
    assert runs[f"{exp}|B0|1"]["error"] == "boom"


async def test_apply_schema_concurrent_from_two_stores(store):
    async with await psycopg.AsyncConnection.connect(store.dsn, autocommit=True) as conn:
        await conn.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
    other = await Store.open(store.dsn)
    try:
        await asyncio.gather(store.apply_schema(), other.apply_schema())
        assert await store.list_experiments() == []
    finally:
        await other.close()

async def test_requeue_clears_error_and_finished_at_and_keeps_phase(store, exp):
    await store.set_status(exp, "error", phase="interventions", error="12 of 300 failed runs in interventions")
    assert (await store.get_experiment(exp))["finished_at"] is not None
    await store.requeue(exp)
    e = await store.get_experiment(exp)
    assert (e["status"], e["phase"], e["error"], e["finished_at"]) == ("queued", "interventions", None, None)
    assert exp in await store.resumable_experiment_ids()


# --- Cancel del admin (R51) sin carreras, y reanudar reintenta las corridas fallidas ---

@pytest.mark.parametrize("status", ["queued", "running", "paused_budget"])
async def test_cancel_applies_while_the_experiment_can_still_run(store, exp, status):
    if status != "queued":
        await store.set_status(exp, status, phase="baseline")
    assert await store.cancel(exp) is True
    e = await store.get_experiment(exp)
    assert (e["status"], e["error"]) == ("error", CANCELLED) and e["finished_at"] is not None

@pytest.mark.parametrize("status, error", [("done", None), ("error", "3 of 10 failed runs in baseline")])
async def test_cancel_changes_nothing_once_the_experiment_stopped(store, exp, status, error):
    await store.set_status(exp, status, phase="report", error=error)
    before = await store.get_experiment(exp)
    assert await store.cancel(exp) is False
    assert await store.get_experiment(exp) == before

async def test_set_status_never_overwrites_a_cancel_and_requeue_clears_it(store, exp):
    assert await store.set_status(exp, "running", phase="baseline") is True
    assert await store.cancel(exp) is True
    before = await store.get_experiment(exp)
    for status, kw in (("running", {"phase": "interventions"}), ("paused_budget", {}), ("done", {}),
                       ("error", {"error": "4 of 14 failed runs in baseline"})):
        assert await store.set_status(exp, status, **kw) is False, status
    assert await store.get_experiment(exp) == before
    await store.requeue(exp)  # Resume: lo único que quita un cancel
    assert await store.set_status(exp, "running", phase="baseline") is True
    e = await store.get_experiment(exp)
    assert (e["status"], e["error"], e["phase"]) == ("running", None, "baseline")

async def test_set_status_still_applies_after_any_other_error(store, exp):
    await store.set_status(exp, "error")  # error en NULL
    assert await store.set_status(exp, "running", phase="baseline") is True
    await store.set_status(exp, "error", error="4 of 14 failed runs in baseline")
    assert await store.set_status(exp, "running") is True
    assert (await store.get_experiment(exp))["status"] == "running"

async def test_requeue_resets_the_failed_runs_and_keeps_their_cost(store, exp):
    await store.ensure_arms(exp, baseline_arms(3, 1))
    await store.finish_run(f"{exp}|B0|0", _result(0.01), [], 0.0)
    for _ in range(2):  # agotó sus dos intentos
        await store.fail_run(f"{exp}|B0|1", "boom", 0.003)
    await store.fail_run(f"{exp}|SB|0", "boom", 0.001)
    other, _ = await store.create_experiment(query="q2", brand=None, brand_aliases=[], competitors=[], sources=[],
                                             engine_mode="replay", model="m", tool_version="t", est_cost_usd=0)
    await store.ensure_arms(other, baseline_arms(1, 0))
    await store.fail_run(f"{other}|B0|0", "boom", 0.002)
    await store.set_status(exp, "error", phase="baseline", error="2 of 4 failed runs in baseline")
    await store.requeue(exp)
    rows = {r["key"]: (r["status"], r["attempts"], r["error"], round(r["cost_usd"], 6)) for r in await store._fetchall(
        "SELECT key, status, attempts, error, cost_usd::float8 AS cost_usd FROM run")}
    assert rows == {
        f"{exp}|B0|0": ("ok", 0, None, 0.01),
        f"{exp}|B0|1": ("pending", 0, None, 0.006),  # el costo ya pagado se queda: finish_run le suma
        f"{exp}|B0|2": ("pending", 0, None, 0.0),
        f"{exp}|SB|0": ("pending", 0, None, 0.001),
        f"{other}|B0|0": ("error", 1, "boom", 0.002),  # otro experimento: no se toca
    }
    assert {r["key"] for r in await store.pending_runs(exp, {"baseline", "no_search"})} == {
        f"{exp}|B0|1", f"{exp}|B0|2", f"{exp}|SB|0"}
    assert await store.spent_experiment(exp) == pytest.approx(0.017)


# --- Tablero de feedback: ideas y votos ---

async def _idea(store, title="Test a second AI model", **kw):
    kw.setdefault("body", "Run the same experiment on another model.")
    kw.setdefault("email", "ana@acme.com")
    kw.setdefault("consent_text", "ok")
    kw.setdefault("ip_hash", "net")
    return await store.add_idea(title=title, **kw)

async def test_pending_idea_is_not_public(store):
    i = await _idea(store)
    assert (await store.idea(i))["status"] == "pending" and (await store.idea(i))["approved_at"] is None
    assert await store.public_ideas() == []
    assert await store.count_pending_ideas() == 1
    assert [r["id"] for r in await store.pending_ideas()] == [i]
    assert await store.set_idea_status(i, "under_review") is True
    rows = await store.public_ideas()
    assert [r["id"] for r in rows] == [i]
    assert set(rows[0]) == {"id", "title", "body", "status", "from_team", "approved_at", "votes"}
    assert rows[0]["votes"] == 0 and rows[0]["approved_at"] is not None and rows[0]["from_team"] is False
    assert await store.count_pending_ideas() == 0 and await store.pending_ideas() == []
    admin = await store.published_ideas_admin()
    assert [r["id"] for r in admin] == [i] and admin[0]["email"] == "ana@acme.com" and admin[0]["votes"] == 0
    assert await store.set_idea_status(i, "rejected") is True
    assert await store.public_ideas() == [] and await store.published_ideas_admin() == []
    assert await store.set_idea_status(999999, "planned") is False

async def test_a_team_idea_is_public_from_the_start_and_keeps_its_approval_date(store):
    i = await _idea(store, email=None, consent_text=None, ip_hash=None, from_team=True, status="planned")
    row = await store.idea(i)
    assert row["from_team"] is True and row["email"] is None and row["approved_at"] is not None
    assert row["votes"] == 0
    first = row["approved_at"]
    await store.set_idea_status(i, "shipped")
    assert (await store.idea(i))["approved_at"] == first  # cambiar de estado no la vuelve a aprobar
    assert await store.idea_titles() == {"Test a second AI model"}
    assert await store.idea(999999) is None

async def test_toggle_vote_adds_then_removes(store):
    i = await _idea(store, status="under_review")
    assert await store.toggle_vote(i, "h1") == (True, 1)
    assert await store.voted_idea_ids("h1") == [i]
    assert await store.toggle_vote(i, "h1") == (False, 0)
    assert await store.voted_idea_ids("h1") == []
    await store.toggle_vote(i, "h2")
    assert await store.toggle_vote(i, "h3") == (True, 2)
    assert (await store.idea(i))["votes"] == 2

async def test_voted_idea_ids_lists_only_public_ideas(store):
    """Una idea votada que el admin luego rechaza o regresa a pendiente ya no sale en /feedback/my-votes."""
    rejected = await _idea(store, title="Rejected later", status="under_review")
    pending = await _idea(store, title="Pending again", status="planned")
    kept = await _idea(store, title="Still public", status="shipped")
    for i in (rejected, pending, kept):
        assert (await store.toggle_vote(i, "h1"))[0] is True
    assert await store.voted_idea_ids("h1") == sorted([rejected, pending, kept])
    await store.set_idea_status(rejected, "rejected")
    await store.set_idea_status(pending, "pending")
    assert await store.voted_idea_ids("h1") == [kept]

async def test_toggle_vote_on_pending_or_missing_idea_is_none(store):
    pending = await _idea(store, title="Pending idea")
    rejected = await _idea(store, title="Rejected idea")
    await store.set_idea_status(rejected, "rejected")
    assert await store.toggle_vote(pending, "h") is None
    assert await store.toggle_vote(rejected, "h") is None
    assert await store.toggle_vote(999999, "h") is None
    assert await store._fetchall("SELECT * FROM feedback_vote") == []

async def test_public_ideas_sort_and_filter(store):
    two = await _idea(store, title="Two votes", status="under_review")
    zero = await _idea(store, title="Zero votes", status="planned")
    one = await _idea(store, title="One vote", status="planned")
    await _idea(store, title="Still pending")
    for i, day in ((two, 10), (zero, 12), (one, 11)):
        await store._execute("UPDATE feedback_idea SET approved_at = %s WHERE id = %s",
                             (datetime(2026, 12, day, tzinfo=timezone.utc), i))
    for h in ("a", "b"):
        await store.toggle_vote(two, h)
    await store.toggle_vote(one, "a")
    top = await store.public_ideas()
    assert [(r["id"], r["votes"]) for r in top] == [(two, 2), (one, 1), (zero, 0)]
    assert [r["id"] for r in await store.public_ideas(sort="new")] == [zero, one, two]
    assert [r["id"] for r in await store.public_ideas(status="planned")] == [one, zero]
    assert [r["id"] for r in await store.public_ideas(sort="new", status="planned")] == [zero, one]
    assert await store.public_ideas(status="pending") == []  # un filtro nunca muestra una idea no pública
    assert await store.public_ideas(status="rejected") == []
    with pytest.raises(ValueError):
        await store.public_ideas(sort="votes")

async def test_top_ideas_break_ties_with_the_newest_first(store):
    old = await _idea(store, title="Old", status="under_review")
    new = await _idea(store, title="New", status="under_review")
    await store._execute("UPDATE feedback_idea SET approved_at = %s WHERE id = %s",
                         (datetime(2026, 12, 1, tzinfo=timezone.utc), old))
    assert [r["id"] for r in await store.public_ideas()] == [new, old]

async def test_update_idea_and_status_validation(store):
    i = await _idea(store)
    assert await store.update_idea(i, title="Fixed title", body="") is True
    row = await store.idea(i)
    assert (row["title"], row["body"]) == ("Fixed title", "")
    assert await store.update_idea(999999, title="x", body="") is False
    with pytest.raises(ValueError):
        await store.set_idea_status(i, "approved")
    with pytest.raises(ValueError):
        await _idea(store, status="approved")

async def test_delete_idea_removes_votes(store):
    i = await _idea(store, status="shipped")
    keep = await _idea(store, title="Keep", status="shipped")
    await store.toggle_vote(i, "h")
    await store.toggle_vote(keep, "h")
    assert await store.delete_idea(i) is True
    assert await store.idea(i) is None
    assert await store._fetchall("SELECT idea_id FROM feedback_vote") == [{"idea_id": keep}]
    assert await store.delete_idea(i) is False

async def test_concurrent_toggle_same_voter_never_double_counts(store):
    i = await _idea(store, status="under_review")
    for _ in range(5):
        results = await asyncio.gather(store.toggle_vote(i, "h"), store.toggle_vote(i, "h"))
        assert all(r is not None for r in results)
        assert (await store.idea(i))["votes"] in {0, 1}
