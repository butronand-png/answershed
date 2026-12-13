"""Reporte de un experimento: tasas, efectos por fuente, placebos, curva de dosis y calidad.

`build_report` es una función pura: recibe la fila del experimento y todas sus corridas
(`Store.runs`) y devuelve un dict serializable a JSONB (solo `float`/`int`/`str`/`bool`/`None`,
sin NaN). `runs_csv` da las mismas corridas como CSV, una fila por corrida, con las mismas reglas
de recomendación y de fuga que el reporte.
"""

import csv
import io
import math

from app.arms import domain_frequency
from app.domains import is_blocked, registrable_domain
from app.extract import AliasMap, recommended_brands
from app.stats import benjamini_hochberg, cochran_armitage, fisher_two_sided, newcombe_diff, spearman, wilson

LABEL_MOVES = "Moves your rate"
LABEL_POSSIBLE = "Possible effect"
LABEL_NONE = "No detectable effect at this sample size"

Q_THRESHOLD = 0.10
DIFF_THRESHOLD = 0.10
LEAK_ALERT = 0.02
TRUNCATED_ALERT = 0.05
EPS = 1e-9  # misma tolerancia que `pct`
DIGITS = 9  # |diff| se compara redondeado: k/30 − k0/60 de signo contrario difiere a veces solo en el último bit
NO_Q = 2  # en un empate de |diff|, una fuente sin q pierde contra cualquiera que la tenga (q <= 1)
PLACEBO_ARMS = 3  # dos placebos de un dominio y P16
PLACEBO_ALPHA = 0.05 / PLACEBO_ARMS  # la revisión de la garantía: un placebo falla con p < 0.017 contra B0


def pct(x: float) -> str:
    """Porcentaje entero; la mitad redondea hacia arriba (0.825 -> "83%")."""
    return f"{math.floor(x * 100 + 0.5 + EPS)}%"


def _label(q: float | None, diff: float | None) -> str:
    if q is None or diff is None:
        return LABEL_NONE
    if q < Q_THRESHOLD:
        return LABEL_MOVES
    if abs(diff) >= DIFF_THRESHOLD - EPS:  # 9/30 - 8/40 da 0.0999...98 en flotantes
        return LABEL_POSSIBLE
    return LABEL_NONE


def effect_key(source: dict) -> tuple:
    """La llave del mayor efecto, una sola para el reporte (`top_causal`) y para /study (R69, R74): |diff| redondeado a
    `DIGITS` decimales para que el ruido de los flotantes no decida, de mayor a menor; en un empate, la menor q (sin q
    al final), luego la recuperada en más corridas de B0 (R88) y luego el nombre. Solo para fuentes con `diff`."""
    return (-round(abs(source["diff"]), DIGITS), NO_Q if source["q"] is None else source["q"], -source["b0_runs"],
            source["source"])


def _rate(k: int, n: int) -> dict:
    lo, hi = wilson(k, n)
    return {"k": k, "n": n, "rate": float(k / n) if n else 0.0, "lo": float(lo), "hi": float(hi)}


def _ok(runs: list[dict]) -> list[dict]:
    return [r for r in runs if r.get("status") == "ok"]


def _recommended(run: dict, aliases: AliasMap) -> set[str]:
    return recommended_brands(run.get("brands") or [], aliases)


def _count(runs: list[dict], brand: str, aliases: AliasMap) -> tuple[int, int]:
    """(k, n): corridas de `runs` que recomiendan `brand`, y total."""
    return sum(1 for r in runs if brand in _recommended(r, aliases)), len(runs)


def _by_code(runs: list[dict]) -> dict[str, list[dict]]:
    """Corridas de cualquier estado por brazo, en orden de primera aparición."""
    arms: dict[str, list[dict]] = {}
    for r in runs:
        arms.setdefault(r["code"], []).append(r)
    return arms


def _leaked(run: dict) -> bool:
    """True si algún resultado de la corrida cae dentro de lo que bloquea su brazo."""
    return any(is_blocked(x["url"], run.get("blocked") or []) for x in run.get("results") or [])


def _leak_rate(arm_runs: list[dict]) -> float:
    ok = _ok(arm_runs)
    if not ok:
        return 0.0
    return sum(1 for r in ok if _leaked(r)) / len(ok)


