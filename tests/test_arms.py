from app.arms import CONTROL_BLOCK, baseline_arms, domain_frequency, intervention_arms
from app.domains import Source


def _b0():
    return [{"g2.com", "reddit.com", "capterra.com"}] * 10 + [{"g2.com", "zapier.com"}] * 5


POOL = [f"p{i}.com" for i in range(30)]


def _b0_wide():
    """20 dominios con frecuencias distintas: d00 sale en las 20 corridas, d01 en 19, ..., d19 en 1."""
    return [{f"d{j:02d}.com" for j in range(20 - i)} for i in range(20)]


def _entries(domains):
    return tuple(e for d in domains for e in (d, f"www.{d}"))


def test_baseline_arms():
    b0, sb = baseline_arms(60, 20)
    assert (b0.code, b0.kind, b0.n, b0.dose, b0.search) == ("B0", "baseline", 60, 0, True)
    assert (sb.code, sb.kind, sb.n, sb.search) == ("SB", "no_search", 20, False)


def test_baseline_sends_a_control_block():
    # Mandar una lista de bloqueo cambia la respuesta aunque nada de la lista aparezca (13 dic: Insightly en 3 de 40
    # respuestas sin lista y en 20 de 40 bloqueando example.com). B0 manda example.com, que nunca sale en una búsqueda,
    # para que la línea base y cada fuente se pidan igual y solo cambie qué se bloquea. SB no tiene búsqueda.
    b0, sb = baseline_arms(60, 20)
    assert b0.blocked == CONTROL_BLOCK == ("example.com", "www.example.com")
    assert sb.blocked == ()


def test_domain_frequency_order():
    assert domain_frequency(_b0()) == [("g2.com", 15), ("capterra.com", 10), ("reddit.com", 10), ("zapier.com", 5)]


def test_client_sources_doses_and_placebos():
    arms, notes = intervention_arms(sources=[Source("g2.com"), Source("g2.com", "categories/crm")],
                                    b0_domains=_b0(), pool=POOL, seed="q", n_arm=30)
    assert [a.code for a in arms if a.kind == "source"] == ["SRC:g2.com", "SRC:g2.com/categories/crm"]
    assert arms[1].blocked == ("g2.com/categories/crm", "www.g2.com/categories/crm")
    assert [a.code for a in arms if a.kind == "dose"] == ["D2", "D4"]
    assert any(n.startswith("D8 skipped") for n in notes) and any(n.startswith("D16 skipped") for n in notes)
    d4 = next(a for a in arms if a.code == "D4")
    assert d4.blocked[:8] == ("g2.com", "www.g2.com", "capterra.com", "www.capterra.com",
                              "reddit.com", "www.reddit.com", "zapier.com", "www.zapier.com")
    assert len(d4.blocked) == 32  # completado a 16 dominios con los de P16
    pl = [a for a in arms if a.kind == "placebo"]
    p16 = next(a for a in arms if a.kind == "placebo_dose")
    assert len(pl) == 2 and p16.code == "P16" and len(p16.blocked) == 32
    assert not ({a.target for a in pl} & {"g2.com", "reddit.com", "capterra.com", "zapier.com"})
    assert all(a.n == 30 for a in arms)


def test_study_mode_is_deterministic_and_uses_top5():
    a1, _ = intervention_arms(sources=[], b0_domains=_b0(), pool=POOL, seed="q", n_arm=30)
    a2, _ = intervention_arms(sources=[], b0_domains=_b0(), pool=POOL, seed="q", n_arm=30)
    assert a1 == a2
    assert [a.code for a in a1 if a.kind == "source"] == ["SRC:g2.com", "SRC:capterra.com", "SRC:reddit.com", "SRC:zapier.com"]


def test_small_pool_is_reported():
    arms, notes = intervention_arms(sources=[], b0_domains=_b0(), pool=["a.com", "b.com", "c.com"], seed="q", n_arm=30)
    assert [a.code for a in arms if a.kind == "placebo_dose"] == ["P1"]
    assert any("placebo" in n for n in notes)


def test_empty_b0_in_study_mode_has_no_source_or_dose_arms():
    arms, notes = intervention_arms(sources=[], b0_domains=[], pool=POOL, seed="q", n_arm=30)
    assert not [a for a in arms if a.kind in ("source", "dose")]
    assert [n for n in notes if n.startswith("D")] == [
        f"D{k} skipped: only 0 domains retrieved in baseline" for k in (2, 4, 8, 16)
    ]


def test_subdomain_source_excludes_its_host_and_registrable_domain():
    pool = ["blog.hubspot.com", "hubspot.com", "x.com", "y.com", "z.com"]
    arms, _ = intervention_arms(sources=[Source("blog.hubspot.com")], b0_domains=[], pool=pool, seed="q", n_arm=30)
    chosen = {a.target for a in arms if a.kind == "placebo"}
    in_p = {entry.removeprefix("www.") for a in arms if a.kind == "placebo_dose" for entry in a.blocked}
    assert chosen | in_p == {"x.com", "y.com", "z.com"}


def test_single_candidate_gives_one_placebo_and_skips_p16():
    arms, notes = intervention_arms(sources=[], b0_domains=_b0(), pool=["only.com"], seed="q", n_arm=30)
    pl = [a for a in arms if a.kind == "placebo"]
    assert [a.code for a in pl] == ["PL:only.com"]
    assert not [a for a in arms if a.kind == "placebo_dose"]
    assert "only 1 placebo domains available for PL arms" in notes
    assert "P16 skipped: no placebo domains left" in notes


