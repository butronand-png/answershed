"""La cola de experimentos: crear un experimento, aplicar los brazos grabados de la demo y encolarlo.

`create_and_enqueue` es el único camino que lanza un experimento (el formulario del admin, `scripts/launch.py`
y el estudio). Fija el modo, el modelo y la versión de la herramienta desde la configuración del servidor,
crea los brazos grabados antes de encolar y encola con el trabajo y el id que espera el worker de arq.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from app.config import Settings
from app.demo import apply_recorded_arms
from app.inputs import ExperimentInputs

if TYPE_CHECKING:
    from app.store import Store

EXPERIMENT_JOB = "experiment_job"  # la función del worker (app.worker.experiment_job); arq la llama por su nombre


def job_id(exp_id: int) -> str:
    """El id del trabajo de arq de un experimento: arq no encola dos veces el mismo id."""
    return f"exp-{exp_id}"


class Queue(Protocol):
    async def enqueue_experiment(self, exp_id: int) -> None: ...


class ArqQueue:
    """La cola de arq, con el trabajo y el id (`exp-{id}`) que espera el worker; arq no repite un id en cola."""

    def __init__(self, pool) -> None:
        self._pool = pool

    async def enqueue_experiment(self, exp_id: int) -> None:
        await self._pool.enqueue_job(EXPERIMENT_JOB, exp_id, _job_id=job_id(exp_id))


class MemoryQueue:
    """Cola en memoria para las pruebas: guarda los ids encolados en `.ids`."""

    def __init__(self) -> None:
        self.ids: list[int] = []

    async def enqueue_experiment(self, exp_id: int) -> None:
        self.ids.append(exp_id)


async def create_and_enqueue(store: Store, queue: Queue, settings: Settings, inputs: ExperimentInputs, *,
                             public_study: bool = False) -> tuple[int, str, bool]:
    """Crea el experimento con entradas ya validadas y lo encola. Devuelve (id, public_token, si usó los brazos
    grabados de la demo).

    El modo, el modelo y la versión de la herramienta salen de `settings`, nunca de quien lanza: el worker
    rechaza un experimento de otro modo (R46). `public_study` solo lo pide `scripts/create_study.py` (R90); el admin y
    `scripts/launch.py` nunca.
    """
    exp_id, token = await store.create_experiment(
        query=inputs.query, brand=inputs.brand, brand_aliases=inputs.brand_aliases, competitors=inputs.competitors,
        sources=inputs.sources, engine_mode=settings.engine_mode, model=settings.engine_model,
        tool_version=settings.search_tool_version, est_cost_usd=inputs.est_cost_usd, public_study=public_study,
        search_country=inputs.search_country)
    # Antes de encolar: en replay, la demo repite sus brazos grabados aunque la pila de dominios haya crecido.
    recorded = await apply_recorded_arms(store, exp_id, query=inputs.query, sources=inputs.sources, settings=settings)
    await queue.enqueue_experiment(exp_id)
    return exp_id, token, recorded