def _brand_counts(b0_ok_runs: list[dict], aliases: AliasMap) -> dict[str, int]:
    """En cuántas corridas ok de B0 se recomienda cada marca canónica."""
    counts: dict[str, int] = {}
    for r in b0_ok_runs:
        for b in _recommended(r, aliases):
            counts[b] = counts.get(b, 0) + 1
    return counts


def leader_brand(b0_ok_runs: list[dict], aliases: AliasMap) -> str | None:
    """Marca canónica con la mayor tasa de recomendación en B0 (empates por nombre); None si ninguna."""
    counts = _brand_counts(b0_ok_runs, aliases)
    if not counts:
        return None
    return min(counts, key=lambda b: (-counts[b], b))


def _leader_ties(b0_ok_runs: list[dict], leader: str | None, aliases: AliasMap) -> list[str]:
    """Las otras marcas recomendadas en tantas corridas ok de B0 como el líder, por nombre (R89): el empate se dice,
    aunque el líder siga siendo la primera por orden alfabético (R28)."""
    counts = _brand_counts(b0_ok_runs, aliases)
    return sorted(b for b, c in counts.items() if leader is not None and b != leader and c == counts[leader])


def _display_names(b0_ok: list[dict], aliases: AliasMap) -> dict[str, str]:
    """El nombre a mostrar de cada marca (R65): la forma `raw` (sin espacios a los lados) que Claude escribió más
    veces en las corridas ok de B0, con cualquier etiqueta, reconocida con los alias como en `_count`. Los empates van
    por orden alfabético. Una marca sin forma `raw` no aparece: se muestra con su nombre normalizado."""
    forms: dict[str, dict[str, int]] = {}
    for r in b0_ok:
        for item in r.get("brands") or []:
            raw = item.get("raw")
            if isinstance(raw, str) and raw.strip():
                counts = forms.setdefault(aliases.canonical(item["brand"]), {})
                counts[raw.strip()] = counts.get(raw.strip(), 0) + 1
    return {brand: min(counts, key=lambda form: (-counts[form], form)) for brand, counts in forms.items()}


def _brands(competitors: list[str], target: str, leader: str | None, co_leaders: list[str], b0_ok: list[dict],
            sb_ok: list[dict], aliases: AliasMap) -> list[dict]:
    """La marca analizada, los competidores escritos, el líder de B0 y las marcas de `co_leaders` (las que empatan con
    el líder, en modo estudio), por tasa en B0."""
    names = [target, *(aliases.canonical(c.split("|")[0].strip()) for c in competitors)]
    if leader:
        names.append(leader)
    names = [n for n in dict.fromkeys([*names, *co_leaders]) if n]
    display = _display_names(b0_ok, aliases)
    rows = [{"brand": n, "display": display.get(n, n), "is_client": n == target, "is_leader": n == leader,
             "b0": _rate(*_count(b0_ok, n, aliases)), "sb": _rate(*_count(sb_ok, n, aliases))} for n in names]
    return sorted(rows, key=lambda x: (-x["b0"]["rate"], x["brand"]))


def _effect(k: int, n: int, k0: int, n0: int) -> dict:
    """Tasa de un brazo y su diferencia contra B0. Sin datos (n == 0) no hay efecto que medir."""
    r = _rate(k, n)
    row = {"n": n, "rate": r["rate"], "lo": r["lo"], "hi": r["hi"]}
    if n == 0:
        return {**row, "diff": None, "diff_lo": None, "diff_hi": None, "p": None}
    d, dlo, dhi = newcombe_diff(k, n, k0, n0)
    return {**row, "diff": float(d), "diff_lo": float(dlo), "diff_hi": float(dhi),
            "p": float(fisher_two_sided(k, n - k, k0, n0 - k0))}


def _b0_runs(source: str, b0_ok: list[dict]) -> int:
    """Corridas ok de B0 con algún resultado dentro de `source` (R87), con la regla con la que su brazo la bloquea
    (`is_blocked`): un dominio cuenta él y sus subdominios; una página o un subdominio, solo sus propias URLs."""
    return sum(1 for r in b0_ok if any(is_blocked(x["url"], [source]) for x in r.get("results") or []))


