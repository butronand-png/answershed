"""Siembra la pila de dominios (domain_pool) que sirve para elegir placebos.

Uso:
  uv run python -m scripts.seed_domain_pool --from-day1 spike-dia1/datos/corridas.jsonl
      Reescribe data/domain_pool.txt (un dominio por línea) con los dominios de las corridas del día 1.
      No toca la base de datos.
  uv run python -m scripts.seed_domain_pool [--file data/domain_pool.txt]
      Abre la base (DATABASE_URL), aplica el esquema e inserta los dominios del archivo.
"""
from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from app.config import get_settings
from app.domains import read_pool_file, registrable_domain
from app.store import Store

ROOT = Path(__file__).resolve().parent.parent
POOL_FILE = ROOT / "data" / "domain_pool.txt"


def domains_from_day1(path: Path | str) -> list[str]:
    """Dominios registrables únicos (ordenados) de los resultados de todas las corridas de un JSONL del día 1."""
    found: set[str] = set()
    with open(path, encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            for r in json.loads(line).get("results") or []:
                domain = registrable_domain(r.get("url") or "")
                if domain:
                    found.add(domain)
    return sorted(found)


async def seed(store: Store, path: Path | str) -> int:
    domains = read_pool_file(path)
    await store.add_to_pool(domains)
    return len(domains)


async def _seed_main(path: Path) -> int:
    settings = get_settings()
    store = await Store.open(settings.database_url)
    try:
        await store.apply_schema()
        return await seed(store, path)
    finally:
        await store.close()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--file", type=Path, default=POOL_FILE, help="archivo con un dominio por línea")
    ap.add_argument("--from-day1", type=Path, metavar="PATH", help="reescribe --file desde un JSONL del día 1")
    args = ap.parse_args(argv)

    if args.from_day1:
        domains = domains_from_day1(args.from_day1)
        args.file.parent.mkdir(parents=True, exist_ok=True)
        args.file.write_text("".join(d + "\n" for d in domains), encoding="utf-8")
        print(f"Wrote {len(domains)} domains to {args.file}")
        return 0
    count = asyncio.run(_seed_main(args.file))
    print(f"Seeded {count} domains from {args.file}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
