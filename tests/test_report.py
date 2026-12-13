import csv
import io
import json
import math
from datetime import datetime, timezone

import pytest

from app.domains import registrable_domain
from app.extract import AliasMap
from app.report import (LABEL_MOVES, LABEL_NONE, LABEL_POSSIBLE, RUNS_CSV_COLUMNS, _label, build_report, leader_brand,
                        pct, runs_csv)
from app.stats import spearman


def run(code, kind, i, brands, domains=(), target=None, dose=None, search=True, stop="end_turn", blocked=()):
    return {"key": f"1|{code}|{i}", "idx": i, "status": "ok", "code": code, "kind": kind, "target": target,
            "dose": dose, "search": search, "blocked": list(blocked), "text": "t", "cited": [],
            "results": [{"url": f"https://{d}/x", "domain": d} for d in domains],
            "brands": [{"brand": b, "label": "recommended", "rank": j + 1} for j, b in enumerate(brands)],
            "searches": 1 if search else 0, "stop_reason": stop, "cost_usd": 0.0165}


def scenario():
    rs = []
    for i in range(40):   # B0: monday 33/40, hubspot 38/40; g2 en 30 corridas, reddit 20, capterra 10, zapier 5
        doms = [d for d, m in (("g2.com", 30), ("reddit.com", 20), ("capterra.com", 10), ("zapier.com", 5)) if i < m]
        rs.append(run("B0", "baseline", i, (["hubspot"] if i < 38 else []) + (["monday"] if i < 33 else []), doms, dose=0))
    for i in range(20):
        rs.append(run("SB", "no_search", i, (["hubspot"] if i < 18 else []) + (["monday"] if i < 2 else []), search=False))
    for src, k in (("g2.com", 4), ("capterra.com", 19), ("reddit.com", 24), ("nobody.example", 25)):
        for i in range(30):
            rs.append(run(f"SRC:{src}", "source", i, ["monday"] if i < k else [], target=src, blocked=[src, f"www.{src}"]))
    for code, kind, k in (("PL:placebo-a.com", "placebo", 25), ("PL:placebo-b.com", "placebo", 25),
                          ("P16", "placebo_dose", 24)):
        for i in range(30):
            rs.append(run(code, kind, i, ["monday"] if i < k else []))
    for dose, (kh, km) in zip((2, 4, 8, 16), ((30, 25), (28, 15), (25, 10), (20, 5))):
        for i in range(30):
            rs.append(run(f"D{dose}", "dose", i, (["hubspot"] if i < kh else []) + (["monday"] if i < km else []), dose=dose))
    return rs


def with_raws(runs, brand, raws):
    """Escribe en las menciones de `brand` de las corridas de B0 su `raw` (cómo lo escribió Claude), una forma por
    corrida y en orden; las menciones que sobran se quedan sin `raw`."""
    forms = iter(raws)
    for x in runs:
        if x["code"] != "B0":
            continue
        for item in x["brands"] or []:
            if item["brand"] == brand and (raw := next(forms, None)) is not None:
                item["raw"] = raw
    return runs


EXP = {"query": "best crm for agencies?", "brand": "monday", "competitors": ["HubSpot"],
       "sources": ["g2.com", "capterra.com", "reddit.com", "nobody.example"], "notes": [],
       "model": "claude-haiku-5-5", "tool_version": "web_search_20260318",
       "created_at": datetime(2026, 12, 12, tzinfo=timezone.utc)}
AL = AliasMap.for_experiment("monday", [], ["HubSpot"])


def test_source_effects_labels_and_ranks():
    r = build_report(EXP, scenario(), aliases=AL)
    s = {x["source"]: x for x in r["sources"]}
    assert s["g2.com"]["diff"] == pytest.approx(-0.6917, abs=1e-4)
    assert (s["g2.com"]["diff_lo"], s["g2.com"]["diff_hi"]) == pytest.approx((-0.8104, -0.4735), abs=1e-4)
    assert s["g2.com"]["label"] == LABEL_MOVES
    assert s["capterra.com"]["q"] == pytest.approx(0.1960, abs=1e-3) and s["capterra.com"]["label"] == LABEL_POSSIBLE
    assert s["reddit.com"]["label"] == s["nobody.example"]["label"] == LABEL_NONE
    assert [s[k]["freq_rank"] for k in ("g2.com", "reddit.com", "capterra.com", "nobody.example")] == [1, 2, 3, None]
    assert r["sources"][0]["source"] == "g2.com" and r["mode"] == "client"


