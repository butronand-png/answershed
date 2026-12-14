import asyncio
import json
import re
from pathlib import Path

import pytest

import scripts.import_reports as import_reports
import scripts.launch as launch_mod
import scripts.probe_path_blocking as probe_mod
import scripts.seed_domain_pool as seed_mod
import scripts.seed_feedback as seed_feedback_mod
from app.config import Settings
from app.domains import Source, block_entries, registrable_domain
from app.engine import RunRequest, RunResult
from app.inputs import validate_experiment_inputs
from app.pricing import COST_RUN_SEARCH, Usage, estimate_experiment_cost
from scripts.launch import launch
from scripts.probe_path_blocking import run_probe
from scripts.seed_domain_pool import domains_from_day1, seed
from tests.conftest import FORBIDDEN, TEST_DSN

ROOT = Path(__file__).resolve().parent.parent
Q1 = "What's the best CRM for a small marketing agency?"


# --- seed_domain_pool ---

def _write_jsonl(path, records):
    path.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")


def test_domains_from_day1_collapses_and_sorts(tmp_path):
    f = tmp_path / "c.jsonl"
    _write_jsonl(f, [
        {"results": []},
        {"results": [{"url": "https://www.g2.com/a"}, {"url": "https://g2.com/b"}, {"url": "https://blog.hubspot.com/x"}]},
        {"results": [{"url": "https://www.hubspot.com/y"}, {"url": ""}, {"url": "https://capterra.com"}]},
        {"key": "sin resultados"},
        {"results": None},
    ])
    assert domains_from_day1(f) == ["capterra.com", "g2.com", "hubspot.com"]


def test_committed_domain_pool_file():
    lines = (ROOT / "data" / "domain_pool.txt").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 361 and len(set(lines)) == 361
    assert all(line == registrable_domain(line) for line in lines)
    assert lines == sorted(lines)


def test_from_day1_rewrites_the_file_without_touching_the_db(tmp_path, monkeypatch, capsys):
    src, out = tmp_path / "c.jsonl", tmp_path / "pool.txt"
    _write_jsonl(src, [{"results": [{"url": "https://www.g2.com/a"}, {"url": "https://zapier.com/b"}]}])

    def boom(*a, **k):
        raise AssertionError("must not open the store")

    monkeypatch.setattr(seed_mod.Store, "open", boom)
    assert seed_mod.main(["--from-day1", str(src), "--file", str(out)]) == 0
    assert out.read_text(encoding="utf-8") == "g2.com\nzapier.com\n"
    assert capsys.readouterr().out == f"Wrote 2 domains to {out}\n"  # la línea entera: la ruta temporal trae dígitos


@pytest.mark.db
async def test_seed_fills_the_pool(store, tmp_path):
    f = tmp_path / "pool.txt"
    f.write_text("g2.com\nwww.capterra.com\n\n  zapier.com \ng2.com\n", encoding="utf-8")
    assert await seed(store, f) == 3
    assert await store.pool() == ["capterra.com", "g2.com", "zapier.com"]


# --- probe_path_blocking ---

def _res(*urls):
    return [{"search": 0, "pos": i, "url": u, "domain": registrable_domain(u), "title": None}
            for i, u in enumerate(urls)]


def _rr(*urls, cost=0.01):
    return RunResult(text="t", results=_res(*urls), cited=[], usage=Usage(1, 1, 1), cost_usd=cost,
                     stop_reason="end_turn")


class FakeEngine:
    """B0: cada corrida devuelve `b0(i)`; PB: `pb(i, req)`. Una excepción se levanta tal cual."""

    def __init__(self, b0, pb):
        self.b0, self.pb, self.requests = b0, pb, []

    async def run(self, req: RunRequest):
        self.requests.append(req)
        out = (self.b0 if req.arm_code == "B0" else self.pb)(req.idx)
        if isinstance(out, Exception):
            raise out
        return out


B0_URLS = ["https://www.g2.com/categories/crm", "https://g2.com/categories/email", "https://g2.com/products/x",
           "https://zapier.com/p/1", "https://hubspot.com/"]
# Como el día 1: cada dominio aparece en todas las corridas, pero con una sola URL.
SINGLE_URL = ["https://amworldgroup.com/software/best/crm", "https://www.hubspot.com/crm/agencies",
              "https://blog.salesflare.com/best-crm", "https://g2.com/"]


def _arms(engine):
    return [r.arm_code for r in engine.requests]


async def test_probe_clean_case():
    pb_urls = ["https://www.g2.com/products/x", "https://capterra.com/p/1"]
    engine = FakeEngine(lambda i: _rr(*B0_URLS), lambda i: _rr(*pb_urls))
    out = await run_probe(engine, Q1, n=4)
    pb = [r for r in engine.requests if r.arm_code == "PB"]
    assert len(pb) == 4 and all(r.blocked == tuple(block_entries(Source("g2.com", "categories"))) for r in pb)
    assert all(r.query == Q1 for r in pb) and sorted(r.idx for r in pb) == [0, 1, 2, 3]
    assert _arms(engine).count("B0") == 4
    runs = out.pop("runs")
    assert out == {
        "query": Q1, "entry": "g2.com/categories", "domain": "g2.com", "host": "g2.com", "prefix": "categories",
        "b0_entry_runs": 4, "b0_other_paths_runs": 4, "n_per_arm": 4, "failed": 0, "errors": [], "leak_rate": 0.0,
        "same_domain_other_paths_seen": True, "works": True, "verdict": "works",
        "reason": "leak rate 0.0% (at most 2%) and other paths on g2.com still seen; "
                  "the entry was in 4 of 4 B0 runs",
        "cost_usd": pytest.approx(0.08)}
    # Evidencia por corrida, en orden: en B0 `leaked` dice si la entrada aparecía.
    assert [(r["arm"], r["idx"]) for r in runs] == [("B0", i) for i in range(4)] + [("PB", i) for i in range(4)]
    assert runs[0] == {"arm": "B0", "idx": 0, "ok": True, "urls": B0_URLS, "leaked": True, "error": None}
    assert runs[4] == {"arm": "PB", "idx": 0, "ok": True, "urls": pb_urls, "leaked": False, "error": None}


