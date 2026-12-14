"""Siembra en /feedback las 8 ideas del equipo (§5.7 de la spec del tablero).

Uso:
  uv run python -m scripts.seed_feedback
      Solo imprime lo que haría: cada idea con su estado. No toca la base de datos.
  uv run python -m scripts.seed_feedback --yes [--shipped "Export the report to PDF" ...]
      Abre la base (DATABASE_URL), aplica el esquema e inserta las ideas cuyo título todavía no existe.

Es idempotente: busca por título y nunca duplica ni cambia una idea que ya está (su estado lo cambia el admin). Todas
entran con from_team, sin correo y con 0 votos. Un título pasado en --shipped entra como shipped; los demás, con el
estado de la tabla. La única excepción es una idea con un título viejo de RENAMED: antes de insertar, toma el título y
la descripción nuevos, y conserva sus votos y su estado.
"""
from __future__ import annotations

import argparse
import asyncio

from app.config import get_settings
from app.store import Store

# (título, descripción, estado si no va en --shipped)
IDEAS = (
    ("Test a second AI model", "Run the same experiment on a second model from another AI developer.", "in_progress"),
    ("Test Gemini and Google AI Mode", "See which sources move Google's AI answers.", "under_review"),
    ("Compare engines side by side", "The same sources, tested on two AIs in one report.", "under_review"),
    ("Measure a competitor's sources", "See which sites carry a rival's recommendation.", "planned"),
    ("Automatic re-test every quarter", "Get alerted if a source stops mattering.", "under_review"),
    ("Test more questions at once", "Run several buying questions in one experiment.", "under_review"),
    ("Test pages, not just domains", "Block one G2 page or one article instead of the whole site.", "under_review"),
    ("Export the report to PDF", "A version you can send to your boss.", "planned"),
)

# Título viejo → título nuevo. El viejo nombraba al segundo modelo, que el sitio no nombra; se corrige también en la
# base ya sembrada, para que la siembra no deje la idea vieja junto a la nueva.
RENAMED = {"Test ChatGPT too": "Test a second AI model"}


def plan(shipped: set[str]) -> list[tuple[str, str, str]]:
    """Las ideas con el estado con que entrarían: shipped si su título va en `shipped`."""
    return [(title, body, "shipped" if title in shipped else status) for title, body, status in IDEAS]


async def seed(store: Store, shipped: set[str]) -> int:
    """Inserta las ideas cuyo título no existe todavía, en cualquier estado. Devuelve cuántas insertó.

    Antes renombra las ideas con un título viejo de RENAMED, salvo si el título nuevo ya existe (eso lo resuelve el
    admin). Las rechazadas no se tocan: no salen en el tablero."""
    await _rename_old_titles(store)
    existing = await store.idea_titles()
    added = 0
    for title, body, status in plan(shipped):
        if title in existing:
            continue
        await store.add_idea(title=title, body=body, email=None, consent_text=None, ip_hash=None, from_team=True,
                             status=status)
        added += 1
    return added


async def _rename_old_titles(store: Store) -> None:
    bodies = {title: body for title, body, _ in IDEAS}
    titles = await store.idea_titles()
    for row in await store.published_ideas_admin() + await store.pending_ideas():
        new = RENAMED.get(row["title"])
        if new is not None and new not in titles:
            await store.update_idea(row["id"], title=new, body=bodies[new])
            titles.add(new)


async def _seed_main(shipped: set[str]) -> int:
    store = await Store.open(get_settings().database_url)
    try:
        await store.apply_schema()
        return await seed(store, shipped)
    finally:
        await store.close()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--yes", action="store_true", help="escribe en la base; sin esto solo imprime el plan")
    ap.add_argument("--shipped", action="append", default=[], metavar="TITLE",
                    help="título que entra como shipped (se repite)")
    args = ap.parse_args(argv)
    titles = {title for title, _, _ in IDEAS}
    unknown = [t for t in args.shipped if t not in titles]
    if unknown:
        ap.error(f"--shipped takes the exact title of a seeded idea, not {', '.join(map(repr, unknown))}")
    shipped = set(args.shipped)

    if not args.yes:
        for title, _, status in plan(shipped):
            print(f"{status}: {title}")
        print("Nothing was written. Run again with --yes to add the ideas whose title doesn't exist yet.")
        return 0
    added = asyncio.run(_seed_main(shipped))
    print(f"Added {added} of {len(IDEAS)} ideas ({len(IDEAS) - added} already present)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