def test_brands_and_leader():
    r = build_report(EXP, scenario(), aliases=AL)
    b = {x["brand"]: x for x in r["brands"]}
    assert b["hubspot"]["is_leader"] and b["monday"]["is_client"]
    assert (b["monday"]["b0"]["lo"], b["monday"]["b0"]["hi"]) == pytest.approx((0.6805, 0.9125), abs=1e-4)
    assert b["monday"]["sb"]["rate"] == pytest.approx(0.1)
    assert pct(b["monday"]["b0"]["rate"]) == "83%"


def test_dose_curve_trend():
    series = {x["brand"]: x for x in build_report(EXP, scenario(), aliases=AL)["dose"]["series"]}
    assert series["monday"]["trend_p"] == pytest.approx(2.793e-10, rel=1e-2)
    assert series["hubspot"]["trend_p"] == pytest.approx(1.293e-5, rel=1e-2)
    assert [p["dose"] for p in series["monday"]["points"]] == [0, 2, 4, 8, 16]


def test_freq_vs_causal_placebos_quality():
    r = build_report(EXP, scenario(), aliases=AL)
    assert r["freq_vs_causal"] == {"spearman": pytest.approx(0.5), "spearman_none": None, "top_causal": "g2.com",
                                   "top_causal_freq_rank": 1, "top_causal_freq_tied": False}
    s = {x["source"]: x for x in r["sources"]}  # las corridas de B0 que recuperaron cada fuente, de 40
    assert [s[k]["b0_runs"] for k in ("g2.com", "reddit.com", "capterra.com", "nobody.example")] == [30, 20, 10, 0]
    assert r["n_b0"] == 40 and not any(x["freq_tied"] for x in r["sources"])
    pl = {p["arm"]: p for p in r["placebos"]}
    assert pl["PL:placebo-a.com"]["diff"] == pytest.approx(0.0083, abs=1e-4)
    assert pl["P16"]["diff"] == pytest.approx(-0.025, abs=1e-4)
    assert r["quality"]["alerts"] == [] and r["quality"]["search_rate"] == 1.0


def test_leak_and_truncation_alerts():
    rs = scenario()
    leaky = next(x for x in rs if x["code"] == "SRC:g2.com")
    leaky["results"] = [{"url": "https://www.g2.com/categories/crm", "domain": "g2.com"}]
    for x in [x for x in rs if x["code"] == "B0"]:   # 40 de 390 corridas = 10 % > 5 %
        x["stop_reason"] = "max_tokens"
    alerts = build_report(EXP, rs, aliases=AL)["quality"]["alerts"]
    assert any("SRC:g2.com" in a for a in alerts) and any("truncated" in a for a in alerts)


def test_brand_absent_in_baseline():
    exp = {**EXP, "brand": "pipedrive"}
    r = build_report(exp, scenario(), aliases=AliasMap.for_experiment("pipedrive", [], ["HubSpot"]))
    assert r["brand_absent"] is True


# --- pruebas adicionales ---

def test_arm_with_only_errors_has_no_data_and_does_not_shift_q():
    base = {x["source"]: x for x in build_report(EXP, scenario(), aliases=AL)["sources"]}
    rs = scenario()
    for i in range(5):
        x = run("SRC:ghost.example", "source", i, [], target="ghost.example", blocked=["ghost.example"])
        x["status"] = "error"
        x["results"] = None
        x["brands"] = None
        rs.append(x)
    exp = {**EXP, "sources": [*EXP["sources"], "ghost.example"]}
    r = build_report(exp, rs, aliases=AL)
    s = {x["source"]: x for x in r["sources"]}
    ghost = s["ghost.example"]
    assert ghost["n"] == 0 and ghost["label"] == LABEL_NONE
    assert ghost["diff"] is None and ghost["diff_lo"] is None and ghost["diff_hi"] is None
    assert ghost["p"] is None and ghost["q"] is None and ghost["rate"] == 0.0
    assert r["sources"][-1]["source"] == "ghost.example"
    for k in base:
        assert s[k]["q"] == pytest.approx(base[k]["q"])
    assert r["quality"]["error_rate"] == pytest.approx(5 / (len(scenario()) + 5))
    json.dumps(r, allow_nan=False)


def test_study_mode_without_sources():
    r = build_report({**EXP, "sources": []}, scenario(), aliases=AL)
    assert r["mode"] == "study"


