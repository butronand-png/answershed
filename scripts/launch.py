"""Crea un experimento y lo encola para el worker. En modo `live` gasta dinero.

Uso: uv run python -m scripts.launch --query Q [--brand B] [--aliases "a, b"] [--competitor C]...
                                     [--source S]... [--country US] [--yes-spend] [--base-url http://localhost:8000]

Valida las entradas con las mismas reglas del formulario web. En modo `live` (ENGINE_MODE=live) sin
--yes-spend solo imprime la estimación y sale con 1: no abre la base ni la cola. Si no hay marca ni
fuentes, es modo estudio. --country es el país desde el que busca cada corrida (por omisión US; solo los de
`app.countries`). Imprime el modo y la estimación antes de crear el experimento, y luego su id y la URL
del reporte.

En modo `replay`, si `demo.json` (junto a REPLAY_PATH) trae brazos y la misma pregunta y fuentes, crea esos
brazos grabados antes de encolar (`app.queue.create_and_enqueue`) e imprime si los usó.
"""
from __future__ import annotations

import argparse
import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from arq import create_pool
from arq.connections import RedisSettings

from app.config import Settings, get_settings
from app.countries import DEFAULT_SEARCH_COUNTRY, country_arg, search_location
from app.demo import demo_path
from app.inputs import ExperimentInputs, validate_experiment_inputs
from app.queue import ArqQueue, create_and_enqueue
from app.store import Store


async def launch(*, store: Store, queue, settings: Settings, inputs: ExperimentInputs, base_url: str,
                 public_study: bool = False) -> tuple[int, str, bool]:
    """Crea el experimento y lo encola en `queue`, un pool de arq, como el admin (`create_and_enqueue`).

    Devuelve (id, URL del reporte, si usó los brazos grabados de la demo). `public_study` solo lo pide
    `scripts.create_study` (R90); `main` nunca.
    """
    exp_id, token, recorded = await create_and_enqueue(store, ArqQueue(queue), settings, inputs,
                                                       public_study=public_study)
    return exp_id, f"{base_url.rstrip('/')}/r/{token}", recorded


@asynccontextmanager
async def open_store(settings: Settings) -> AsyncIterator[Store]:
    """El Store de `DATABASE_URL` con el esquema aplicado; lo cierra al salir. También lo usa `scripts.create_study`."""
    store = await Store.open(settings.database_url)
    try:
        await store.apply_schema()
        yield store
    finally:
        await store.close()


@asynccontextmanager
async def open_arq_pool(settings: Settings) -> AsyncIterator:
    """El pool de arq en `REDIS_URL`, la cola del worker; lo cierra al salir. También lo usa `scripts.create_study`."""
    pool = await create_pool(RedisSettings.from_dsn(settings.redis_url))
    try:
        yield pool
    finally:
        await pool.aclose()


async def _launch_main(settings: Settings, inputs: ExperimentInputs, base_url: str) -> tuple[int, str, bool]:
    async with open_store(settings) as store, open_arq_pool(settings) as queue:
        return await launch(store=store, queue=queue, settings=settings, inputs=inputs, base_url=base_url)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--query", required=True)
    ap.add_argument("--brand", default="")
    ap.add_argument("--aliases", default="", help='alias de la marca separados por comas: "a, b"')
    ap.add_argument("--competitor", action="append", default=[], help="se puede repetir")
    ap.add_argument("--source", action="append", default=[], help="dominio o dominio/ruta; se puede repetir")
    ap.add_argument("--country", type=country_arg, default=DEFAULT_SEARCH_COUNTRY,
                    help="país de búsqueda, código ISO de dos letras (US, MX, ...); por omisión US")
    ap.add_argument("--yes-spend", action="store_true", help="confirma el gasto en modo live")
    ap.add_argument("--base-url", default="http://localhost:8000")
    args = ap.parse_args(argv)

    settings = get_settings()
    try:
        inputs = validate_experiment_inputs(
            query=args.query, brand=args.brand, aliases_text=args.aliases,
            competitors_text="\n".join(args.competitor), sources_text="\n".join(args.source), settings=settings,
            country=args.country)
    except ValueError as e:
        print(e)
        return 1
    if settings.engine_mode == "live" and not args.yes_spend:
        print(f"Live mode: this experiment would cost about {inputs.est_cost_usd:.2f} USD "
              f"(limit {settings.max_experiment_usd:.2f} USD).\nPass --yes-spend to launch it.")
        return 1

    # Antes de crear nada: con --yes-spend, el worker puede empezar a pagar en cuanto el experimento queda en la cola.
    print(f"Mode: {settings.engine_mode}. Estimated cost: {inputs.est_cost_usd:.2f} USD.", flush=True)
    exp_id, url, recorded = asyncio.run(_launch_main(settings, inputs, args.base_url))
    print(f"Experiment {exp_id} queued.\nReport: {url}")
    print(f"Search country: {search_location(inputs.search_country)}.")
    if settings.engine_mode == "replay":
        demo = demo_path(settings)
        print(f"Using the arms recorded in {demo}." if recorded else
              f"Not using recorded arms: {demo} is missing, has no arms, or has another question or sources.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