def test_different_seed_gives_different_placebos():
    def chosen(seed):
        arms, _ = intervention_arms(sources=[], b0_domains=_b0(), pool=POOL, seed=seed, n_arm=30)
        return [a.target for a in arms if a.kind == "placebo"]

    assert chosen("q") != chosen("otra pregunta")


def test_field_values_per_arm_kind():
    b0, sb = baseline_arms(60, 20)
    assert (b0.target, b0.dose, b0.blocked) == (None, 0, CONTROL_BLOCK)
    assert (sb.target, sb.dose, sb.blocked) == (None, None, ())

    arms, _ = intervention_arms(sources=[Source("g2.com", "categories/crm")], b0_domains=_b0(),
                                pool=POOL, seed="q", n_arm=30)
    by_kind = {}
    for a in arms:
        by_kind.setdefault(a.kind, a)
    src, dose, pl, pd = (by_kind[k] for k in ("source", "dose", "placebo", "placebo_dose"))
    assert (src.target, src.dose) == ("g2.com/categories/crm", None)
    assert (dose.code, dose.target, dose.dose) == ("D2", None, 2)
    assert (pl.target, pl.dose, pl.code) == (pl.target, None, f"PL:{pl.target}")
    assert pl.blocked == (pl.target, f"www.{pl.target}")
    assert (pd.target, pd.dose, pd.code) == (None, 16, "P16")
    assert all(a.search is True and a.n == 30 for a in arms)


def test_dose_arms_block_16_domains_topped_up_with_the_p16_domains():
    # Cada punto de la curva bloquea 16 dominios: los k más recuperados en B0 y, para completar, los primeros de P16.
    # Así P16 es el punto 0 de la misma familia y el largo de la lista no cambia entre puntos.
    arms, notes = intervention_arms(sources=[], b0_domains=_b0_wide(), pool=POOL, seed="q", n_arm=30)
    p16 = next(a for a in arms if a.kind == "placebo_dose")
    doses = [a for a in arms if a.kind == "dose"]
    assert [a.dose for a in doses] == [2, 4, 8, 16] and not [n for n in notes if n.startswith("D")]
    for a in doses:
        assert a.blocked[:2 * a.dose] == _entries([f"d{j:02d}.com" for j in range(a.dose)]), a.code
        assert a.blocked[2 * a.dose:] == p16.blocked[:2 * (16 - a.dose)], a.code
        assert len(a.blocked) == 32 == len(p16.blocked)


def test_reserve_tops_up_a_short_pool_after_the_pool():
    reserve = [f"r{i:02d}.com" for i in range(30)]
    arms, notes = intervention_arms(sources=[], b0_domains=_b0(), pool=["a.com", "b.com", "c.com"], seed="q",
                                    n_arm=30, reserve=reserve)
    pl = [a.target for a in arms if a.kind == "placebo"]
    p16 = next(a for a in arms if a.kind == "placebo_dose")
    p_domains = p16.blocked[::2]
    assert set(pl) < {"a.com", "b.com", "c.com"} and p16.code == "P16"
    assert p_domains[0] in {"a.com", "b.com", "c.com"} and set(p_domains[1:]) <= set(reserve)
    assert "15 placebo domains came from the reserve list" in notes
    assert [n for n in notes if "placebo" in n.lower() or n.startswith("P")] == [
        "15 placebo domains came from the reserve list"]


def test_reserve_skips_baseline_client_and_control_domains():
    reserve = ["g2.com", "reddit.com", "hubspot.com", "example.com", *(f"r{i:02d}.com" for i in range(20))]
    arms, _ = intervention_arms(sources=[Source("hubspot.com")], b0_domains=_b0(), pool=["example.com"], seed="q",
                                n_arm=30, reserve=reserve)
    used = {e.removeprefix("www.") for a in arms if a.kind in ("placebo", "placebo_dose") for e in a.blocked}
    assert len(used) == 18 and not used & {"g2.com", "reddit.com", "hubspot.com", "example.com"}


def test_reserve_is_not_used_when_the_pool_is_enough():
    arms, notes = intervention_arms(sources=[], b0_domains=_b0(), pool=POOL, seed="q", n_arm=30,
                                    reserve=[f"r{i:02d}.com" for i in range(30)])
    used = {e.removeprefix("www.") for a in arms if a.kind in ("placebo", "placebo_dose") for e in a.blocked}
    assert used <= set(POOL) and not any("reserve" in n for n in notes)


def test_dose_arms_are_not_topped_up_when_p16_is_reduced():
    # Con menos de 16 dominios placebo, un D{k} completado no bloquearía lo mismo que P{m}: la curva vuelve a medirse
    # contra B0, como antes del 13 dic, y la nota de P{m} lo dice.
    arms, notes = intervention_arms(sources=[], b0_domains=_b0_wide(), pool=[f"p{i}.com" for i in range(12)], seed="q",
                                    n_arm=30)
    assert "P16 reduced to P10: only 10 placebo domains left" in notes
    for a in (a for a in arms if a.kind == "dose"):
        assert a.blocked == _entries([f"d{j:02d}.com" for j in range(a.dose)]), a.code