def test_single_dose_series_when_target_is_leader():
    rs = scenario()
    # monday pasa a ser el líder en B0: hubspot deja de recomendarse
    for x in rs:
        if x["code"] == "B0":
            x["brands"] = [b for b in x["brands"] if b["brand"] != "hubspot"]
    r = build_report(EXP, rs, aliases=AL)
    assert [s["brand"] for s in r["dose"]["series"]] == ["monday"]
    assert r["dose"]["series"][0]["role"] == "client"
    b = {x["brand"]: x for x in r["brands"]}
    assert b["monday"]["is_client"] and b["monday"]["is_leader"]


def test_label_thresholds():
    assert _label(0.0999, 0.0) == LABEL_MOVES
    assert _label(0.10, 0.10) == LABEL_POSSIBLE
    assert _label(0.10, -0.10) == LABEL_POSSIBLE
    assert _label(0.10, 0.0999) == LABEL_NONE
    assert _label(0.5, 0.0) == LABEL_NONE


def test_pct_rounding():
    assert pct(0.825) == "83%"
    assert pct(0.0) == "0%"
    assert pct(1.0) == "100%"


def test_report_is_strict_json():
    r = build_report(EXP, scenario(), aliases=AL)
    assert json.loads(json.dumps(r, allow_nan=False)) == r
    assert r["date"] == "2026-12-12" and r["n_runs"] == len(scenario())


def test_exact_ten_point_diff_is_possible_effect_despite_float_error():
    # 9/30 - 8/40 es exactamente 0.10 pero en flotantes da 0.09999999999999998
    rs = [run("B0", "baseline", i, ["monday"] if i < 8 else [], dose=0) for i in range(40)]
    rs += [run("SRC:x.com", "source", i, ["monday"] if i < 9 else [], target="x.com", blocked=["x.com"])
           for i in range(30)]
    r = build_report({**EXP, "sources": ["x.com"]}, rs, aliases=AL)
    src = r["sources"][0]
    assert src["diff"] < 0.10 and pct(src["diff"]) == "10%"
    assert src["q"] >= 0.10 and src["label"] == LABEL_POSSIBLE
    assert _label(0.5, 0.09999999999999998) == LABEL_POSSIBLE
    assert _label(0.5, 0.0999) == LABEL_NONE


def test_study_mode_source_target_ip_or_underscore_does_not_crash():
    rs = scenario()
    for tgt in ("192.168.0.1", "foo_bar.example.com"):
        rs += [run(f"SRC:{tgt}", "source", i, [], target=tgt, blocked=[tgt]) for i in range(5)]
    r = build_report({**EXP, "sources": []}, rs, aliases=AL)
    s = {x["source"]: x for x in r["sources"]}
    assert r["mode"] == "study" and s["192.168.0.1"]["n"] == 5 and s["foo_bar.example.com"]["freq_rank"] is None


# --- frecuencia de recuperación en B0 (R87, R88) ---

def _b0(urls_per_run: list[list[str]], k0: int) -> list[dict]:
    """Un B0 con las URLs de cada corrida; monday se recomienda en las primeras `k0`."""
    return [run("B0", "baseline", i, ["monday"] if i < k0 else [], dose=0) | {
        "results": [{"url": u, "domain": registrable_domain(u)} for u in urls]} for i, urls in enumerate(urls_per_run)]


def _src(source: str, k: int, n: int = 30) -> list[dict]:
    return [run(f"SRC:{source}", "source", i, ["monday"] if i < k else [], target=source, blocked=[source])
            for i in range(n)]


def test_a_page_or_subdomain_source_counts_only_the_runs_that_retrieved_it():
    # S2: B0 recupera www.hubspot.com/pricing en 40 corridas y www.g2.com/categories/crm en 50; ni el blog ni la página
    # de G2 aparecen. Ninguna hereda el lugar de su dominio registrable: las dos dicen "not retrieved in baseline".
    urls = [["https://www.hubspot.com/pricing"] * (i < 40) + ["https://www.g2.com/categories/crm"] * (i < 50)
            for i in range(60)]
    sources = ["blog.hubspot.com", "g2.com/products/acme/reviews"]
    exp = {**EXP, "sources": sources}
    r = build_report(exp, _b0(urls, 30) + _src(sources[0], 14) + _src(sources[1], 2), aliases=AL)
    s = {x["source"]: x for x in r["sources"]}
    for name in sources:
        assert (s[name]["b0_runs"], s[name]["freq_rank"], s[name]["freq_tied"], s[name]["retrieved_in_b0"]) == (
            0, None, False, False), name
    assert r["n_b0"] == 60
    # Una URL dentro de la página sí cuenta, con www., una diagonal al final y una query: 5 corridas, detrás de g2.com
    # (50) y de hubspot.com (41 con la corrida del blog).
    for i in range(5):
        urls[i].append("https://www.g2.com/products/acme/reviews/?page=2")
    urls[59].append("https://blog.hubspot.com/sales/best-crm")  # una corrida sin otra URL de hubspot.com
    r = build_report(exp, _b0(urls, 30) + _src(sources[0], 14) + _src(sources[1], 2), aliases=AL)
    s = {x["source"]: x for x in r["sources"]}
    assert (s["g2.com/products/acme/reviews"]["b0_runs"], s["g2.com/products/acme/reviews"]["freq_rank"]) == (5, 3)
    assert (s["blog.hubspot.com"]["b0_runs"], s["blog.hubspot.com"]["freq_rank"]) == (1, 3)
    assert s["blog.hubspot.com"]["retrieved_in_b0"] and not s["blog.hubspot.com"]["freq_tied"]