def _place(source: str, runs: int, counts: list[tuple[str, int]]) -> tuple[int | None, bool]:
    """El lugar por frecuencia en B0 (R88), entre los dominios que recuperó B0 (`domain_frequency`): 1 más los que
    salieron en más corridas, así que los empates comparten lugar; y si otro dominio salió en las mismas. El dominio
    registrable de la fuente no cuenta como otro: una página que es todo lo que se recuperó de su dominio no empata
    consigo misma. (None, False) si B0 no la recuperó."""
    if not runs:
        return None, False
    own = registrable_domain(source)
    return 1 + sum(1 for _, c in counts if c > runs), any(c == runs for d, c in counts if d != own)


def _sources(arms: dict[str, list[dict]], b0_ok: list[dict], target: str, aliases: AliasMap) -> list[dict]:
    k0, n0 = _count(b0_ok, target, aliases)
    counts = domain_frequency([{x["domain"] for x in r.get("results") or []} for r in b0_ok])
    rows = []
    for code, arm_runs in arms.items():
        if arm_runs[0]["kind"] != "source":
            continue
        source = arm_runs[0]["target"]
        runs = _b0_runs(source, b0_ok)
        rank, tied = _place(source, runs, counts)
        k, n = _count(_ok(arm_runs), target, aliases)
        rows.append({"source": source, "freq_rank": rank, "freq_tied": tied, "b0_runs": runs,
                     "retrieved_in_b0": runs > 0, **_effect(k, n, k0, n0), "q": None, "label": LABEL_NONE,
                     "leak_rate": _leak_rate(arm_runs)})
    with_data = [r for r in rows if r["p"] is not None]
    for r, q in zip(with_data, benjamini_hochberg([r["p"] for r in with_data])):
        r["q"] = float(q)
        r["label"] = _label(r["q"], r["diff"])
    rows.sort(key=lambda r: (r["q"] if r["q"] is not None else 2, r["diff"] if r["diff"] is not None else 0))
    return [{k: r[k] for k in ("source", "freq_rank", "freq_tied", "b0_runs", "retrieved_in_b0", "n", "rate", "lo",
                               "hi", "diff", "diff_lo", "diff_hi", "p", "q", "label", "leak_rate")} for r in rows]


RIVAL_SOURCE_KEYS = ("source", "n", "rate", "lo", "hi", "diff", "diff_lo", "diff_hi", "p", "q", "label")


def _rivals(arms: dict[str, list[dict]], b0_ok: list[dict], competitors: list[str], target: str, leader: str | None,
            aliases: AliasMap) -> list[dict]:
    """Las mismas corridas de los brazos de fuente, leídas para cada competidor (idea 4 del tablero): cuánto cambia su
    tasa sin cada fuente. Primero los competidores escritos, en su orden, y después el líder de B0 si no estaba; nunca
    la marca analizada. La q ajusta la p entre las fuentes de cada competidor, igual que en la tabla de la marca."""
    names = [aliases.canonical(c.split("|")[0].strip()) for c in competitors]
    if leader:
        names.append(leader)
    rows = []
    for name in dict.fromkeys(n for n in names if n and n != target):
        sources = _sources(arms, b0_ok, name, aliases)
        rows.append({"brand": name, "b0": _rate(*_count(b0_ok, name, aliases)),
                     "sources": [{k: x[k] for k in RIVAL_SOURCE_KEYS} for x in sources]})
    return rows


def _placebos(arms: dict[str, list[dict]], b0_ok: list[dict], target: str, aliases: AliasMap) -> list[dict]:
    k0, n0 = _count(b0_ok, target, aliases)
    rows = []
    for code, arm_runs in arms.items():
        if arm_runs[0]["kind"] not in ("placebo", "placebo_dose"):
            continue
        k, n = _count(_ok(arm_runs), target, aliases)
        e = _effect(k, n, k0, n0)
        rows.append({"arm": code, "n": n, "rate": e["rate"], "diff": e["diff"], "diff_lo": e["diff_lo"],
                     "diff_hi": e["diff_hi"], "p": e["p"], "fails": e["p"] is not None and e["p"] < PLACEBO_ALPHA,
                     "leak_rate": _leak_rate(arm_runs)})
    return rows


def _dose_reference(arms: dict[str, list[dict]], b0_ok: list[dict]) -> tuple[str, list[dict]]:
    """El punto 0 de la curva de dosis. Desde el 13 dic cada D{k} se completa con los dominios de P{m} hasta bloquear
    tantos como P{m}, así que P{m} es su punto 0 y el largo de la lista no cambia entre puntos. Antes, D{k} y P{m} no
    compartían ningún dominio y el punto 0 era B0."""
    p_runs = next((rs for rs in arms.values() if rs[0]["kind"] == "placebo_dose"), None)
    if p_runs:
        filler = set(p_runs[0].get("blocked") or [])
        if any(filler & set(rs[0].get("blocked") or []) for rs in arms.values() if rs[0]["kind"] == "dose"):
            return p_runs[0]["code"], _ok(p_runs)
    return "B0", b0_ok


