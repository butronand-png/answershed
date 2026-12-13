import asyncio
import json

import pytest

import scripts.export_replay as export_mod
from app.arms import CONTROL_BLOCK, baseline_arms
from app.config import Settings
from app.engine import ReplayEngine, RunRequest, RunResult
from app.pricing import Usage
from scripts.export_replay import export_replay
from tests.conftest import TEST_DSN

pytestmark = pytest.mark.db


def _result(text: str, cost: float = 0.0152) -> RunResult:
    return RunResult(
        text=text, results=[{"search": 0, "pos": 0, "url": "https://g2.com/x", "domain": "g2.com", "title": "ñ"}],
        cited=[{"url": "https://g2.com/x", "domain": "g2.com", "title": "ñ"}],
        usage=Usage(1000, 100, 1), cost_usd=cost, stop_reason="end_turn", search_errors=["too_many_requests"])


async def test_export_replay_roundtrip(store, exp, tmp_path):
    await store.ensure_arms(exp, baseline_arms(3, 1))  # la corrida de SB queda pendiente: no se exporta
    brands = [{"brand": "monday", "label": "recommended"}]
    await store.finish_run(f"{exp}|B0|0", _result("primera ñandú"), brands, 0.0004)
    await store.finish_run(f"{exp}|B0|1", _result("segunda"), [{"brand": "hubspot", "label": "conditional"}], 0.0)
    await store.fail_run(f"{exp}|B0|2", "boom", 0.01)
    await store.add_notes(exp, ["nota"])
    await store.set_status(exp, "done")
    out = tmp_path / "demo.jsonl"

    assert await export_replay(store, exp, out) == 2

    lines = out.read_text(encoding="utf-8").split("\n")
    assert len(lines) == 3 and lines[2] == ""  # dos registros y el salto final
    first = json.loads(lines[0])
    assert first["query"] == "best crm?" and first["arm_code"] == "B0" and first["idx"] == 0
    assert first["result"]["usage"] == {"input_tokens": 1000, "output_tokens": 100, "searches": 1}
    assert first["result"]["search_errors"] == ["too_many_requests"]
    assert first["result"]["cost_usd"] == pytest.approx(0.0156)

    engine = ReplayEngine.from_jsonl(out)
    r0 = await engine.run(RunRequest("best crm?", "B0", 0))
    r1 = await engine.run(RunRequest("best crm?", "B0", 1))
    assert (r0.text, r0.brands) == ("primera ñandú", brands)
    assert (r1.text, r1.brands) == ("segunda", [{"brand": "hubspot", "label": "conditional"}])
    assert r0.results[0]["url"] == "https://g2.com/x" and r0.cited and r0.stop_reason == "end_turn"
    # la corrida fallida no se exportó: el idx 2 da vuelta a la primera grabación (módulo 2)
    assert (await engine.run(RunRequest("best crm?", "B0", 2))).text == "primera ñandú"

    # demo.json: las entradas, los brazos tal como se crearon (B0 y SB incluidos) y las notas.
    assert json.loads((tmp_path / "demo.json").read_text(encoding="utf-8")) == {
        "query": "best crm?", "brand": "monday", "brand_aliases": ["monday.com"],
        "competitors": ["HubSpot"], "sources": ["g2.com"],
        "arms": [{"code": "B0", "kind": "baseline", "blocked": list(CONTROL_BLOCK), "target": None, "dose": 0,
                  "search": True, "n": 3},
                 {"code": "SB", "kind": "no_search", "blocked": [], "target": None, "dose": None, "search": False,
                  "n": 1}],
        "notes": ["nota"]}


async def test_export_replay_survives_unicode_line_separators(store, exp, tmp_path):
    odd = "uno\u2028dos\u2029tres\u0085cuatro"
    await store.ensure_arms(exp, baseline_arms(1, 0)[:1])
    res = _result(odd)
    res.results[0]["title"] = odd
    await store.finish_run(f"{exp}|B0|0", res, [{"brand": "monday", "label": "recommended"}], 0.0)
    await store.set_status(exp, "done")
    out = tmp_path / "demo.jsonl"

    assert await export_replay(store, exp, out) == 1

    assert out.read_bytes().isascii()  # escapes \uXXXX: ningún separador de línea crudo en el archivo
    r = await ReplayEngine.from_jsonl(out).run(RunRequest("best crm?", "B0", 0))
    assert r.text == odd and r.results[0]["title"] == odd


async def test_export_replay_missing_experiment(store, tmp_path):
    with pytest.raises(ValueError, match="999"):
        await export_replay(store, 999, tmp_path / "x.jsonl")


async def _two_ok_runs(store, exp, *, done=True):
    await store.ensure_arms(exp, baseline_arms(2, 0)[:1])
    for i in range(2):
        await store.finish_run(f"{exp}|B0|{i}", _result(f"r{i}"), [{"brand": "monday", "label": "recommended"}], 0.0)
    if done:
        await store.set_status(exp, "done")