def test_a_page_retrieved_as_often_as_its_own_domain_is_not_tied_with_it():
    # Todas las URLs de g2.com en B0 son la página: g2.com y la página tienen 50 corridas. Su propio dominio no es otra
    # fuente, así que la página es #1 sin "(tied)"; reddit.com, con las mismas 50, sí empata.
    urls = [["https://www.g2.com/products/acme/reviews"] * (i < 50) for i in range(60)]
    exp = {**EXP, "sources": ["g2.com/products/acme/reviews"]}
    r = build_report(exp, _b0(urls, 30) + _src("g2.com/products/acme/reviews", 2), aliases=AL)
    page = r["sources"][0]
    assert (page["b0_runs"], page["freq_rank"], page["freq_tied"]) == (50, 1, False)
    for i in range(50):
        urls[i].append("https://www.reddit.com/r/crm")
    page = build_report(exp, _b0(urls, 30) + _src("g2.com/products/acme/reviews", 2), aliases=AL)["sources"][0]
    assert (page["b0_runs"], page["freq_rank"], page["freq_tied"]) == (50, 1, True)


# El B0 de la pregunta 1 del día 1: seis dominios en todas las corridas. El modo estudio bloquea los 5 primeros por
# orden alfabético; fluidcrm.io tiene el mayor efecto.
DAY1 = ("amworldgroup.com", "bestcrmforconsultants.com", "crmcompared.com", "fluidcrm.io", "nethunt.com",
        "productive.io")


def _study_ties(ks: dict[str, int], b0_domains: list[list[str]]) -> dict:
    """Un reporte de estudio: B0 de 60 corridas con los dominios de `b0_domains` (hubspot en 48) y un brazo de 30 por
    fuente de `ks`, con hubspot en las primeras ks[fuente]."""
    rs = [run("B0", "baseline", i, ["hubspot"] if i < 48 else [], doms, dose=0) for i, doms in enumerate(b0_domains)]
    for source, k in ks.items():
        rs += [run(f"SRC:{source}", "source", i, ["hubspot"] if i < k else [], target=source, blocked=[source])
               for i in range(30)]
    exp = {**EXP, "brand": "hubspot", "sources": [], "competitors": []}
    return build_report(exp, rs, aliases=AliasMap.for_experiment("hubspot", [], []))


def test_sources_retrieved_in_every_baseline_run_share_first_place_and_have_no_spearman():
    # S1: el orden alfabético no es frecuencia. Las 5 fuentes salen en las 60 corridas: todas #1 (tied), y el Spearman
    # no existe porque las frecuencias son constantes.
    r = _study_ties(dict(zip(DAY1[:5], (22, 20, 23, 15, 21))), [list(DAY1)] * 60)
    assert [(s["source"], s["b0_runs"], s["freq_rank"], s["freq_tied"]) for s in
            sorted(r["sources"], key=lambda s: s["source"])] == [(d, 60, 1, True) for d in DAY1[:5]]
    fvc = r["freq_vs_causal"]
    assert (fvc["spearman"], fvc["spearman_none"]) == (None, "equal_retrieval")
    assert (fvc["top_causal"], fvc["top_causal_freq_rank"], fvc["top_causal_freq_tied"]) == ("fluidcrm.io", 1, True)