def _dose(arms: dict[str, list[dict]], b0_ok: list[dict], target: str, leader: str | None,
          aliases: AliasMap) -> dict:
    by_dose = {rs[0]["dose"]: _ok(rs) for rs in arms.values() if rs[0]["kind"] == "dose" and rs[0]["dose"] is not None}
    doses = [0, *sorted(by_dose)]
    reference, zero = _dose_reference(arms, b0_ok)
    groups = [zero, *(by_dose[d] for d in doses[1:])]
    roles = [(target, "client")] + ([(leader, "leader")] if leader and leader != target else [])
    series = []
    for brand, role in roles:
        counts = [_count(g, brand, aliases) for g in groups]
        z, p = cochran_armitage([k for k, _ in counts], [n for _, n in counts], [float(d) for d in doses])
        points = [{"dose": d, **_rate(k, n)} for d, (k, n) in zip(doses, counts)]
        series.append({"brand": brand, "role": role, "points": points, "trend_z": float(z), "trend_p": float(p)})
    for s, q in zip(series, benjamini_hochberg([s["trend_p"] for s in series])):
        s["trend_q"] = float(q)
    return {"doses": doses, "reference": reference, "series": series}


def _freq_vs_causal(sources: list[dict]) -> dict:
    """El Spearman entre las corridas de B0 que recuperaron cada fuente y |diff| redondeado a `DIGITS` (R88): los
    empates de cualquiera de los dos lados llevan el rango promedio. Entran las fuentes recuperadas en B0 con efecto
    medido. Si es None, `spearman_none` dice por qué: menos de 3 fuentes, todas recuperadas en las mismas corridas o
    todas con el mismo efecto."""
    ranked = [s for s in sources if s["b0_runs"] and s["diff"] is not None]
    runs, sizes = [s["b0_runs"] for s in ranked], [round(abs(s["diff"]), DIGITS) for s in ranked]
    rho, why = None, None
    if len(ranked) < 3:
        why = "fewer_than_3"
    elif len(set(runs)) == 1:
        why = "equal_retrieval"
    elif len(set(sizes)) == 1:
        why = "equal_effects"
    else:
        rho = float(spearman(runs, sizes))
    sig = [s for s in sources if s["q"] is not None and s["q"] < Q_THRESHOLD]
    top = min(sig, key=effect_key) if sig else None  # entre las que mueven la tasa (S9), con la llave de /study
    return {"spearman": rho, "spearman_none": why, "top_causal": top["source"] if top else None,
            "top_causal_freq_rank": top["freq_rank"] if top else None,
            "top_causal_freq_tied": top["freq_tied"] if top else False}


def _p_text(p: float) -> str:
    return "p < 0.001" if p < 0.001 else f"p = {p:.3f}"


def _placebo_alerts(placebos: list[dict]) -> list[str]:
    """La revisión de la garantía: cada placebo contra B0 con la prueba exacta de Fisher, y que estén los tres."""
    alerts = [f"Placebo check failed in {p['arm']}: {_p_text(p['p'])} against the baseline (it fails below "
              f"{PLACEBO_ALPHA:.3f}). Rerun the experiment before sending this report." for p in placebos if p["fails"]]
    if not placebos:
        alerts.append("No placebo arm ran, so the method check can't be done. Don't send this report.")
    elif len(placebos) < PLACEBO_ARMS:
        alerts.append(f"Only {len(placebos)} of {PLACEBO_ARMS} placebo arms ran, so the method check is incomplete.")
    return alerts