async def test_probe_leak_case():
    def pb(i):  # fuga en 1 de 4 corridas
        return _rr("https://g2.com/categories/crm", "https://g2.com/products/x") if i == 0 else _rr("https://g2.com/products/x")

    out = await run_probe(FakeEngine(lambda i: _rr(*B0_URLS), pb), Q1, n=4)
    assert out["leak_rate"] == 0.25 and out["same_domain_other_paths_seen"] is True
    assert out["works"] is False and out["verdict"] == "does_not_work"
    assert out["reason"] == "leak rate 25.0% is above 2%; the entry was in 4 of 4 B0 runs"
    assert [r["leaked"] for r in out["runs"] if r["arm"] == "PB"] == [True, False, False, False]


async def test_probe_no_leak_and_no_other_paths_is_inconclusive_not_does_not_work():
    out = await run_probe(FakeEngine(lambda i: _rr(*B0_URLS), lambda i: _rr("https://capterra.com/p/1")), Q1, n=3)
    assert out["leak_rate"] == 0.0 and out["same_domain_other_paths_seen"] is False
    assert out["works"] is None and out["verdict"] == "inconclusive"
    assert out["reason"] == ("leak rate 0.0% (at most 2%) but no other path on g2.com seen in the blocked runs, so "
                             "blocking the path cannot be told apart from blocking the whole host (other paths of "
                             "that host were in 3 of 3 B0 runs); the entry was in 3 of 3 B0 runs")


async def test_probe_leak_means_does_not_work_even_without_other_paths():
    out = await run_probe(FakeEngine(lambda i: _rr(*B0_URLS), lambda i: _rr("https://g2.com/categories/crm")), Q1, n=3)
    assert out["same_domain_other_paths_seen"] is False and out["leak_rate"] == 1.0
    assert out["works"] is False and out["verdict"] == "does_not_work"


async def test_probe_entry_never_seen_in_b0_is_inconclusive():
    # --entry que nunca salió en B0: la tasa de fuga 0 lo es por construcción, no prueba nada.
    b0 = lambda i: _rr("https://blog.x.com/news/1", "https://blog.x.com/guides/1")  # noqa: E731
    pb = lambda i: _rr("https://blog.x.com/news/2")  # noqa: E731
    out = await run_probe(FakeEngine(b0, pb), Q1, n=3, entry=Source("blog.x.com", "other"))
    assert out["b0_entry_runs"] == 0 and out["b0_other_paths_runs"] == 3
    assert out["leak_rate"] == 0.0 and out["same_domain_other_paths_seen"] is True
    assert out["works"] is None and out["verdict"] == "inconclusive"
    assert out["reason"] == "the entry never appeared in the baseline runs, so a zero leak rate is not evidence"


async def test_probe_prefers_the_pair_where_entry_and_other_paths_are_both_frequent():
    # blog.a.com/best sale siempre pero su otra ruta casi nunca (min 1); b.com/docs y b.com/news salen en 2 de 3.
    def b0(i):
        urls = ["https://blog.a.com/best/1"]
        if i == 0:
            urls.append("https://blog.a.com/other/1")
        if i < 2:
            urls += ["https://b.com/docs/1", "https://b.com/news/1"]
        return _rr(*urls)

    engine = FakeEngine(b0, lambda i: _rr("https://b.com/news/2"))
    out = await run_probe(engine, Q1, n=3)
    assert out["entry"] == "b.com/docs" and out["b0_entry_runs"] == 2 and out["b0_other_paths_runs"] == 2
    assert out["verdict"] == "works"


async def test_probe_entry_choice_ties_prefer_more_entry_runs_then_alphabetical():
    # a.com/x: entrada 3, otra 1 -> min 1. b.com/p: entrada 1, otra 3 -> min 1, menos corridas con la entrada.
    # c.com/m y c.com/n: entrada 2 y otra 2 -> min 2: gana c.com/m (alfabético); a.com/x pierde por min.
    def b0(i):
        urls = ["https://a.com/x/1"]
        if i == 0:
            urls.append("https://a.com/y/1")
        if i == 0:
            urls.append("https://b.com/p/1")
        else:
            urls.append("https://b.com/q/1")
        if i < 2:
            urls += ["https://c.com/m/1", "https://c.com/n/1"]
        return _rr(*urls)

    out = await run_probe(FakeEngine(b0, lambda i: _rr("https://c.com/n/2")), Q1, n=3)
    assert out["entry"] == "c.com/m"

    # Mismo min (1) en z.com/x (entrada 3) y b.com/q (entrada 2): gana el de más corridas con la entrada, aunque z.com vaya después.
    def b0_tie(i):
        urls = ["https://z.com/x/1"]
        if i == 0:
            urls.append("https://z.com/y/1")
        if i < 2:
            urls.append("https://b.com/q/1")
        if i == 0:
            urls.append("https://b.com/p/1")
        return _rr(*urls)

    out = await run_probe(FakeEngine(b0_tie, lambda i: _rr("https://z.com/y/2")), Q1, n=3)
    assert out["entry"] == "z.com/x" and out["b0_entry_runs"] == 3 and out["b0_other_paths_runs"] == 1