def test_a_place_is_one_plus_the_domains_retrieved_in_more_runs():
    # a y b empatan en 60, c tiene 50 y otro dominio que no se probó también 50; d y e, 45 y 40, quedan detrás de 4 y
    # de 5 dominios. El Spearman promedia los rangos empatados (de las frecuencias y de los efectos) en vez de
    # ordenarlos por nombre o por el último bit.
    names = ("a.com", "b.com", "c.com", "d.com", "e.com")
    b0 = [[d for d, m in zip((*names, "other.com"), (60, 60, 50, 45, 40, 50)) if i < m] for i in range(60)]
    r = _study_ties(dict(zip(names, (24, 15, 24, 25, 23))), b0)  # efectos 0, −30, 0, +3.3 y −3.3 puntos
    s = {x["source"]: x for x in r["sources"]}
    assert [(s[n]["b0_runs"], s[n]["freq_rank"], s[n]["freq_tied"]) for n in names] == [
        (60, 1, True), (60, 1, True), (50, 3, True), (45, 5, False), (40, 6, False)]
    assert r["freq_vs_causal"]["spearman"] == pytest.approx(spearman([60, 60, 50, 45, 40],
                                                                     [0.0, 0.3, 0.0, 1 / 30, 1 / 30]))


def test_spearman_ranks_equal_effects_of_opposite_sign_as_a_tie():
    # S5: con B0 en 48 de 60, 30 y 18 de 30 dan +20 y −20 puntos, que en flotantes difieren en el último bit. Con el
    # empate promediado el Spearman es −0.87 (−√3/2), cambie o no cuál de las dos se recuperó más.
    b0 = [[d for d, m in (("a.com", 60), ("b.com", 55), ("c.com", 50)) if i < m] for i in range(60)]
    for first, second in ((30, 18), (18, 30)):
        r = _study_ties({"a.com": first, "b.com": second, "c.com": 9}, b0)
        assert r["freq_vs_causal"]["spearman"] == pytest.approx(-math.sqrt(3) / 2)


def test_spearman_without_three_retrieved_sources_or_with_equal_effects_says_why():
    b0 = [[d for d, m in (("a.com", 60), ("b.com", 55), ("c.com", 50)) if i < m] for i in range(60)]
    fvc = _study_ties({"a.com": 20, "b.com": 25}, b0)["freq_vs_causal"]
    assert (fvc["spearman"], fvc["spearman_none"]) == (None, "fewer_than_3")
    fvc = _study_ties({"a.com": 24, "b.com": 24, "c.com": 24}, b0)["freq_vs_causal"]  # el mismo efecto: 0 puntos
    assert (fvc["spearman"], fvc["spearman_none"]) == (None, "equal_effects")
    fvc = build_report(EXP, scenario(), aliases=AL)["freq_vs_causal"]
    assert (fvc["spearman"], fvc["spearman_none"]) == (pytest.approx(0.5), None)


def test_leader_brand_tie_and_none():
    def b0(*groups):
        return [run("B0", "baseline", i, list(g)) for i, g in enumerate(groups)]
    assert leader_brand(b0(["zeta", "alpha"], ["zeta", "alpha"], ["zeta"]), AL) == "zeta"
    assert leader_brand(b0(["zeta", "alpha"], ["zeta", "alpha"]), AL) == "alpha"
    assert leader_brand(b0([], []), AL) is None
    assert leader_brand([], AL) is None


def co_leader_runs() -> list[dict]:
    """HubSpot y Pipedrive en las 60 corridas de B0 (escritos "HubSpot" y "Pipedrive"); monday en 30. Un brazo de
    g2.com con hubspot en 20 de 30."""
    rs = [run("B0", "baseline", i, ["hubspot", "pipedrive"] + ["monday"] * (i < 30), ["g2.com"], dose=0)
          for i in range(60)]
    with_raws(with_raws(rs, "hubspot", ["HubSpot"] * 60), "pipedrive", ["Pipedrive"] * 60)
    return rs + [run("SRC:g2.com", "source", i, ["hubspot"] * (i < 20), target="g2.com", blocked=["g2.com"])
                 for i in range(30)]


def _co_leaders(exp: dict) -> dict:
    return build_report(exp, co_leader_runs(), aliases=AliasMap.for_experiment(exp["brand"], [], exp["competitors"]))


def test_a_tie_for_the_leader_is_recorded_and_its_brands_are_rows_in_study_mode():
    # S3 (R89): el líder sigue siendo el primero por orden alfabético (R28), y el reporte guarda con quién empata. En
    # modo estudio, la marca empatada sale como fila, sin el papel de líder.
    assert leader_brand([x for x in co_leader_runs() if x["code"] == "B0"], AL) == "hubspot"
    study = _co_leaders({**EXP, "brand": "hubspot", "sources": [], "competitors": []})
    assert (study["brand"], study["leader_ties"]) == ("hubspot", ["pipedrive"])
    assert [(b["brand"], b["display"], b["is_client"], b["is_leader"], b["b0"]["k"]) for b in study["brands"]] == [
        ("hubspot", "HubSpot", True, True, 60), ("pipedrive", "Pipedrive", False, False, 60)]
    # Con fuentes escritas (cliente) el empate también se guarda, pero la tabla no suma marcas que nadie escribió.
    client = _co_leaders({**EXP, "competitors": []})
    assert client["leader_ties"] == ["pipedrive"]
    assert [b["brand"] for b in client["brands"]] == ["hubspot", "monday"]
    assert build_report(EXP, scenario(), aliases=AL)["leader_ties"] == []


