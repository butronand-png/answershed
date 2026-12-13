"""Lanza el estudio público de CRMs, lo lista en `/study` o lo exporta. En modo `live` gasta dinero.

Uso: uv run python -m scripts.create_study [--country US] [--yes-spend] [--base-url http://localhost:8000]
     uv run python -m scripts.create_study --publish ID [ID ...]
     uv run python -m scripts.create_study --export ID [ID ...] --out ARCHIVO.json

Sin --publish ni --export, crea un experimento en modo estudio (sin marca, competidores ni fuentes) por cada pregunta
de `data/study/crm_queries.txt` y lo encola para el worker, por el mismo camino que `scripts/launch.py` y el admin
(`app.queue.create_and_enqueue`). --country es el país desde el que buscan todas sus corridas (por omisión US; solo
los de `app.countries`). Valida todas las preguntas antes de crear alguna y siempre imprime la estimación
total. En modo `live` sin --yes-spend solo imprime el plan y sale con 0, sin abrir la base ni la cola. Si el total
pasa de MAX_DAILY_USD, avisa que el tope diario pausará el estudio (en `replay` no se gasta: no hay aviso). Imprime
cada experimento en cuanto queda encolado; si crear o encolar uno falla, dice cuántos ya están en la cola (en `live`
ya gastan) y sale con 1, para que nadie vuelva a lanzar el estudio sin revisar el admin.

Es lo único que crea experimentos con `public_study` (R90): solo esos pueden salir en el estudio público.

--publish lista esos experimentos en el estudio público (`is_public`). Si alguno no existe, no terminó, no tiene
reporte o no es del estudio (`app.study.is_publishable`: lo creó este script, sin fuentes y con el líder de B0 como
marca analizada), no lista ninguno y sale con 1.

--export escribe un arreglo JSON con el volcado de cada experimento (`Store.dump_experiment`), el que lee
`scripts/import_reports.py` para llevar el estudio a otra máquina. El paso 3 del plan sube ese archivo al repo, que
es público, así que acepta las mismas que --publish, todos o ninguno: si alguno no existe, no terminó, no tiene
reporte o no es del estudio, no escribe nada y sale con 1. Los del estudio sin listar sí se exportan (el plan exporta
las 10 preguntas, también las retenidas por una alerta de calidad) y conservan is_public=false; al final dice cuáles
son, porque sus enlaces quedan en el archivo. Se escribe en un temporal del mismo directorio y luego se renombra
(`os.replace`).

El script nunca llama a la API: las corridas las hace el worker.
"""
from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from app.config import Settings, get_settings
from app.countries import DEFAULT_SEARCH_COUNTRY, country_arg, search_location
from app.inputs import ExperimentInputs, validate_experiment_inputs
from app.store import Store
from app.study import is_publishable
from scripts.export_replay import write_atomically
from scripts.launch import launch, open_arq_pool, open_store

QUERIES = Path(__file__).resolve().parent.parent / "data" / "study" / "crm_queries.txt"
DAILY_CAP = ("The daily cap ({:.2f} USD) will pause the study; resume it after 00:00 UTC or raise MAX_DAILY_USD for "
             "this run.")
NOT_STUDY = ("experiment {} is not a study experiment (created by create_study, with no sources and the baseline leader "
             "as the analyzed brand)")
DEMO_NOTE = " (with the arms recorded in demo.json)"