def _quality(arms: dict[str, list[dict]], runs: list[dict], placebos: list[dict]) -> dict:
    ok = _ok(runs)
    searching = [r for r in ok if r.get("search")]
    leaks = {code: _leak_rate(rs) for code, rs in arms.items() if any(r.get("blocked") for r in rs)}
    n_err = sum(1 for r in runs if r.get("status") == "error")
    truncated = sum(1 for r in ok if r.get("stop_reason") == "max_tokens") / len(ok) if ok else 0.0
    alerts = [f"Leak in {code}: {pct(rate)} of runs retrieved a domain or page that arm blocked"
              for code, rate in leaks.items() if rate > LEAK_ALERT]
    for code, rs in arms.items():  # un brazo con menos de la mitad de corridas ok pesa poco en el reporte
        k = len(_ok(rs))
        if 2 * k < len(rs):
            alerts.append(f"Only {k} of {len(rs)} runs succeeded in {code}")
    if truncated > TRUNCATED_ALERT:
        alerts.append(f"{pct(truncated)} of answers were truncated (max_tokens)")
    alerts += _placebo_alerts(placebos)
    return {
        "search_rate": sum(1 for r in searching if (r.get("searches") or 0) > 0) / len(searching) if searching else 0.0,
        "leak_rate_max": float(max(leaks.values(), default=0.0)),
        "error_rate": n_err / (len(ok) + n_err) if ok or n_err else 0.0,
        "truncated_rate": float(truncated),
        "cost_usd": float(sum(r.get("cost_usd") or 0.0 for r in runs)),
        "alerts": alerts,
    }


def build_report(exp: dict, runs: list[dict], *, aliases: AliasMap) -> dict:
    arms = _by_code(runs)
    b0_ok = _ok(arms.get("B0", []))
    sb_ok = _ok(arms.get("SB", []))
    leader = leader_brand(b0_ok, aliases)
    ties = _leader_ties(b0_ok, leader, aliases)
    target = aliases.canonical(exp["brand"]) if exp.get("brand") else (leader or "")
    mode = "client" if exp.get("sources") else "study"
    sources = _sources(arms, b0_ok, target, aliases)
    # En modo estudio, con el líder como marca analizada, la tabla muestra también las marcas que empatan con él (R89).
    co_leaders = ties if mode == "study" and target == leader else []
    brands = _brands(exp.get("competitors") or [], target, leader, co_leaders, b0_ok, sb_ok, aliases)
    k0, _ = _count(b0_ok, target, aliases)
    placebos = _placebos(arms, b0_ok, target, aliases)
    return {
        "query": exp["query"],
        "brand": target,
        "mode": mode,
        "model": exp["model"],
        "tool_version": exp["tool_version"],
        "date": exp["created_at"].date().isoformat(),
        "n_runs": len(_ok(runs)),
        "notes": exp.get("notes") or [],
        "n_b0": len(b0_ok),
        "brand_absent": k0 == 0,
        "leader_ties": ties,
        "brands": brands,
        "sources": sources,
        "rivals": _rivals(arms, b0_ok, exp.get("competitors") or [], target, leader, aliases) if mode == "client" else [],
        "placebos": placebos,
        "dose": _dose(arms, b0_ok, target, leader, aliases),
        "freq_vs_causal": _freq_vs_causal(sources),
        "quality": _quality(arms, runs, placebos),
    }


RUNS_CSV_COLUMNS = ("key", "arm", "kind", "idx", "status", "recommended", "n_results", "leak", "searches",
                    "stop_reason", "cost_usd")


def runs_csv(exp: dict, runs: list[dict]) -> str:
    """CSV de las corridas (`Store.runs`), una fila por corrida, para el admin y el enlace del cliente.

    `recommended` (1/0) dice si la corrida recomienda la marca analizada (forma canónica, con los alias del
    experimento) y `leak` (1/0) si algún resultado cae en lo que bloquea su brazo. Ambos, y `n_results`, van
    vacíos en corridas que no están ok; `recommended` también mientras el experimento no tiene marca (modo
    estudio antes de terminar B0).
    """
    brand = exp.get("brand")
    aliases = AliasMap.for_experiment(brand, exp.get("brand_aliases") or [], exp.get("competitors") or [])
    target = aliases.canonical(brand) if brand else None
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(RUNS_CSV_COLUMNS)
    for r in runs:
        ok = r["status"] == "ok"
        writer.writerow([
            r["key"], r["code"], r["kind"], r["idx"], r["status"],
            int(target in _recommended(r, aliases)) if ok and target else "",
            len(r.get("results") or []) if ok else "",
            int(_leaked(r)) if ok else "",
            "" if r.get("searches") is None else r["searches"],
            r.get("stop_reason") or "",
            f"{r['cost_usd']:.6f}",
        ])
    return out.getvalue()