def test_alert_for_arm_with_fewer_than_half_ok_runs():
    rs = scenario()
    for i in range(4):   # 1 de 4: alerta
        x = run("SRC:ghost.example", "source", i, ["monday"], target="ghost.example", blocked=["ghost.example"])
        if i:
            x.update(status="error", results=None, brands=None)
        rs.append(x)
    for i in range(4):   # 2 de 4: exactamente la mitad, sin alerta
        x = run("SRC:half.example", "source", i, ["monday"], target="half.example", blocked=["half.example"])
        if i >= 2:
            x.update(status="error", results=None, brands=None)
        rs.append(x)
    exp = {**EXP, "sources": [*EXP["sources"], "ghost.example", "half.example"]}
    alerts = build_report(exp, rs, aliases=AL)["quality"]["alerts"]
    assert "Only 1 of 4 runs succeeded in SRC:ghost.example" in alerts
    assert not any("half.example" in a for a in alerts)


# --- nombres a mostrar (R65) ---

def _displays(rs, exp=EXP, aliases=AL):
    return {b["brand"]: b["display"] for b in build_report(exp, rs, aliases=aliases)["brands"]}


def test_display_is_the_raw_form_claude_wrote_most_often_in_the_baseline():
    # "HubSpot" dos veces y "HubSpot CRM" una: la tabla del estudio y la página dicen "HubSpot".
    rs = with_raws(scenario(), "hubspot", ["HubSpot", "HubSpot CRM", " HubSpot "])
    assert _displays(rs) == {"hubspot": "HubSpot", "monday": "monday"}  # monday no trae raw: su nombre normalizado


def test_display_ties_go_to_the_alphabetically_first_form():
    rs = with_raws(scenario(), "hubspot", ["HubSpot CRM", "HubSpot"])  # 1 y 1; la primera en aparecer no gana
    assert _displays(rs)["hubspot"] == "HubSpot"


def test_display_counts_only_the_ok_baseline_runs_with_the_alias_matching_of_the_rates():
    rs = with_raws(scenario(), "hubspot", ["HubSpot"])
    for x in rs:
        if x["code"] == "SB":  # sin búsqueda no cuenta, aunque lo escriba 18 veces
            x["brands"] = [{**b, "raw": "HUBSPOT"} for b in x["brands"]]
    failed = next(x for x in rs if x["code"] == "B0" and x["idx"] == 5)
    failed["status"] = "error"
    failed["brands"] = [{"brand": "hubspot", "raw": "Hub Spot Inc", "label": "recommended", "rank": 1}]
    for x in rs:  # "Hub" es un alias escrito de HubSpot: dos menciones en B0, de cualquier etiqueta
        if x["code"] == "B0" and x["idx"] in (1, 2):
            x["brands"].append({"brand": "hub", "raw": "Hub", "label": "not_recommended", "rank": 9})
    aliases = AliasMap.for_experiment("monday", [], ["HubSpot|Hub"])
    assert _displays(rs, {**EXP, "competitors": ["HubSpot|Hub"]}, aliases)["hubspot"] == "Hub"


def test_display_adds_one_key_and_keeps_the_rows_and_their_order():
    before = build_report(EXP, scenario(), aliases=AL)["brands"]
    after = build_report(EXP, with_raws(scenario(), "hubspot", ["HubSpot"]), aliases=AL)["brands"]
    assert [b["brand"] for b in after] == [b["brand"] for b in before] == ["hubspot", "monday"]
    assert [{k: v for k, v in b.items() if k != "display"} for b in after] == [
        {k: v for k, v in b.items() if k != "display"} for b in before]
    assert set(after[0]) == {"brand", "display", "is_client", "is_leader", "b0", "sb"}
    # Una marca escrita que Claude nunca nombró en B0 conserva su nombre normalizado.
    rs = scenario()
    assert _displays(rs, {**EXP, "competitors": ["Pipedrive"]}, AliasMap.for_experiment("monday", [], ["Pipedrive"]))[
        "pipedrive"] == "pipedrive"


