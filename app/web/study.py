"""La página del estudio público (`/study`): las preguntas que el admin listó, una fila por pregunta con el enlace a su
reporte, las frases que las resumen y el histograma de los efectos de las fuentes contra los de los placebos.

Lista los experimentos terminados, públicos y con reporte (`Store.public_reports`), del más reciente al más viejo, y
de ellos solo los del estudio (`app.study.is_publishable`: los creó create_study, sin fuentes y con el líder de B0
como marca analizada). La agregación es
`app.study.aggregate_study`; las frases y el histograma salen de aquí y la plantilla solo los acomoda. Las frases
describen mediciones: con 30 corridas por brazo, el mayor efecto de una pregunta puede ser ruido (R63).
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import Response

from app.study import aggregate_study, is_publishable
from app.web.common import render, store_of
from app.web.formatting import signed, whole_points
from app.web.report import LABEL_CLASSES, retrieval_note, tied_with

study_router = APIRouter()

STUDY_MODEL = "Claude Haiku 5.5"  # el estudio público corre solo en Claude; su aviso nombra ese modelo
BIN_PTS = 10  # el ancho de cada barra del histograma, en puntos porcentuales
MAX_PTS = 100  # un efecto nunca pasa de ±100 puntos
SERIES = {"real": "Tested sources", "placebo": "Placebos"}
NOISE = "may be run-to-run noise, so compare {} with the placebo effects below."
NO_DATA = "No question could be compared for lack of data."


@study_router.get("/study")
async def study_page(request: Request) -> Response:
    return render(request, "study.html", {**study_view(await store_of(request).public_reports()),
                                          "disclaimer_model": STUDY_MODEL})


def study_view(experiments: list[dict]) -> dict[str, Any]:
    """Lo que la plantilla necesita: las filas con el token de su reporte, las frases, las fechas y el histograma.

    Solo cuentan los experimentos del estudio (`is_publishable`). Uno del cliente, listado por error, no sale, ni su
    enlace secreto, aunque su marca escrita resulte el líder de B0: la página lo describiría como una pregunta del
    estudio. Sin ninguno, la página dice que no hay estudio.
    """
    experiments = [e for e in experiments if is_publishable(e)]
    if not experiments:
        return {"rows": []}
    study = aggregate_study([e["report"] for e in experiments])
    dates = sorted(e["report"]["date"] for e in experiments)
    return {
        "rows": [{**row, "public_token": e["public_token"],
                  "leader": row["brand_display"] + tied_with(row["leader_ties"]),  # R89
                  "top_by_effect_retrieval": retrieval_note(row["top_by_effect_freq_rank"],
                                                            row["top_by_effect_freq_tied"],
                                                            row["top_by_effect_b0_runs"], row["n_b0"])}
                 for row, e in zip(study["rows"], experiments, strict=True)],
        "n_queries": study["n_queries"],
        "dates": dates[0] if dates[0] == dates[-1] else f"{dates[0]} to {dates[-1]}",
        "summary": summary_sentences(study),
        "histogram": histogram(study["real_effects"], study["placebo_effects"]),
        "label_classes": LABEL_CLASSES,
    }


def summary_sentences(study: dict) -> list[str]:
    """La frase de `share_top_differs` con los conteos que la forman (k de m); cuántos de esos k mayores efectos se
    detectan, o de los m si k es 0 (R70): sin efectos reales, k/m ronda 0.8 por azar con 5 fuentes, así que k solo
    dice algo junto a cuántos se detectan. Luego, por qué no se compararon las demás: sus fuentes medidas empataban en
    el conteo de B0 (R88) o les faltaban datos. Sin ninguna comparada, la primera frase es la de los empates, o una
    sola si a todas les faltan datos."""
    m, k, tied = study["n_compared"], study["n_top_differs"], study["n_tied"]
    lacking = study["n_queries"] - m - tied
    if m == 0 and tied == 0:
        return [NO_DATA]
    sentences = []
    if m:
        sentences += [f"In {k} of {m} question{'' if m == 1 else 's'}, the source with the largest measured effect on "
                      "the leader's recommendation rate was not among the sources Claude retrieved most often.",
                      detectable_sentence(study["n_differs_detectable"], k) if k else
                      detectable_sentence(study["n_top_detectable"], m)]
    if tied:
        sentences.append(tied_sentence(tied))
    if lacking:
        sentences.append(f"The remaining {lacking} question{'' if lacking == 1 else 's'} could not be compared for "
                         "lack of data.")
    return sentences


def tied_sentence(n: int) -> str:
    """Las `n` preguntas que no se comparan porque Claude recuperó todas sus fuentes medidas en las mismas corridas de
    B0 (R88): la frecuencia no distingue a ninguna."""
    if n == 1:
        return ("1 question could not be compared: Claude retrieved all its tested sources with a measured effect in "
                "the same number of baseline runs, so frequency can't tell them apart.")
    return (f"{n} questions could not be compared: in each, Claude retrieved all the tested sources with a measured "
            "effect in the same number of baseline runs, so frequency can't tell them apart.")


def detectable_sentence(j: int, m: int) -> str:
    """Cuántos de `m` mayores efectos (los de las preguntas que difieren, o los de todas las comparadas) llevan la
    etiqueta "Moves your rate" (`j`). Los demás pueden ser ruido."""
    if m == 1:
        if j:
            return "That effect was detectable at this sample size."
        return f"That effect was not detectable at this sample size; it {NOISE.format('it')}"
    if j == m:
        return f"All of these {m} largest effects were detectable at this sample size."
    if j == 0:
        return f"None of these {m} largest effects were detectable at this sample size; they {NOISE.format('them')}"
    verb = "was" if j == 1 else "were"
    return f"{j} of these {m} largest effects {verb} detectable at this sample size; the rest {NOISE.format('them')}"


def _bin(x: float) -> int:
    """El centro de la barra de un efecto, en puntos enteros con el redondeo de `pts`: de −4 a +4 es 0, de +5 a +14
    es +10, de −14 a −5 es −10, y así."""
    n = max(-MAX_PTS, min(MAX_PTS, whole_points(x)))
    center = (abs(n) + BIN_PTS // 2) // BIN_PTS * BIN_PTS
    return -center if n < 0 else center


def _bin_range(center: int) -> str:
    """Los puntos que cuenta una barra: "−4 to +4", "+5 to +14"; las de los extremos terminan en ±100."""
    half = BIN_PTS // 2
    if center == 0:
        lo, hi = -(half - 1), half - 1
    elif center > 0:
        lo, hi = center - half, min(center + half - 1, MAX_PTS)
    else:
        lo, hi = max(center - half + 1, -MAX_PTS), center + half
    return f"{signed(lo)} to {signed(hi)}"


def histogram(real: list[float], placebo: list[float]) -> dict | None:
    """Los efectos de las fuentes y de los placebos, contados en barras de 10 puntos centradas en 0. None si no hay.

    Las barras van de la menor a la mayor que tiene algún efecto, con la del 0 siempre. Cada serie lleva sus conteos
    y su proporción del total de la serie: hay más fuentes que placebos, así que la gráfica compara proporciones.
    """
    if not real and not placebo:
        return None
    groups = {"real": [_bin(x) for x in real], "placebo": [_bin(x) for x in placebo]}
    used = [c for bins in groups.values() for c in bins]
    centers = list(range(min(*used, 0), max(*used, 0) + 1, BIN_PTS))
    series = []
    for key, bins in groups.items():
        n = len(bins)
        counts = [bins.count(c) for c in centers]
        series.append({"key": key, "label": SERIES[key], "n": n, "counts": counts,
                       "shares": [k / n if n else 0.0 for k in counts],
                       "legend": f"{SERIES[key]} ({n} effect{'' if n == 1 else 's'})"})
    return {"bins": [{"tick": signed(c), "range": _bin_range(c)} for c in centers], "series": series}