async def test_export_replay_refuses_an_unfinished_experiment(store, exp, tmp_path):
    await _two_ok_runs(store, exp, done=False)
    with pytest.raises(ValueError, match=f"experiment {exp} is not done"):
        await export_replay(store, exp, tmp_path / "demo.jsonl")
    assert list(tmp_path.iterdir()) == []


async def test_export_replay_refuses_an_experiment_without_ok_runs(store, exp, tmp_path):
    await store.ensure_arms(exp, baseline_arms(2, 0)[:1])
    await store.fail_run(f"{exp}|B0|0", "boom")
    await store.set_status(exp, "done")
    with pytest.raises(ValueError, match=f"experiment {exp} has no ok runs"):
        await export_replay(store, exp, tmp_path / "demo.jsonl")
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("name", ["demo.json", "demo.txt", "demo"])
async def test_export_replay_requires_a_jsonl_output(store, exp, tmp_path, name):
    await _two_ok_runs(store, exp)
    with pytest.raises(ValueError, match=r"\.jsonl"):
        await export_replay(store, exp, tmp_path / name)
    assert list(tmp_path.iterdir()) == []


async def test_export_replay_failure_while_building_leaves_no_file(store, exp, tmp_path, monkeypatch):
    await _two_ok_runs(store, exp)
    real, calls = RunResult.to_json, []

    def flaky(self):
        calls.append(1)
        if len(calls) == 2:
            raise RuntimeError("bad run")
        return real(self)

    monkeypatch.setattr(RunResult, "to_json", flaky)
    with pytest.raises(RuntimeError, match="bad run"):
        await export_replay(store, exp, tmp_path / "demo.jsonl")
    assert list(tmp_path.iterdir()) == []  # ni una grabación a medias ni temporales


async def test_export_replay_failure_while_renaming_keeps_the_old_files(store, exp, tmp_path, monkeypatch):
    await _two_ok_runs(store, exp)
    out = tmp_path / "demo.jsonl"
    out.write_text("old recording\n", encoding="utf-8")
    (tmp_path / "demo.json").write_text("old inputs\n", encoding="utf-8")

    def boom(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr("os.replace", boom)
    with pytest.raises(OSError, match="disk full"):
        await export_replay(store, exp, out)
    assert out.read_text(encoding="utf-8") == "old recording\n"
    assert (tmp_path / "demo.json").read_text(encoding="utf-8") == "old inputs\n"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["demo.json", "demo.jsonl"]  # sin temporales


@pytest.mark.parametrize("case", ["missing", "not_done", "no_ok_runs", "json_output"])
async def test_export_replay_main_exits_1_and_writes_nothing(store, exp, tmp_path, monkeypatch, capsys, case):
    monkeypatch.setattr(export_mod, "get_settings", lambda: Settings(_env_file=None, database_url=TEST_DSN))
    exp_id, out = exp, tmp_path / "demo.jsonl"
    if case == "missing":
        exp_id, message = 999, "experiment 999 not found"
    elif case == "not_done":
        await _two_ok_runs(store, exp, done=False)
        message = f"experiment {exp} is not done (status 'queued')"
    elif case == "no_ok_runs":
        await store.set_status(exp, "done")
        message = f"experiment {exp} has no ok runs to export"
    else:
        await _two_ok_runs(store, exp)
        out, message = tmp_path / "demo.json", "the output must be a .jsonl file"

    assert await asyncio.to_thread(export_mod.main, [str(exp_id), str(out)]) == 1
    assert message in capsys.readouterr().out
    assert list(tmp_path.iterdir()) == []


async def test_export_replay_main_writes_both_files(store, exp, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(export_mod, "get_settings", lambda: Settings(_env_file=None, database_url=TEST_DSN))
    await _two_ok_runs(store, exp)
    out = tmp_path / "sub" / "demo.jsonl"
    assert await asyncio.to_thread(export_mod.main, [str(exp), str(out)]) == 0
    assert capsys.readouterr().out == f"Wrote 2 runs to {out} and the inputs to {out.with_name('demo.json')}\n"
    assert sorted(p.name for p in out.parent.iterdir()) == ["demo.json", "demo.jsonl"]
    assert {p.stat().st_mode & 0o777 for p in out.parent.iterdir()} == {0o644}


async def test_export_replay_writes_demo_json_next_to_any_jsonl(store, exp, tmp_path):
    await _two_ok_runs(store, exp)
    assert await export_replay(store, exp, tmp_path / "recording.jsonl") == 2
    # Siempre `demo.json`: es el nombre que busca app.demo.demo_path junto al archivo de replay.
    assert sorted(p.name for p in tmp_path.iterdir()) == ["demo.json", "recording.jsonl"]