async def test_probe_without_a_qualifying_domain_is_inconclusive_and_runs_no_blocked_half():
    engine = FakeEngine(lambda i: _rr(*SINGLE_URL), lambda i: _rr())
    out = await run_probe(engine, Q1, n=3)
    assert _arms(engine) == ["B0"] * 3  # la mitad bloqueada no se corre: no se gasta más
    assert out["verdict"] == "inconclusive" and out["works"] is None
    assert (out["entry"], out["domain"], out["host"], out["prefix"], out["b0_entry_runs"],
            out["b0_other_paths_runs"]) == (None,) * 6
    assert out["leak_rate"] is None and out["same_domain_other_paths_seen"] is None
    assert out["reason"] == ("no domain in the B0 results shows 2 different paths on the same host; "
                             "choose an entry with --entry HOST/PREFIX")
    assert out["cost_usd"] == pytest.approx(0.03) and all(r["leaked"] is None for r in out["runs"])


async def test_probe_prefers_a_qualifying_domain_over_a_more_frequent_single_url_one():
    def b0(i):
        urls = ["https://top.com/only/page"]  # en todas las corridas, siempre la misma URL
        if i < 2:
            urls += ["https://blog.x.com/guides/1", "https://blog.x.com/news/1"]
        return _rr(*urls)

    engine = FakeEngine(b0, lambda i: _rr("https://blog.x.com/news/2"))
    out = await run_probe(engine, Q1, n=3)
    assert (out["domain"], out["host"], out["prefix"], out["entry"]) == ("x.com", "blog.x.com", "guides",
                                                                          "blog.x.com/guides")
    assert {r.blocked for r in engine.requests if r.arm_code == "PB"} == {("blog.x.com/guides",)}
    assert out["b0_entry_runs"] == 2 and out["verdict"] == "works"


async def test_probe_needs_two_paths_on_the_same_host():
    # x.com es más frecuente y tiene dos rutas, pero en hosts distintos: bloquear una no deja otra que ver
    # en ese host. y.com tiene dos en el mismo host.
    def b0(i):
        urls = ["https://x.com/a/1", "https://blog.x.com/b/1"]
        return _rr(*urls, "https://y.com/c/1", "https://y.com/d/1") if i == 0 else _rr(*urls)

    out = await run_probe(FakeEngine(b0, lambda i: _rr("https://y.com/d/2")), Q1, n=2)
    assert out["entry"] == "y.com/c" and out["b0_entry_runs"] == 1


async def test_probe_domain_and_prefix_count_once_per_run_and_break_ties_alphabetically():
    # g2.com: muchas URLs en una sola corrida; a.com y b.com en 2 corridas cada una -> gana a.com (alfabético).
    # Dentro de a.com, docs aparece 3 veces pero en 1 corrida y blog en 2 corridas -> gana blog.
    def b0(i):
        if i == 0:
            return _rr("https://g2.com/x/1", "https://g2.com/x/2", "https://g2.com/y/1", "https://a.com/docs/1",
                       "https://a.com/docs/2", "https://a.com/docs/3", "https://a.com/blog/1")
        if i == 1:
            return _rr("https://b.com/blog/1", "https://b.com/news/1", "https://a.com/blog/2")
        return _rr("https://b.com/blog/2")

    out = await run_probe(FakeEngine(b0, lambda i: _rr("https://a.com/docs/4")), Q1, n=3)
    assert (out["domain"], out["prefix"], out["entry"]) == ("a.com", "blog", "a.com/blog")


async def test_probe_prefix_uses_host_without_www_and_breaks_ties_alphabetically():
    b0 = lambda i: _rr("https://www.g2.com/zeta/1", "https://g2.com/alpha/1", "https://g2.com/", "https://g2.com")  # noqa: E731
    out = await run_probe(FakeEngine(b0, lambda i: _rr("https://g2.com/zeta/2")), Q1, n=2)
    assert out["prefix"] == "alpha" and out["entry"] == "g2.com/alpha" and out["host"] == "g2.com"


async def test_probe_skips_domains_without_paths():
    b0 = lambda i: _rr("https://g2.com/", "https://g2.com", "https://zapier.com/apps/crm", "https://zapier.com/blog/x")  # noqa: E731
    out = await run_probe(FakeEngine(b0, lambda i: _rr("https://g2.com/")), Q1, n=2)
    assert out["domain"] == "zapier.com" and out["entry"] == "zapier.com/apps"


async def test_probe_other_paths_count_only_on_the_blocked_host():
    b0 = lambda i: _rr("https://blog.x.com/guides/1", "https://blog.x.com/news/1", "https://www.x.com/pricing")  # noqa: E731
    # Si la API bloqueara todo blog.x.com, las páginas de www.x.com seguirían apareciendo: no prueban nada.
    out = await run_probe(FakeEngine(b0, lambda i: _rr("https://www.x.com/pricing", "https://x.com/blog/2")), Q1, n=2)
    assert out["entry"] == "blog.x.com/guides" and out["leak_rate"] == 0.0
    assert out["same_domain_other_paths_seen"] is False and out["verdict"] == "inconclusive"
    out = await run_probe(FakeEngine(b0, lambda i: _rr("https://blog.x.com/news/2")), Q1, n=2)
    assert out["same_domain_other_paths_seen"] is True and out["verdict"] == "works"


async def test_probe_needs_80_percent_of_blocked_runs_ok_for_a_verdict():
    def pb(fails):
        return lambda i: RuntimeError("529 overloaded") if i < fails else _rr("https://g2.com/products/x")

    out = await run_probe(FakeEngine(lambda i: _rr(*B0_URLS), pb(2)), Q1, n=5)  # 3 de 5 = 60 %
    assert out["verdict"] == "inconclusive" and out["works"] is None
    assert out["reason"] == "only 3 of 5 blocked runs succeeded; a verdict needs at least 80%"
    assert out["leak_rate"] == 0.0 and out["same_domain_other_paths_seen"] is True  # la evidencia se guarda igual
    out = await run_probe(FakeEngine(lambda i: _rr(*B0_URLS), pb(1)), Q1, n=5)  # 4 de 5 = 80 %
    assert out["verdict"] == "works" and out["works"] is True