def read_queries(path: Path) -> list[str]:
    """Una pregunta por línea, sin espacios a los lados; las líneas en blanco no cuentan."""
    return [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def study_inputs(queries: list[str], settings: Settings,
                 country: str = DEFAULT_SEARCH_COUNTRY) -> list[ExperimentInputs]:
    """Valida cada pregunta con las reglas del formulario, en modo estudio y con el mismo país de búsqueda. Lanza
    `ValueError` con su número."""
    inputs = []
    for i, query in enumerate(queries, 1):
        try:
            inputs.append(validate_experiment_inputs(query=query, brand=None, aliases_text=None,
                                                     competitors_text=None, sources_text=None, settings=settings,
                                                     country=country))
        except ValueError as e:
            raise ValueError(f"Question {i} is not valid: {e}") from None
    return inputs


async def create_study(*, store: Store, pool, settings: Settings, inputs: list[ExperimentInputs], base_url: str) -> int:
    """Crea y encola un experimento por pregunta, en orden, en `pool` (un pool de arq) con `scripts.launch.launch`.

    Imprime cada uno en cuanto queda encolado: en `live` ya gasta aunque el ciclo se corte después. Si crear o encolar
    uno falla (Postgres o Redis a media corrida), dice cuántos quedaron encolados, no sigue y devuelve 1; si no, 0.
    """
    for i, x in enumerate(inputs):
        try:
            exp_id, url, recorded = await launch(store=store, queue=pool, settings=settings, inputs=x,
                                                 base_url=base_url, public_study=True)
        except Exception as e:  # sin traceback: lo que importa es cuántos quedaron en la cola
            print(f"Stopped after {i} of {len(inputs)} questions: {str(e) or type(e).__name__}", flush=True)
            print("The experiments above are already queued; check /admin before running again.", flush=True)
            return 1
        print(f"Experiment {exp_id} queued: {url}" + (DEMO_NOTE if recorded else ""), flush=True)
    return 0


async def _create_all(settings: Settings, inputs: list[ExperimentInputs], base_url: str) -> int:
    async with open_store(settings) as store, open_arq_pool(settings) as pool:
        return await create_study(store=store, pool=pool, settings=settings, inputs=inputs, base_url=base_url)


async def _dumps(store: Store, ids: list[int]) -> tuple[list[dict], list[str]]:
    """El volcado de cada experimento y, aparte, por qué no se puede listar ni exportar alguno: no existe, no terminó,
    no tiene reporte o no es del estudio (`is_publishable`). `/study` no muestra otros, y el archivo de --export va al
    repo público: el enlace secreto de un experimento del cliente no debe quedar en ninguno de los dos."""
    dumps, problems = [], []
    for exp_id in ids:
        try:
            dump = await store.dump_experiment(exp_id)
        except ValueError as e:
            problems.append(str(e))
            continue
        if not is_publishable(dump):
            problems.append(NOT_STUDY.format(exp_id))
        else:
            dumps.append(dump)
    return dumps, problems


async def _publish(settings: Settings, ids: list[int]) -> list[str]:
    async with open_store(settings) as store:
        _, problems = await _dumps(store, ids)
        if not problems:
            for exp_id in ids:
                await store.set_public(exp_id, True)
        return problems


async def _export(settings: Settings, ids: list[int]) -> tuple[list[dict], list[str]]:
    async with open_store(settings) as store:
        return await _dumps(store, ids)


def _create_main(settings: Settings, yes_spend: bool, base_url: str, country: str = DEFAULT_SEARCH_COUNTRY) -> int:
    try:
        queries = read_queries(QUERIES)
        if not queries:
            raise ValueError(f"{QUERIES} has no questions.")
        inputs = study_inputs(queries, settings, country)
    except (OSError, ValueError) as e:
        print(e)
        return 1
    live = settings.engine_mode == "live"
    total = sum(x.est_cost_usd for x in inputs)
    print(f"Study: {len(inputs)} question{'' if len(inputs) == 1 else 's'} in {settings.engine_mode} mode.")
    print(f"Search country: {search_location(country)}.")
    for i, x in enumerate(inputs, 1):
        print(f"  {i}. {x.query} (about {x.est_cost_usd:.2f} USD)")
    if not live:
        print(f"Estimated total: {total:.2f} USD in live mode; replay mode does not call the API.")
    else:
        print(f"Estimated total: {total:.2f} USD.")
        if total > settings.max_daily_usd:
            print(DAILY_CAP.format(settings.max_daily_usd))
        if not yes_spend:
            print("Live mode: nothing was created. Pass --yes-spend to launch the study.")
            return 0
    return asyncio.run(_create_all(settings, inputs, base_url))


def _publish_main(settings: Settings, ids: list[int]) -> int:
    problems = asyncio.run(_publish(settings, ids))
    if problems:
        for problem in problems:
            print(f"Cannot publish: {problem}.")
        print("Nothing was published.")
        return 1
    print(f"Listed in the public study: {', '.join(map(str, ids))}.")
    return 0


def _export_main(settings: Settings, ids: list[int], out: Path) -> int:
    dumps, problems = asyncio.run(_export(settings, ids))
    if problems:
        for problem in problems:
            print(f"Cannot export: {problem}.")
        print("No file was written.")
        return 1
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        write_atomically({out: json.dumps(dumps, ensure_ascii=False, indent=2) + "\n"})
    except OSError as e:
        print(f"Cannot write {out}: {e}")
        return 1
    print(f"Wrote {len(dumps)} experiment{'' if len(dumps) == 1 else 's'} to {out}.")
    unlisted = [exp_id for exp_id, dump in zip(ids, dumps, strict=True) if not dump["is_public"]]
    if unlisted:
        print(f"Exported unlisted: {', '.join(map(str, unlisted))}. Their report links are in the file, so anyone who "
              "can read the repo can open them.")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    action = ap.add_mutually_exclusive_group()
    action.add_argument("--publish", nargs="+", type=int, metavar="ID", help="lista estos experimentos en /study")
    action.add_argument("--export", nargs="+", type=int, metavar="ID",
                        help="escribe en --out los volcados de estos experimentos del estudio (terminados, con "
                             "reporte); el archivo va al repo público")
    ap.add_argument("--out", type=Path, help="el archivo .json de --export")
    ap.add_argument("--country", type=country_arg, default=DEFAULT_SEARCH_COUNTRY,
                    help="país de búsqueda de todo el estudio, ISO de dos letras (US, MX, ...); por omisión US")
    ap.add_argument("--yes-spend", action="store_true", help="confirma el gasto en modo live")
    ap.add_argument("--base-url", default="http://localhost:8000")
    args = ap.parse_args(argv)
    if (args.export is None) != (args.out is None):
        ap.error("--export and --out go together")

    settings = get_settings()
    if args.publish:
        return _publish_main(settings, list(dict.fromkeys(args.publish)))
    if args.export:
        return _export_main(settings, list(dict.fromkeys(args.export)), args.out)
    return _create_main(settings, args.yes_spend, args.base_url, args.country)


if __name__ == "__main__":
    raise SystemExit(main())
