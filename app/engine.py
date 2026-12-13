"""Motores: `ClaudeEngine` (API en vivo) y `ReplayEngine` (corridas grabadas en JSONL)."""
from __future__ import annotations

import json
import logging
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from app.domains import registrable_domain
from app.pricing import Usage, model_prices, usage_cost, usage_from_sdk

log = logging.getLogger(__name__)

MAX_REQUESTS = 4  # peticiones por corrida (1 + hasta 3 continuaciones de pause_turn)


@dataclass(frozen=True)
class RunRequest:
    query: str
    arm_code: str
    idx: int
    blocked: tuple[str, ...] = ()
    search: bool = True
    country: str | None = None  # el país de búsqueda del experimento (app.countries); None = sin user_location


@dataclass
class RunResult:
    text: str
    results: list[dict]  # {search, pos, url, domain, title}
    cited: list[dict]  # {url, domain, title}
    usage: Usage
    cost_usd: float
    stop_reason: str | None
    search_errors: list[str] = field(default_factory=list)
    brands: list[dict] | None = None

    def to_json(self) -> dict:
        return {
            "text": self.text,
            "results": self.results,
            "cited": self.cited,
            "usage": {
                "input_tokens": self.usage.input_tokens,
                "output_tokens": self.usage.output_tokens,
                "searches": self.usage.searches,
            },
            "cost_usd": self.cost_usd,
            "stop_reason": self.stop_reason,
            "search_errors": self.search_errors,
            "brands": self.brands,
        }

    @classmethod
    def from_json(cls, d: dict) -> RunResult:
        return cls(
            text=d["text"],
            results=[dict(r) for r in d["results"]],
            cited=[dict(c) for c in d["cited"]],
            usage=Usage(**d["usage"]),
            cost_usd=d["cost_usd"],
            stop_reason=d.get("stop_reason"),
            search_errors=list(d.get("search_errors") or []),
            brands=[dict(b) for b in d["brands"]] if d.get("brands") is not None else None,
        )


class ClaudeEngine:
    charges = True  # cada corrida es una llamada pagada

    def __init__(self, client, *, model: str, tool_version: str, max_uses: int, max_tokens: int):
        model_prices(model)  # ValueError antes de cualquier llamada si el modelo no tiene precios (M2)
        self.client = client
        self.model = model
        self.tool_version = tool_version
        self.max_uses = max_uses
        self.max_tokens = max_tokens

    def tool(self, blocked: tuple[str, ...] | list[str] = (), country: str | None = None) -> dict:
        t: dict = {"type": self.tool_version, "name": "web_search", "max_uses": self.max_uses}
        if self.tool_version != "web_search_20250305":
            t["allowed_callers"] = ["direct"]  # resultados crudos, sin filtrado por código
        if blocked:
            t["blocked_domains"] = list(blocked)
        if country:
            # Buscar como si fuera desde ese país. Sin país no se manda: el proveedor usa su ubicación por omisión.
            t["user_location"] = {"type": "approximate", "country": country}
        return t

    async def run(self, req: RunRequest) -> RunResult:
        messages: list = [{"role": "user", "content": req.query}]
        base: dict = {"model": self.model, "max_tokens": self.max_tokens}
        if req.search:
            base["tools"] = [self.tool(req.blocked, req.country)]
        blocks: list = []
        usage = Usage()
        cost = 0.0
        stop: str | None = None
        container_id: str | None = None
        try:
            for _ in range(MAX_REQUESTS):
                kwargs = dict(base, messages=list(messages))
                if container_id:
                    kwargs["container"] = container_id
                msg = await self.client.messages.create(**kwargs)
                blocks += list(msg.content)
                u = usage_from_sdk(msg.usage)
                usage += u
                cost += usage_cost(u, self.model)  # por petición: la tarifa alta depende de cada una
                stop = msg.stop_reason
                cid = getattr(getattr(msg, "container", None), "id", None)
                if cid:
                    container_id = cid
                if stop != "pause_turn":
                    break
                messages.append({"role": "assistant", "content": msg.content})
            return self._parse(blocks, usage, cost, stop)
        except Exception as e:
            # Lo ya cobrado no se pierde: el runner lo lee para registrar el gasto de la falla.
            e.partial_cost_usd = cost
            e.partial_usage = usage
            raise

    @staticmethod
    def _parse(blocks: list, usage: Usage, cost: float, stop: str | None) -> RunResult:
        text: list[str] = []
        gap = False  # hubo un bloque que no es texto desde el último texto
        results: list[dict] = []
        cited: list[dict] = []
        search_errors: list[str] = []
        search_idx = -1
        for b in blocks:
            if b.type == "text":
                # La API parte una respuesta con citas en varios bloques contiguos: se pegan sin corte.
                if text and gap:
                    text.append("\n\n")
                gap = False
                text.append(b.text)
                for c in getattr(b, "citations", None) or []:
                    url = getattr(c, "url", None)
                    if url:
                        cited.append({"url": url, "domain": registrable_domain(url), "title": getattr(c, "title", None)})
            elif b.type == "server_tool_use":
                gap = True
                search_idx += 1
            elif b.type == "web_search_tool_result":
                gap = True
                content = b.content
                if isinstance(content, list):
                    for pos, r in enumerate(content):
                        results.append({"search": search_idx, "pos": pos, "url": r.url,
                                        "domain": registrable_domain(r.url), "title": r.title})
                else:
                    search_errors.append(getattr(content, "error_code", None) or str(content))
        return RunResult(text="".join(text), results=results, cited=cited, usage=usage, cost_usd=cost,
                         stop_reason=stop, search_errors=search_errors)


class ReplayMiss(LookupError):
    """No hay corrida grabada para esa (query, arm_code)."""


class ReplayEngine:
    charges = False  # repetir una grabación no cuesta: el costo grabado no se cobra

    def __init__(self, records: list[dict]):
        grouped: dict[tuple[str, str], list[dict]] = defaultdict(list)
        for rec in records:
            grouped[(rec["query"], rec["arm_code"])].append(rec)
        self._by_key = {k: sorted(v, key=lambda r: r["idx"]) for k, v in grouped.items()}

    @classmethod
    def from_jsonl(cls, path) -> ReplayEngine:
        # Solo "\n" separa registros: splitlines() también corta en U+2028, U+2029 y U+0085, que pueden venir
        # sin escapar dentro de un texto o un título.
        lines = Path(path).read_text(encoding="utf-8").split("\n")
        return cls([json.loads(line) for line in lines if line.strip()])

    async def run(self, req: RunRequest) -> RunResult:
        # El país no cuenta: la grabación ya trae lo que se buscó.
        recs = self._by_key.get((req.query, req.arm_code))
        if not recs:
            raise ReplayMiss(f"no recorded run for arm {req.arm_code!r} and query {req.query!r}")
        return RunResult.from_json(recs[req.idx % len(recs)]["result"])


def make_engine(settings) -> ClaudeEngine | ReplayEngine:
    if settings.engine_mode == "live":
        if not settings.anthropic_api_key:
            raise ValueError("ANTHROPIC_API_KEY is required when engine_mode is 'live'")
        import anthropic

        client = anthropic.AsyncAnthropic(api_key=settings.anthropic_api_key, max_retries=6)
        return ClaudeEngine(
            client,
            model=settings.engine_model,
            tool_version=settings.search_tool_version,
            max_uses=settings.max_uses,
            max_tokens=settings.max_tokens,
        )
    path = Path(settings.replay_path)
    if not path.exists():
        log.warning("Replay file %s not found; every run will raise ReplayMiss", path)
        return ReplayEngine([])
    return ReplayEngine.from_jsonl(path)