async def test_probe_counts_failed_runs_and_uses_successful_ones_only():
    def b0(i):
        return RuntimeError("boom") if i == 1 else _rr(*B0_URLS)

    def pb(i):
        if i < 2:
            return RuntimeError("boom")
        return _rr("https://g2.com/categories/crm", "https://g2.com/products/x") if i == 2 else _rr("https://g2.com/products/x")

    out = await run_probe(FakeEngine(b0, pb), Q1, n=4)
    assert out["failed"] == 3  # 1 de B0 y 2 de PB
    assert out["errors"] == [{"arm": "B0", "idx": 1, "error": "RuntimeError: boom"},
                             {"arm": "PB", "idx": 0, "error": "RuntimeError: boom"},
                             {"arm": "PB", "idx": 1, "error": "RuntimeError: boom"}]
    assert out["runs"][1] == {"arm": "B0", "idx": 1, "ok": False, "urls": None, "leaked": None,
                              "error": "RuntimeError: boom"}
    assert out["leak_rate"] == 0.5  # 1 de las 2 corridas bloqueadas buenas
    assert out["b0_entry_runs"] == 3 and out["verdict"] == "inconclusive"  # 2 de 4 corridas bloqueadas ok


async def test_probe_every_blocked_run_failing_is_inconclusive():
    def pb(i):
        return ValueError(f"400 invalid blocked_domains {i}")

    out = await run_probe(FakeEngine(lambda i: _rr(*B0_URLS), pb), Q1, n=3)
    assert out["verdict"] == "inconclusive" and out["works"] is None and out["leak_rate"] is None
    assert out["same_domain_other_paths_seen"] is None and out["failed"] == 3
    assert out["reason"] == "every blocked run failed (3 of 3); cannot measure leaks"
    assert out["errors"][0] == {"arm": "PB", "idx": 0, "error": "ValueError: 400 invalid blocked_domains 0"}
    assert out["cost_usd"] == pytest.approx(0.03)


async def test_probe_does_not_count_failed_partial_cost_as_ok():
    err = RuntimeError("late")
    err.partial_cost_usd = 0.5
    out = await run_probe(FakeEngine(lambda i: _rr(*B0_URLS), lambda i: err if i == 0 else _rr("https://g2.com/products/x")),
                          Q1, n=2)
    assert out["cost_usd"] == pytest.approx(0.02 + 0.01 + 0.5)


async def test_probe_every_b0_run_failing_is_inconclusive_without_blocked_runs():
    engine = FakeEngine(lambda i: RuntimeError("401 invalid x-api-key"), lambda i: _rr())
    out = await run_probe(engine, Q1, n=3)
    assert _arms(engine) == ["B0"] * 3
    assert out["verdict"] == "inconclusive" and out["works"] is None and out["failed"] == 3
    assert out["reason"] == "every B0 run failed (3 of 3); nothing was blocked"
    assert out["errors"][0] == {"arm": "B0", "idx": 0, "error": "RuntimeError: 401 invalid x-api-key"}
    # Con --entry tampoco: si B0 no funciona, la mitad bloqueada solo gastaría.
    engine = FakeEngine(lambda i: RuntimeError("401 invalid x-api-key"), lambda i: _rr())
    out = await run_probe(engine, Q1, n=2, entry=Source("g2.com", "categories"))
    assert _arms(engine) == ["B0"] * 2 and out["verdict"] == "inconclusive"


async def test_probe_rejects_n_out_of_range():
    for n in (0, 21):
        with pytest.raises(ValueError, match="between 1 and 20"):
            await run_probe(FakeEngine(lambda i: _rr(*B0_URLS), lambda i: _rr()), Q1, n=n)


async def test_probe_limits_concurrency_to_five():
    live = peak = 0

    class Slow:
        async def run(self, req):
            nonlocal live, peak
            live += 1
            peak = max(peak, live)
            await asyncio.sleep(0.01)
            live -= 1
            return _rr(*B0_URLS)

    await run_probe(Slow(), Q1, n=12)
    assert 1 < peak <= 5


def _fake_probe_env(monkeypatch, engine, seen=None):
    def fake_make(s):
        if seen is not None:
            seen["mode"] = s.engine_mode
        return engine

    monkeypatch.setattr(probe_mod, "get_settings", lambda: Settings(_env_file=None, engine_mode="replay"))
    monkeypatch.setattr(probe_mod, "make_engine", fake_make)


def test_probe_main_without_yes_spend_prints_the_plan(monkeypatch, capsys, tmp_path):
    def boom(*a, **k):
        raise AssertionError("no engine and no settings without --yes-spend")

    monkeypatch.setattr(probe_mod, "make_engine", boom)
    monkeypatch.setattr(probe_mod, "get_settings", boom)
    assert probe_mod.main(["--out", str(tmp_path / "p.json")]) == 0
    out = capsys.readouterr().out
    assert "20 runs" in out and f"{20 * COST_RUN_SEARCH:.2f}" in out and "--yes-spend" in out
    assert Q1 in out
    assert not (tmp_path / "p.json").exists()


def test_probe_main_with_yes_spend_prints_the_estimate_first_and_writes_json(monkeypatch, capsys, tmp_path):
    settings = Settings(_env_file=None, engine_mode="replay")
    seen = {}

    def fake_make(s):
        seen["mode"], seen["printed"] = s.engine_mode, capsys.readouterr().out
        return FakeEngine(lambda i: _rr(*B0_URLS), lambda i: _rr("https://g2.com/products/x"))

    monkeypatch.setattr(probe_mod, "get_settings", lambda: settings)
    monkeypatch.setattr(probe_mod, "make_engine", fake_make)
    out = tmp_path / "sub" / "dir" / "p.json"
    assert probe_mod.main(["--yes-spend", "--n", "3", "--out", str(out)]) == 0
    assert seen["mode"] == "live"
    # El estimado se imprime antes de crear el motor, también con --yes-spend.
    assert "6 runs" in seen["printed"] and f"Estimated cost: {6 * COST_RUN_SEARCH:.2f} USD." in seen["printed"]
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["works"] is True and data["verdict"] == "works" and data["n_per_arm"] == 3
    assert data["entry"] == "g2.com/categories" and len(data["runs"]) == 6
    assert "Path blocking WORKS" in capsys.readouterr().out