# --- CSV de corridas ---

def _csv_rows(exp, runs):
    return list(csv.reader(io.StringIO(runs_csv(exp, runs))))


def test_runs_csv_flags_recommendation_and_leaks_per_run():
    exp = {**EXP, "brand": "Monday", "brand_aliases": ["Monday CRM"]}
    failed = run("SRC:g2.com", "source", 1, [], target="g2.com", blocked=["g2.com", "www.g2.com"])
    failed.update(status="error", results=None, brands=None, searches=None, stop_reason=None, cost_usd=0.0012)
    pending = run("SRC:g2.com", "source", 2, [], target="g2.com", blocked=["g2.com", "www.g2.com"])
    pending.update(status="pending", results=None, brands=None, searches=None, stop_reason=None, cost_usd=0.0)
    runs = [
        run("B0", "baseline", 0, ["Monday CRM", "hubspot"], ["g2.com", "reddit.com"], dose=0),  # alias de la marca
        run("B0", "baseline", 1, ["hubspot"], dose=0),
        run("SRC:g2.com", "source", 0, [], ["www.g2.com", "capterra.com"], target="g2.com",
            blocked=["g2.com", "www.g2.com"], stop="max_tokens"),  # fuga: www.g2.com estaba bloqueado
        failed,
        pending,
    ]
    rows = _csv_rows(exp, runs)
    assert ",".join(rows[0]) == "key,arm,kind,idx,status,recommended,n_results,leak,searches,stop_reason,cost_usd"
    assert tuple(rows[0]) == RUNS_CSV_COLUMNS
    assert rows[1:] == [
        ["1|B0|0", "B0", "baseline", "0", "ok", "1", "2", "0", "1", "end_turn", "0.016500"],
        ["1|B0|1", "B0", "baseline", "1", "ok", "0", "0", "0", "1", "end_turn", "0.016500"],
        ["1|SRC:g2.com|0", "SRC:g2.com", "source", "0", "ok", "0", "2", "1", "1", "max_tokens", "0.016500"],
        ["1|SRC:g2.com|1", "SRC:g2.com", "source", "1", "error", "", "", "", "", "", "0.001200"],
        ["1|SRC:g2.com|2", "SRC:g2.com", "source", "2", "pending", "", "", "", "", "", "0.000000"],
    ]


def test_runs_csv_compares_the_canonical_brand_and_counts_only_the_label_recommended():
    exp = {**EXP, "brand": "HubSpot", "brand_aliases": [], "competitors": ["Monday|monday.com"]}
    r = run("B0", "baseline", 0, ["HubSpot CRM"], dose=0)
    conditional = run("B0", "baseline", 1, [], dose=0)
    conditional["brands"] = [{"brand": "hubspot", "label": "conditional", "rank": 1}]
    assert [row[5] for row in _csv_rows(exp, [r, conditional])[1:]] == ["1", "0"]


def test_runs_csv_leaves_recommended_empty_while_the_study_has_no_brand():
    exp = {**EXP, "brand": None, "brand_aliases": [], "sources": []}  # modo estudio antes de terminar B0
    rows = _csv_rows(exp, [run("B0", "baseline", 0, ["hubspot"], ["g2.com"], dose=0)])
    assert rows[1][5:8] == ["", "1", "0"]


def test_runs_csv_with_no_runs_is_only_the_header():
    assert runs_csv(EXP, []) == ",".join(RUNS_CSV_COLUMNS) + "\r\n"


# --- idea 4 del tablero: las mismas corridas, leídas para cada competidor ---

def rival_scenario():
    """Como `scenario()`, pero HubSpot sale en los brazos de fuente: sin g2.com, en 10 de 30; sin las demás, en 28."""
    rs = scenario()
    for x in rs:
        if x["kind"] == "source" and x["idx"] < (10 if x["target"] == "g2.com" else 28):
            x["brands"].append({"brand": "hubspot", "label": "recommended", "rank": len(x["brands"]) + 1})
    return rs