def test_probe_main_all_blocked_failures_writes_json_and_exits_1(monkeypatch, capsys, tmp_path):
    b0 = lambda i: RuntimeError("500 server") if i == 1 else _rr(*B0_URLS)  # noqa: E731
    _fake_probe_env(monkeypatch, FakeEngine(b0, lambda i: RuntimeError("429 rate limited")))
    out = tmp_path / "p.json"
    assert probe_mod.main(["--yes-spend", "--n", "2", "--out", str(out)]) == 1
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["verdict"] == "inconclusive" and data["works"] is None and data["leak_rate"] is None
    assert [e["error"] for e in data["errors"]] == ["RuntimeError: 500 server"] + ["RuntimeError: 429 rate limited"] * 2
    lines = capsys.readouterr().out.splitlines()
    assert "  failed PB#0: RuntimeError: 429 rate limited" in lines
    # 3 corridas fallaron, pero el mensaje cuenta solo las bloqueadas.
    assert (f"Inconclusive: every blocked run failed (2 of 2); cannot measure leaks. Cost 0.0100 USD. "
            f"Written to {out}") in lines


def test_probe_main_without_a_qualifying_domain_writes_json_and_exits_1(monkeypatch, capsys, tmp_path):
    engine = FakeEngine(lambda i: _rr(*SINGLE_URL), lambda i: _rr())
    _fake_probe_env(monkeypatch, engine)
    out = tmp_path / "p.json"
    assert probe_mod.main(["--yes-spend", "--n", "2", "--out", str(out)]) == 1
    assert _arms(engine) == ["B0", "B0"]
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["verdict"] == "inconclusive" and data["works"] is None and data["entry"] is None
    assert "Inconclusive: no domain in the B0 results shows 2 different paths" in capsys.readouterr().out


def test_probe_main_entry_overrides_the_choice(monkeypatch, capsys, tmp_path):
    engine = FakeEngine(lambda i: _rr(*SINGLE_URL, "https://blog.x.com/guides/1"),
                        lambda i: _rr("https://blog.x.com/news/1"))
    _fake_probe_env(monkeypatch, engine)
    out = tmp_path / "p.json"
    argv = ["--yes-spend", "--n", "2", "--entry", "https://www.Blog.X.com/guides/", "--out", str(out)]
    assert probe_mod.main(argv) == 0
    assert "blocking blog.x.com/guides" in capsys.readouterr().out
    assert {r.blocked for r in engine.requests if r.arm_code == "PB"} == {("blog.x.com/guides",)}
    data = json.loads(out.read_text(encoding="utf-8"))
    assert (data["entry"], data["domain"], data["host"], data["prefix"], data["b0_entry_runs"], data["verdict"]) == (
        "blog.x.com/guides", "x.com", "blog.x.com", "guides", 2, "works")


def _no_probe(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("nothing may run")

    monkeypatch.setattr(probe_mod, "make_engine", boom)
    monkeypatch.setattr(probe_mod, "get_settings", boom)


@pytest.mark.parametrize("n", ["0", "21", "-1", "ten"])
def test_probe_main_rejects_n_out_of_range(monkeypatch, capsys, n):
    _no_probe(monkeypatch)
    with pytest.raises(SystemExit) as e:
        probe_mod.main(["--yes-spend", "--n", n])
    assert e.value.code == 2
    captured = capsys.readouterr()
    assert captured.out == "" and "argument --n" in captured.err  # ni el plan: argparse falla antes


@pytest.mark.parametrize("entry, message", [("g2.com", "has no path"), ("not a domain/x", "Invalid source")])
def test_probe_main_rejects_a_bad_entry(monkeypatch, capsys, entry, message):
    _no_probe(monkeypatch)
    with pytest.raises(SystemExit) as e:
        probe_mod.main(["--yes-spend", "--entry", entry])
    assert e.value.code == 2 and message in capsys.readouterr().err


# --- launch ---

class FakeQueue:
    def __init__(self):
        self.calls = []

    async def enqueue_job(self, *args, **kwargs):
        self.calls.append((args, kwargs))


def _inputs(settings, **over):
    args = dict(query="best crm for agencies?", brand="monday", aliases_text="monday.com", competitors_text="HubSpot",
                sources_text="g2.com", settings=settings)
    args.update(over)
    return validate_experiment_inputs(**args)


@pytest.mark.db
async def test_launch_creates_and_enqueues(store, tmp_path):
    settings = Settings(_env_file=None, engine_mode="replay", engine_model="mdl", search_tool_version="tv",
                        replay_path=str(tmp_path / "demo.jsonl"))  # sin demo.json: los brazos los calcula el pipeline
    inputs = _inputs(settings)
    queue = FakeQueue()
    exp_id, url, recorded = await launch(store=store, queue=queue, settings=settings, inputs=inputs,
                                         base_url="http://x:8000")
    e = await store.get_experiment(exp_id)
    assert url == f"http://x:8000/r/{e['public_token']}"
    assert (e["query"], e["brand"], e["brand_aliases"], e["competitors"], e["sources"]) == (
        "best crm for agencies?", "monday", ["monday.com"], ["HubSpot"], ["g2.com"])
    assert (e["engine_mode"], e["model"], e["tool_version"], e["status"]) == ("replay", "mdl", "tv", "queued")
    assert e["est_cost_usd"] == pytest.approx(inputs.est_cost_usd, abs=1e-4)
    assert e["public_study"] is False  # solo create_study crea experimentos del estudio (R90)
    assert queue.calls == [(("experiment_job", exp_id), {"_job_id": f"exp-{exp_id}"})]
    assert recorded is False and await store.arm_specs(exp_id) == []


class ArmsAtEnqueue(FakeQueue):
    """Anota qué brazos tenía el experimento en el momento de encolarlo."""

    def __init__(self, store):
        super().__init__()
        self.store, self.arms = store, None

    async def enqueue_job(self, *args, **kwargs):
        self.arms = [a.code for a in await self.store.arm_specs(args[1])]
        await super().enqueue_job(*args, **kwargs)


@pytest.mark.db
async def test_launch_applies_the_recorded_arms_before_enqueueing(store, tmp_path):
    arms = [{"code": "B0", "kind": "baseline", "blocked": [], "target": None, "dose": 0, "search": True, "n": 2},
            {"code": "PL:p3.com", "kind": "placebo", "blocked": ["p3.com", "www.p3.com"], "target": "p3.com",
             "dose": None, "search": True, "n": 2}]
    (tmp_path / "demo.json").write_text(json.dumps(
        {"query": "best crm for agencies?", "brand": "monday", "brand_aliases": ["monday.com"],
         "competitors": ["HubSpot"], "sources": ["g2.com"], "arms": arms, "notes": ["nota"]}), encoding="utf-8")
    settings = Settings(_env_file=None, engine_mode="replay", replay_path=str(tmp_path / "demo.jsonl"))
    queue = ArmsAtEnqueue(store)
    exp_id, _, recorded = await launch(store=store, queue=queue, settings=settings, inputs=_inputs(settings),
                                       base_url="http://x:8000")
    assert recorded is True and queue.arms == ["B0", "PL:p3.com"]
    assert (await store.get_experiment(exp_id))["notes"] == ["nota"]


def _no_services(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("nothing may be opened")

    monkeypatch.setattr(launch_mod.Store, "open", boom)
    monkeypatch.setattr(launch_mod, "create_pool", boom)


def test_launch_main_live_without_yes_spend_stops(monkeypatch, capsys):
    monkeypatch.setattr(launch_mod, "get_settings", lambda: Settings(_env_file=None, engine_mode="live"))
    _no_services(monkeypatch)
    assert launch_mod.main(["--query", "best crm for agencies?", "--brand", "monday", "--source", "g2.com"]) == 1
    out = capsys.readouterr().out
    assert "--yes-spend" in out and "USD" in out


def test_launch_main_invalid_source_returns_1(monkeypatch, capsys):
    monkeypatch.setattr(launch_mod, "get_settings", lambda: Settings(_env_file=None, engine_mode="replay"))
    _no_services(monkeypatch)
    assert launch_mod.main(["--query", "best crm for agencies?", "--brand", "monday", "--source", "not a domain"]) == 1
    assert "Invalid source" in capsys.readouterr().out


@pytest.mark.parametrize("mode, recorded, line", [
    ("replay", True, "Using the arms recorded in data/replay/demo.json."),
    ("replay", False, "Not using recorded arms: data/replay/demo.json is missing, has no arms, or has another "
                      "question or sources."),
    ("live", False, None),
])
def test_launch_main_opens_store_and_queue(monkeypatch, capsys, mode, recorded, line):
    settings = Settings(_env_file=None, engine_mode=mode)
    calls, before_launch = [], []

    class FStore:
        async def apply_schema(self): calls.append("schema")
        async def close(self): calls.append("store-closed")

    class FPool(FakeQueue):
        async def aclose(self): calls.append("pool-closed")

    pool = FPool()

    async def fake_open(dsn):
        calls.append(("open", dsn))
        return FStore()

    async def fake_create_pool(rs):
        calls.append("create_pool")
        return pool

    async def fake_launch(*, store, queue, settings, inputs, base_url):
        calls.append(("launch", inputs.brand, inputs.competitors, inputs.sources, inputs.brand_aliases, base_url))
        before_launch.append(capsys.readouterr().out)
        return 7, f"{base_url}/r/tok", recorded

    monkeypatch.setattr(launch_mod, "get_settings", lambda: settings)
    monkeypatch.setattr(launch_mod.Store, "open", fake_open)
    monkeypatch.setattr(launch_mod, "create_pool", fake_create_pool)
    monkeypatch.setattr(launch_mod, "launch", fake_launch)
    argv = ["--query", "best crm for agencies?", "--brand", "monday", "--aliases", "monday.com, Monday CRM",
            "--competitor", "HubSpot", "--competitor", "Salesforce", "--source", "g2.com", "--source", "capterra.com"]
    assert launch_mod.main(argv + (["--yes-spend"] if mode == "live" else [])) == 0
    assert calls == [("open", settings.database_url), "schema", "create_pool",
                     ("launch", "monday", ["HubSpot", "Salesforce"], ["g2.com", "capterra.com"],
                      ["monday.com", "Monday CRM"], "http://localhost:8000"),
                     "pool-closed", "store-closed"]
    # La estimación sale antes de crear y encolar: con --yes-spend, el worker puede empezar a pagar en cuanto se
    # encola (M5).
    assert before_launch == [f"Mode: {mode}. Estimated cost: {estimate_experiment_cost(2):.2f} USD.\n"]
    out = capsys.readouterr().out
    assert out.splitlines()[:2] == ["Experiment 7 queued.", "Report: http://localhost:8000/r/tok"]
    assert "Estimated cost" not in out
    if line:
        assert line in out.splitlines()
    else:  # en vivo los brazos grabados nunca se usan: ni se mencionan
        assert "recorded arms" not in out.lower()


# --- volcado e importación ---

async def _done_experiment(store, *, public=True):
    """Un experimento terminado como los que exporta create_study (`public_study`); su reporte es de mentira."""
    eid, tok = await store.create_experiment(
        query="best crm?", brand="monday", brand_aliases=["monday.com"], competitors=["HubSpot"],
        sources=["g2.com"], engine_mode="live", model="m", tool_version="t", est_cost_usd=9.417, public_study=True)
    await store.add_notes(eid, ["nota uno"])
    await store.save_report(eid, {"verdict": "ok", "effects": [{"source": "g2.com", "delta": 0.25}]})
    await store.set_public(eid, public)
    await store.set_status(eid, "done")
    return eid, tok


@pytest.mark.db
async def test_dump_and_import_roundtrip(store):
    eid, tok = await _done_experiment(store)
    dump = await store.dump_experiment(eid)
    assert set(dump) == {"public_token", "query", "brand", "brand_aliases", "competitors", "sources", "notes",
                         "engine_mode", "model", "tool_version", "est_cost_usd", "report", "is_public",
                         "public_study", "search_country", "created_at", "finished_at"}
    assert dump["public_study"] is True
    assert dump["est_cost_usd"] == pytest.approx(9.417) and isinstance(dump["created_at"], str)
    assert isinstance(dump["finished_at"], str)
    json.dumps(dump)  # serializable

    before = await store.get_experiment(eid)
    await store._execute("DELETE FROM experiment WHERE id = %s", (eid,))
    assert await store.get_experiment_by_token(tok) is None

    assert await store.import_experiment(dump) is True
    e = await store.get_experiment_by_token(tok)
    assert e["status"] == "done" and e["is_public"] is True and e["report"] == before["report"]
    assert e["public_study"] is True
    assert e["notes"] == ["nota uno"] and e["engine_mode"] == "live" and e["est_cost_usd"] == pytest.approx(9.417)
    assert e["created_at"] == before["created_at"] and e["finished_at"] == before["finished_at"]
    assert await store.import_experiment(dump) is False
    assert len(await store.list_experiments()) == 1


@pytest.mark.db
async def test_dump_rejects_unfinished_or_missing(store, exp):
    with pytest.raises(ValueError, match="not done"):
        await store.dump_experiment(exp)
    with pytest.raises(ValueError, match="not found"):
        await store.dump_experiment(9999)
    await store.set_status(exp, "done")  # done pero sin reporte
    with pytest.raises(ValueError, match="report"):
        await store.dump_experiment(exp)


@pytest.mark.db
async def test_import_names_the_missing_key(store):
    eid, _ = await _done_experiment(store)
    dump = await store.dump_experiment(eid)
    del dump["report"]
    with pytest.raises(ValueError, match="report"):
        await store.import_experiment(dump)


@pytest.mark.db
async def test_import_reports_main_on_a_json_array(store, tmp_path, monkeypatch, capsys):
    e1, t1 = await _done_experiment(store)
    e2, t2 = await _done_experiment(store, public=False)
    dumps = [await store.dump_experiment(e1), await store.dump_experiment(e2)]
    await store._execute("DELETE FROM experiment WHERE id = %s", (e1,))  # e2 sigue presente
    f = tmp_path / "reports.json"
    f.write_text(json.dumps(dumps), encoding="utf-8")
    monkeypatch.setattr(import_reports, "get_settings", lambda: Settings(_env_file=None, database_url=TEST_DSN))

    assert await asyncio.to_thread(import_reports.main, [str(f)]) == 0
    assert "Imported 1 of 2 (1 already present)" in capsys.readouterr().out
    assert (await store.get_experiment_by_token(t1))["is_public"] is True
    assert (await store.get_experiment_by_token(t2))["is_public"] is False


@pytest.mark.db
async def test_import_reports_validates_everything_before_inserting(store, tmp_path, monkeypatch, capsys):
    eid, tok = await _done_experiment(store)
    good = await store.dump_experiment(eid)
    await store._execute("DELETE FROM experiment WHERE id = %s", (eid,))
    bad = dict(good, public_token="otro")
    del bad["query"]
    f = tmp_path / "reports.json"
    f.write_text(json.dumps([good, bad]), encoding="utf-8")
    monkeypatch.setattr(import_reports, "get_settings", lambda: Settings(_env_file=None, database_url=TEST_DSN))

    assert await asyncio.to_thread(import_reports.main, [str(f)]) == 1
    assert "query" in capsys.readouterr().out
    assert await store.get_experiment_by_token(tok) is None  # el bueno tampoco se insertó


@pytest.mark.db
@pytest.mark.parametrize("public_study", [False, None, "true"])
async def test_import_refuses_a_dump_that_is_not_from_the_study(store, tmp_path, monkeypatch, capsys, public_study):
    # El archivo de --export va al repo público y solo lleva experimentos del estudio (R90): uno sin public_study en
    # true no entra, y con él no entra ninguno.
    eid, tok = await _done_experiment(store)
    good = await store.dump_experiment(eid)
    await store._execute("DELETE FROM experiment WHERE id = %s", (eid,))
    bad = dict(good, public_token="otro", public_study=public_study)
    with pytest.raises(ValueError, match="dump key 'public_study' must be true"):
        await store.import_experiment(bad)
    f = tmp_path / "reports.json"
    f.write_text(json.dumps([good, bad]), encoding="utf-8")
    monkeypatch.setattr(import_reports, "get_settings", lambda: Settings(_env_file=None, database_url=TEST_DSN))
    assert await asyncio.to_thread(import_reports.main, [str(f)]) == 1
    assert "dump #1: dump key 'public_study' must be true" in capsys.readouterr().out
    assert await store.list_experiments() == []


def test_import_reports_rejects_a_non_array(tmp_path, capsys):
    f = tmp_path / "r.json"
    f.write_text("{}", encoding="utf-8")
    assert import_reports.main([str(f)]) == 1
    assert "array" in capsys.readouterr().out


# --- seed_feedback y la purga del tablero ---

# §5.7 de la spec: título → (descripción, estado sin --shipped).
SEEDED_IDEAS = {
    "Test a second AI model": ("Run the same experiment on a second model from another AI developer.", "in_progress"),
    "Test Gemini and Google AI Mode": ("See which sources move Google's AI answers.", "under_review"),
    "Compare engines side by side": ("The same sources, tested on two AIs in one report.", "under_review"),
    "Measure a competitor's sources": ("See which sites carry a rival's recommendation.", "planned"),
    "Automatic re-test every quarter": ("Get alerted if a source stops mattering.", "under_review"),
    "Test more questions at once": ("Run several buying questions in one experiment.", "under_review"),
    "Test pages, not just domains": ("Block one G2 page or one article instead of the whole site.", "under_review"),
    "Export the report to PDF": ("A version you can send to your boss.", "planned"),
}
SHIPPED = ["Export the report to PDF", "Measure a competitor's sources"]


@pytest.mark.db
@pytest.mark.parametrize("shipped", [False, True])
async def test_seed_feedback_is_idempotent(store, monkeypatch, capsys, shipped):
    monkeypatch.setattr(seed_feedback_mod, "get_settings", lambda: Settings(_env_file=None, database_url=TEST_DSN))
    argv = ["--yes"] + [arg for title in SHIPPED if shipped for arg in ("--shipped", title)]

    assert await asyncio.to_thread(seed_feedback_mod.main, argv) == 0
    assert "Added 8 of 8 ideas (0 already present)" in capsys.readouterr().out
    assert await asyncio.to_thread(seed_feedback_mod.main, argv) == 0
    assert "Added 0 of 8 ideas (8 already present)" in capsys.readouterr().out

    rows = await store._fetchall(
        "SELECT title, body, email, status, from_team, consent_text, ip_hash, approved_at FROM feedback_idea")
    expected = {t: (body, "shipped" if shipped and t in SHIPPED else status)
                for t, (body, status) in SEEDED_IDEAS.items()}
    assert {r["title"]: (r["body"], r["status"]) for r in rows} == expected and len(rows) == 8
    assert all(r["from_team"] and r["approved_at"] is not None for r in rows)
    assert all(r["email"] is r["consent_text"] is r["ip_hash"] is None for r in rows)
    ideas = await store.public_ideas()
    assert len(ideas) == 8 and all(i["votes"] == 0 for i in ideas)


@pytest.mark.db
async def test_seed_feedback_renames_the_old_second_model_idea(store):
    # Un tablero sembrado antes del cambio tiene la idea con el título viejo, con votos y estado.
    old = await store.add_idea(title="Test ChatGPT too", body="old body", email=None, consent_text=None,
                               ip_hash=None, from_team=True, status="in_progress")
    await store.toggle_vote(old, "voter-1")
    assert await seed_feedback_mod.seed(store, set()) == 7
    titles = [r["title"] for r in await store._fetchall("SELECT title FROM feedback_idea")]
    assert "Test ChatGPT too" not in titles and titles.count("Test a second AI model") == 1 and len(titles) == 8
    idea = await store.idea(old)
    assert idea["title"] == "Test a second AI model" and idea["status"] == "in_progress"
    assert idea["body"] == SEEDED_IDEAS["Test a second AI model"][0]
    assert {i["title"]: i["votes"] for i in await store.public_ideas()}["Test a second AI model"] == 1


def test_seed_feedback_without_yes_prints_the_plan_and_touches_no_database(monkeypatch, capsys):
    def boom(*a, **k):
        raise AssertionError("must not open the store")

    monkeypatch.setattr(seed_feedback_mod.Store, "open", boom)
    assert seed_feedback_mod.main(["--shipped", "Export the report to PDF"]) == 0
    out = capsys.readouterr().out
    assert "shipped: Export the report to PDF" in out and "planned: Measure a competitor's sources" in out
    assert "in_progress: Test a second AI model" in out and "--yes" in out


def test_seed_feedback_rejects_a_shipped_title_it_does_not_seed(capsys):
    with pytest.raises(SystemExit) as e:
        seed_feedback_mod.main(["--yes", "--shipped", "Export to PDF"])
    assert e.value.code == 2 and "Export to PDF" in capsys.readouterr().err


def test_seed_feedback_has_no_forbidden_words():
    texts = [seed_feedback_mod.__doc__ or ""] + [t + " " + body for t, body, _ in seed_feedback_mod.IDEAS]
    assert {t: (body, status) for t, body, status in seed_feedback_mod.IDEAS} == SEEDED_IDEAS
    source = (ROOT / "scripts" / "seed_feedback.py").read_text(encoding="utf-8").lower()
    assert not [word for word in FORBIDDEN if word in source or word in " ".join(texts).lower()]


def test_purge_script_covers_feedback():
    statements = re.findall(r'"((?:UPDATE|DELETE) [^"]+)"', (ROOT / "scripts" / "purge_waitlist.sh").read_text())
    (clear,) = [s for s in statements
                if s.startswith("UPDATE feedback_idea SET email = NULL, consent_text = NULL, ip_hash = NULL ")]
    (rejected,) = [s for s in statements if s.startswith("DELETE FROM feedback_idea WHERE status = 'rejected'")]
    assert "WHERE (email IS NOT NULL OR ip_hash IS NOT NULL) AND created_at < now() - interval '12 months'" in clear
    assert "created_at < now() - interval '30 days'" in rejected
    (votes,) = [s for s in statements if s.startswith("UPDATE feedback_vote SET voter_hash = ")]
    assert "created_at < now() - interval '12 months'" in votes and "NOT LIKE 'expired:%'" in votes