def test_rivals_get_the_effect_of_each_source_on_their_own_rate():
    r = build_report(EXP, rival_scenario(), aliases=AL)
    assert [x["brand"] for x in r["rivals"]] == ["hubspot"]
    s = {x["source"]: x for x in r["rivals"][0]["sources"]}
    assert set(s) == set(EXP["sources"])
    assert s["g2.com"]["diff"] == pytest.approx(10 / 30 - 38 / 40, abs=1e-4)
    assert s["g2.com"]["label"] == LABEL_MOVES
    assert s["reddit.com"]["label"] == LABEL_NONE and s["reddit.com"]["diff"] == pytest.approx(28 / 30 - 38 / 40)
    assert r["rivals"][0]["sources"][0]["source"] == "g2.com"
    # La tabla de la marca analizada no cambia: la lectura de los competidores es aparte.
    assert {x["source"]: x["diff"] for x in r["sources"]} == {
        x["source"]: x["diff"] for x in build_report(EXP, scenario(), aliases=AL)["sources"]}
    json.dumps(r, allow_nan=False)


def test_rivals_include_the_leader_once_and_never_the_analyzed_brand():
    exp = {**EXP, "competitors": ["HubSpot|Hub", "Pipedrive"]}
    r = build_report(exp, rival_scenario(), aliases=AliasMap.for_experiment("monday", [], exp["competitors"]))
    assert [x["brand"] for x in r["rivals"]] == ["hubspot", "pipedrive"]
    no_comp = build_report({**EXP, "competitors": []}, rival_scenario(), aliases=AliasMap.for_experiment("monday", [], []))
    assert [x["brand"] for x in no_comp["rivals"]] == ["hubspot"]  # el líder de B0, aunque no se escribió


def test_study_mode_has_no_rivals():
    exp = {**EXP, "brand": "hubspot", "sources": [], "competitors": []}
    r = build_report(exp, scenario(), aliases=AliasMap.for_experiment("hubspot", [], []))
    assert r["rivals"] == []


# --- la revisión de la garantía: placebos (13 dic) ---

def test_placebo_rows_carry_the_check():
    pl = {p["arm"]: p for p in build_report(EXP, scenario(), aliases=AL)["placebos"]}
    assert list(pl) == ["PL:placebo-a.com", "PL:placebo-b.com", "P16"]
    assert pl["P16"]["p"] == pytest.approx(1.0) and pl["P16"]["fails"] is False  # 24 de 30 contra 33 de 40


def test_a_placebo_that_moves_fails_the_check():
    rs = scenario()
    for x in rs:  # PL:placebo-a.com en 5 de 30 contra 33 de 40 en B0: un placebo no debería mover nada
        if x["code"] == "PL:placebo-a.com":
            x["brands"] = [{"brand": "monday", "label": "recommended", "rank": 1}] if x["idx"] < 5 else []
    r = build_report(EXP, rs, aliases=AL)
    pl = {p["arm"]: p for p in r["placebos"]}
    assert pl["PL:placebo-a.com"]["fails"] is True
    assert pl["PL:placebo-a.com"]["p"] == pytest.approx(3.61e-8, rel=1e-2)
    assert ("Placebo check failed in PL:placebo-a.com: p < 0.001 against the baseline (it fails below 0.017). "
            "Rerun the experiment before sending this report.") in r["quality"]["alerts"]
    assert not any("PL:placebo-b.com" in a or "P16" in a for a in r["quality"]["alerts"])


def test_missing_placebo_arms_are_an_alert():
    none = [x for x in scenario() if x["kind"] not in ("placebo", "placebo_dose")]
    assert ("No placebo arm ran, so the method check can't be done. Don't send this report."
            in build_report(EXP, none, aliases=AL)["quality"]["alerts"])
    two = [x for x in scenario() if x["code"] != "P16"]
    assert ("Only 2 of 3 placebo arms ran, so the method check is incomplete."
            in build_report(EXP, two, aliases=AL)["quality"]["alerts"])


def test_dose_curve_starts_at_p16_when_the_doses_are_topped_up_with_its_domains():
    rs = scenario()
    filler = [e for i in range(16) for e in (f"x{i}.com", f"www.x{i}.com")]
    for x in rs:
        if x["code"] == "P16":
            x["blocked"] = filler
        elif x["kind"] == "dose" and x["dose"] < 16:
            x["blocked"] = [f"top{x['dose']}.com"] + filler[:2 * (16 - x["dose"])]
    dose = build_report(EXP, rs, aliases=AL)["dose"]
    monday = next(s for s in dose["series"] if s["brand"] == "monday")
    assert dose["reference"] == "P16" and (monday["points"][0]["k"], monday["points"][0]["n"]) == (24, 30)
    # Sin relleno (experimentos de antes del 13 dic) el punto 0 sigue siendo B0.
    old = build_report(EXP, scenario(), aliases=AL)["dose"]
    assert old["reference"] == "B0" and old["series"][0]["brand"] == "monday"
    assert old["series"][0]["points"][0]["k"] == 33
