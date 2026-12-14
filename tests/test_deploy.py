"""Archivos de la publicación: compose.yaml, Caddyfile, los scripts de cron, .env.example y el README.

Ninguna prueba corre Docker. compose.yaml se lee como YAML (PyYAML, del grupo dev) y el Caddyfile como
texto. Los scripts de bash corren con un `docker` falso al frente del PATH, que anota sus argumentos, uno por línea,
imprime FAKE_DOCKER_STDOUT y sale con FAKE_DOCKER_EXIT. También anota el directorio donde corrió (`<registro>.cwd`).
"""
from __future__ import annotations

import gzip
import os
import re
import subprocess
import time
import tomllib
from datetime import date
from pathlib import Path

import psycopg
import pytest
import yaml

from app.config import DEFAULT_SECRET_KEY
from tests.conftest import FORBIDDEN

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
LOG_ROTATION = {"driver": "json-file", "options": {"max-size": "10m", "max-file": "3"}}
NOT_AFFILIATED = "Not affiliated with or endorsed by Anthropic."
DAY_MIN = 24 * 60
FAKE_DOCKER = """#!/bin/sh
printf '%s\\n' "$@" >> "$FAKE_DOCKER_LOG"
pwd -P > "$FAKE_DOCKER_LOG.cwd"
printf '%s' "$FAKE_DOCKER_STDOUT"
exit "$FAKE_DOCKER_EXIT"
"""


def _compose() -> dict:
    return yaml.safe_load((ROOT / "compose.yaml").read_text(encoding="utf-8"))


def _caddyfile() -> str:
    """El Caddyfile sin comentarios, sin sangría y sin líneas en blanco."""
    lines = (line.split("#", 1)[0].strip() for line in (ROOT / "Caddyfile").read_text(encoding="utf-8").splitlines())
    return "\n".join(line for line in lines if line)


def _caddy_blocks() -> tuple[str, str]:
    """(opciones globales, bloque del sitio) del Caddyfile: el sitio empieza en `{$DOMAIN} {`, que no tiene que ser la
    primera línea porque las opciones globales van antes."""
    text = _caddyfile()
    head, site = text.split("{$DOMAIN} {\n", 1)
    return head.strip(), "{$DOMAIN} {\n" + site


def _readme() -> str:
    return (ROOT / "README.md").read_text(encoding="utf-8")


def _arco_section() -> str:
    return _readme().split("\n## Privacy requests (ARCO)", 1)[1].split("\n## ", 1)[0]


def _arco_runs() -> list[tuple[str, str, str]]:
    """Cada comando ARCO del README: (bloque completo, línea de docker compose, SQL del heredoc)."""
    runs = []
    for block in re.findall(r"```bash\n(.*?)```", _arco_section(), re.S):
        command = next(line for line in block.splitlines() if "<<'SQL'" in line)
        runs.append((block, command, block.split("<<'SQL'\n", 1)[1].rsplit("\nSQL", 1)[0]))
    return runs


def _as_query(sql: str) -> str:
    """El SQL del README para psycopg: `:'nombre'` (variable de psql, ya entre comillas) pasa a %(nombre)s."""
    return re.sub(r":'(\w+)'", r"%(\1)s", sql)


def _failed(script: str, code: int) -> re.Pattern[str]:
    """La línea que deja un script de cron al fallar (O2): fecha y hora en UTC, el script y su código de salida."""
    return re.compile(rf"\d{{4}}-\d\d-\d\d \d\d:\d\d:\d\d UTC: {script} FAILED \(exit {code}\)\n")


def _aged(path: Path, minutes: float) -> Path:
    path.write_bytes(b"an older backup")
    then = time.time() - minutes * 60
    os.utime(path, (then, then))
    return path


@pytest.fixture
def run_script(tmp_path):
    """Corre `scripts/<nombre>` con el `docker` falso. Devuelve el resultado y los argumentos que recibió docker."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "docker").write_text(FAKE_DOCKER)
    (bin_dir / "docker").chmod(0o755)
    log = tmp_path / "docker-args"

    def run(name: str, *, stdout: str = "", exit_code: int = 0, backup_dir: Path | None = None,
            cwd: Path | None = None):
        env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "FAKE_DOCKER_LOG": str(log),
               "FAKE_DOCKER_STDOUT": stdout, "FAKE_DOCKER_EXIT": str(exit_code)}
        if backup_dir is not None:
            env["BACKUP_DIR"] = str(backup_dir)
        result = subprocess.run([str(SCRIPTS / name)], env=env, capture_output=True, text=True, timeout=30, cwd=cwd)
        return result, (log.read_text().splitlines() if log.exists() else [])

    return run


# --- compose.yaml ---

def test_web_has_no_command_so_the_dockerfile_flags_hold():
    """El CMD del Dockerfile lleva --no-access-log y --ws none (lo revisa test_web_public.py). Un `command:` en compose
    lo reemplazaría sin aviso, y la IP en claro de cada visitante volvería a los registros."""
    assert "command" not in _compose()["services"]["web"]


def test_web_trusts_forwarded_for_because_only_caddy_reaches_it():
    """Detrás de Caddy, uvicorn ve la IP de Caddy: los límites por IP compartirían un solo contador. Con
    FORWARDED_ALLOW_IPS="*" toma la del X-Forwarded-For, que Caddy reescribe; es seguro mientras ningún servicio,
    salvo Caddy, publique puertos fuera de 127.0.0.1."""
    services = _compose()["services"]
    assert services["web"]["environment"]["FORWARDED_ALLOW_IPS"] == "*"
    for name, service in services.items():
        if name != "caddy":
            assert all(str(port).startswith("127.0.0.1:") for port in service.get("ports", [])), name


def test_web_gets_no_api_key_because_only_the_worker_calls_the_api():
    """P4: web es el contenedor que da a internet, y nada en él usa la llave: las corridas las hace el worker y los
    scripts pagados corren en tu máquina. `environment:` gana sobre `env_file`, así que la llave del .env no le llega."""
    services = _compose()["services"]
    assert services["web"]["environment"]["ANTHROPIC_API_KEY"] == ""
    assert "ANTHROPIC_API_KEY" not in services["worker"]["environment"]  # el worker sí la toma del .env
    web_code = [ROOT / "app" / "queue.py", ROOT / "app" / "demo.py", *(ROOT / "app" / "web").rglob("*.py")]
    for path in web_code:
        text = path.read_text(encoding="utf-8")
        assert not [name for name in ("anthropic_api_key", "make_engine", "make_extractor") if name in text], path
    notes = _readme().split("### Security notes", 1)[1].split("\n## ", 1)[0]
    assert "`ANTHROPIC_API_KEY: \"\"`" in notes and "Only the worker gets the key" in notes


def test_caddy_runs_only_with_the_prod_profile():
    compose = _compose()
    caddy = compose["services"]["caddy"]
    assert caddy["image"] == "caddy:2-alpine" and caddy["profiles"] == ["prod"]
    assert [name for name, s in compose["services"].items() if "profiles" in s] == ["caddy"]
    # Compose interpola todos los servicios, también los de un perfil apagado: un ${DOMAIN:?...} rompería el
    # `docker compose up` de desarrollo, donde no hay DOMAIN (`docker compose config -q` falla con él).
    assert caddy["environment"]["DOMAIN"] == "${DOMAIN:-localhost}"
    assert ":?" not in (ROOT / "compose.yaml").read_text(encoding="utf-8")
    assert sorted(caddy["ports"]) == ["443:443", "443:443/udp", "80:80"]
    assert caddy["depends_on"] == ["web"]
    # Los certificados viven en /data: sin volumen, cada reinicio los pediría de nuevo a la autoridad.
    assert sorted(caddy["volumes"]) == ["./Caddyfile:/etc/caddy/Caddyfile:ro", "caddy_config:/config",
                                        "caddy_data:/data"]
    assert {"pgdata", "caddy_data", "caddy_config"} <= set(compose["volumes"])


def test_every_service_rotates_its_logs_and_restarts():
    for name, service in _compose()["services"].items():
        assert service.get("logging") == LOG_ROTATION, name
        assert service.get("restart") == "unless-stopped", name


# --- Caddyfile ---

def test_caddyfile_serves_the_domain_from_web():
    _, site = _caddy_blocks()
    assert site.endswith("\n}")
    assert {"reverse_proxy web:8000", "encode gzip"} <= set(site.splitlines())


def test_caddyfile_caps_the_body_and_sets_the_security_headers():
    """FastAPI lee el cuerpo de un formulario antes de revisar la sesión, y web tiene 512 MB: Caddy corta en 1 MB."""
    _, text = _caddy_blocks()
    assert "request_body {\nmax_size 1MB\n}" in text
    headers = re.search(r"^header \{\n(.*?)\n\}$", text, re.M | re.S)
    assert headers and headers.group(1).splitlines() == [
        'Strict-Transport-Security "max-age=31536000"',
        'X-Content-Type-Options "nosniff"',
        'X-Frame-Options "DENY"',
        "Content-Security-Policy \"frame-ancestors 'none'\"",
        'Referrer-Policy "no-referrer"',
    ]


def test_caddyfile_writes_no_access_log_and_handles_errors_below_the_default_level():
    """Sin handle_errors, cada 502 (reinicio de web, arranque) queda en el log de Caddy en ERROR. Un error manejado se
    registra en DEBUG, debajo del nivel por omisión, y el visitante recibe el mismo estado. Sin `log` en el sitio, Caddy
    no escribe access log."""
    head, site = _caddy_blocks()
    assert re.search(r'^handle_errors \{\nrespond "\{err\.status_code\} \{err\.status_text\}" \{err\.status_code\}\n\}$',
                     site, re.M)
    assert "log" not in {line.split()[0] for line in site.splitlines()}
    assert head.startswith("{\n") and head.endswith("\n}")  # el único bloque antes del sitio son las opciones globales


def test_caddyfile_global_log_filter_deletes_the_visitor_from_every_line():
    """El handler de reverse_proxy registra en WARN ("aborting with incomplete response") cuando el visitante cierra la
    conexión a media respuesta, con IP, puerto, cabeceras (User-Agent) y URI (con el token de /r/{token}); el texto del
    error repite además la IP y el puerto ("write tcp 10.0.0.2:443->203.0.113.9:51234"). El filtro del logger por
    omisión quita esos campos y tapa cualquier dirección:puerto del error."""
    head, _ = _caddy_blocks()
    log = re.search(r"^\{\nlog \{\nformat filter \{\nwrap json\nfields \{\n(.*?)\n\}\n\}\n\}\n\}$", head, re.S)
    assert log, head
    filters = log.group(1).splitlines()
    assert [f for f in filters if f.endswith(" delete")] == [
        f"request>{field} delete" for field in ("remote_ip", "client_ip", "remote_port", "headers", "uri")]
    (rule,) = [f for f in filters if not f.endswith(" delete")]
    name, action, pattern, replacement = re.fullmatch(r'(\S+) (\S+) "(.*)" "(.*)"', rule).groups()
    assert (name, action, replacement) == ("error", "regexp", "<address>")
    error = "writing: write tcp 10.0.0.2:443->203.0.113.9:51234: write: broken pipe, then [2001:db8::1]:51234 too"
    assert re.sub(pattern, replacement, error) == (
        "writing: write tcp <address>-><address>: write: broken pipe, then <address> too")


def test_caddyfile_trusts_no_proxy():
    """Sin trusted_proxies, Caddy reemplaza el X-Forwarded-For que mande el cliente; por eso web puede creerle."""
    assert "trusted_proxies" not in _caddyfile()


# --- scripts/backup.sh ---

def test_backup_writes_todays_dump_gzipped_and_readable_only_by_its_owner(tmp_path, run_script):
    backups = tmp_path / "backups"
    dump = "-- PostgreSQL database dump\nCREATE TABLE waitlist (email text);\n"
    result, calls = run_script("backup.sh", stdout=dump, backup_dir=backups)
    assert result.returncode == 0, result.stderr
    assert calls == ["compose", "exec", "-T", "db", "pg_dump", "-U", "app", "app"]
    (backup,) = backups.iterdir()  # ningún temporal se queda
    assert backup.name == f"app-{date.today():%Y-%m-%d}.sql.gz"
    assert gzip.decompress(backup.read_bytes()).decode() == dump
    assert backup.stat().st_mode & 0o777 == 0o600  # el volcado lleva los correos de la lista de espera
    assert str(backup) in result.stdout and "FAILED" not in result.stdout + result.stderr


def test_backup_deletes_the_backups_older_than_seven_days_and_nothing_else(tmp_path, run_script):
    """El aviso de privacidad promete que lo borrado sale de los respaldos en 7 días. El de hace una semana se va
    aunque haya terminado unos minutos más tarde en el día; los recientes y los archivos ajenos (dpkg también guarda
    los suyos en /var/backups) se quedan."""
    backups = tmp_path / "backups"
    backups.mkdir()
    _aged(backups / "app-eight-days-ago.sql.gz", 8 * DAY_MIN)
    _aged(backups / "app-a-week-ago.sql.gz", 7 * DAY_MIN - 5)
    _aged(backups / "app-six-days-ago.sql.gz", 6 * DAY_MIN)
    _aged(backups / "dpkg.status.0", 30 * DAY_MIN)
    result, _ = run_script("backup.sh", stdout="dump", backup_dir=backups)
    assert result.returncode == 0, result.stderr
    assert sorted(p.name for p in backups.iterdir()) == sorted(
        [f"app-{date.today():%Y-%m-%d}.sql.gz", "app-six-days-ago.sql.gz", "dpkg.status.0"])


def test_a_failed_dump_leaves_no_backup_but_still_prunes_the_old_ones(tmp_path, run_script):
    """La poda corre antes del volcado: en una noche en que pg_dump falla, el respaldo de hace 8 días sale igual (el
    aviso de privacidad promete 7 días, con o sin volcado), el de hace 6 se queda y no aparece ningún respaldo nuevo."""
    backups = tmp_path / "backups"
    backups.mkdir()
    _aged(backups / "app-eight-days-ago.sql.gz", 8 * DAY_MIN)
    _aged(backups / "app-six-days-ago.sql.gz", 6 * DAY_MIN)
    result, _ = run_script("backup.sh", stdout="-- PostgreSQL database dump, cut short", exit_code=1,
                           backup_dir=backups)
    assert result.returncode != 0
    assert [p.name for p in backups.iterdir()] == ["app-six-days-ago.sql.gz"]


def test_a_dump_killed_without_a_message_writes_a_dated_failed_line_and_still_prunes(tmp_path, run_script):
    """O2: el OOM killer o un reinicio matan pg_dump, `docker compose exec` sale con 137 sin imprimir nada y set -e
    detiene el script. Antes, el log de cron se quedaba vacío y la poda borraba igual el respaldo más viejo: 7 noches
    así no dejaban ninguno sin que el log lo dijera. Ahora la trampa EXIT escribe una línea FAILED con la fecha."""
    backups = tmp_path / "backups"
    backups.mkdir()
    _aged(backups / "app-eight-days-ago.sql.gz", 8 * DAY_MIN)
    _aged(backups / "app-six-days-ago.sql.gz", 6 * DAY_MIN)
    result, calls = run_script("backup.sh", exit_code=137, backup_dir=backups)
    assert calls  # docker corrió y murió sin mensaje
    assert result.returncode == 137
    assert result.stdout == "" and _failed("backup", 137).fullmatch(result.stderr), result.stderr
    assert [p.name for p in backups.iterdir()] == ["app-six-days-ago.sql.gz"]  # la poda corrió; ningún temporal


def test_a_backup_that_fails_before_the_dump_also_writes_the_failed_line(tmp_path, run_script):
    """La trampa va al principio: un directorio de respaldos inservible también deja su línea, y docker no corre."""
    (tmp_path / "not-a-directory").write_text("a file")
    result, calls = run_script("backup.sh", backup_dir=tmp_path / "not-a-directory" / "backups")
    assert result.returncode != 0 and calls == []
    assert _failed("backup", result.returncode).fullmatch(result.stderr.splitlines(keepends=True)[-1]), result.stderr


def test_backup_deletes_the_temp_files_a_killed_dump_left_behind(tmp_path, run_script):
    """Un volcado muerto con SIGKILL no corre el trap y deja su .app-backup.* con los correos de la lista. Uno de más de
    un día es huérfano (un volcado vivo tiene minutos); uno reciente puede ser de un volcado en curso y se queda."""
    backups = tmp_path / "backups"
    backups.mkdir()
    _aged(backups / ".app-backup.running", 10)
    for exit_code in (0, 1):  # también en la noche en que el volcado falla
        _aged(backups / ".app-backup.orphan", 25 * 60)
        run_script("backup.sh", stdout="dump", exit_code=exit_code, backup_dir=backups)
        assert ".app-backup.orphan" not in {p.name for p in backups.iterdir()}
        assert (backups / ".app-backup.running").exists()


@pytest.mark.parametrize("name", ["backup.sh", "purge_waitlist.sh"])
def test_scripts_run_docker_from_the_repo_root_whatever_the_working_directory(tmp_path, run_script, name):
    """Cron arranca los scripts en el directorio del usuario, no en el repositorio: sin el `cd`, docker compose no
    encontraría compose.yaml ni .env."""
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    result, calls = run_script(name, stdout="DELETE 0\n", backup_dir=tmp_path / "backups", cwd=elsewhere)
    assert result.returncode == 0, result.stderr
    assert calls  # docker corrió
    assert Path((tmp_path / "docker-args.cwd").read_text().strip()) == ROOT.resolve()


# --- scripts/purge_waitlist.sh ---

PSQL = ["compose", "exec", "-T", "db", "psql", "-U", "app", "app", "-v", "ON_ERROR_STOP=1", "-c"]


def test_purge_runs_psql_and_prints_how_many_rows_it_deleted(run_script):
    """Una llamada a psql por sentencia, cada una con su línea en el log: la lista de espera y las dos del tablero."""
    result, calls = run_script("purge_waitlist.sh", stdout="DELETE 3\n")
    assert result.returncode == 0, result.stderr
    statements = [calls[i + 1] for i, arg in enumerate(calls) if arg == "-c"]
    assert calls == [arg for statement in statements for arg in (*PSQL, statement)]
    assert statements[0] == "DELETE FROM waitlist WHERE consent_at < now() - interval '12 months'"
    assert [s.split(" WHERE", 1)[0] for s in statements[1:]] == [
        "UPDATE feedback_idea SET email = NULL, consent_text = NULL, ip_hash = NULL", "DELETE FROM feedback_idea",
        "UPDATE feedback_vote SET voter_hash = 'expired:' || gen_random_uuid()"]
    lines = result.stdout.splitlines()
    assert len(lines) == 4 and all(re.match(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d UTC: ", line) for line in lines)
    assert "deleted 3 waitlist entries" in lines[0]
    assert "removed the email, consent text and hashed address from 3 feedback ideas" in lines[1] and "deleted 3 rejected feedback ideas" in lines[2]
    assert "removed the voter hash from 3 feedback votes cast more than 12 months ago" in lines[3]
    assert "FAILED" not in result.stdout + result.stderr


def test_purge_fails_loudly_when_psql_fails(run_script):
    result, _ = run_script("purge_waitlist.sh", exit_code=1)
    assert result.returncode != 0 and "deleted" not in result.stdout


def test_a_purge_killed_without_a_message_writes_a_dated_failed_line(run_script):
    """O2, como en backup.sh: una purga que muere sin mensaje (exit 137) deja su línea FAILED en el log de cron."""
    result, calls = run_script("purge_waitlist.sh", exit_code=137)
    assert calls and result.returncode == 137
    assert result.stdout == "" and _failed("purge", 137).fullmatch(result.stderr), result.stderr


@pytest.mark.db
async def test_the_purge_statement_deletes_only_consents_older_than_twelve_months(store, run_script):
    """La sentencia que manda el script, tal cual, contra el esquema real."""
    for email in ("old@example.com", "recent@example.com"):
        await store.add_waitlist(email=email, company=None, consent_text="ok", ip_hash=None)
    _, calls = run_script("purge_waitlist.sh", stdout="DELETE 1\n")
    statement = calls[calls.index("-c") + 1]
    async with await psycopg.AsyncConnection.connect(store.dsn, autocommit=True) as conn:
        await conn.execute("UPDATE waitlist SET consent_at = now() - interval '13 months' WHERE email = 'old@example.com'")
        await conn.execute("UPDATE waitlist SET consent_at = now() - interval '11 months' "
                           "WHERE email = 'recent@example.com'")
        assert (await conn.execute(statement)).rowcount == 1
        rows = await (await conn.execute("SELECT email FROM waitlist")).fetchall()
    assert rows == [("recent@example.com",)]


@pytest.mark.db
async def test_the_feedback_purge_statements_clear_old_emails_and_delete_old_rejected_ideas(store, run_script):
    """Las dos sentencias del tablero, tal cual, contra el esquema real: el correo, el texto de consentimiento y el hash
    de red se borran 12 meses después de enviar la idea (la idea se queda), también en una idea cuyo correo ya se
    había borrado a pedido, y las rechazadas se borran completas, con sus votos, 30 días después de enviarse."""
    ids = {}
    for name, status in (("old", "planned"), ("recent", "planned"), ("old-pending", "pending"),
                         ("old-rejected", "rejected"), ("recent-rejected", "rejected")):
        ids[name] = await store.add_idea(title=name, body="", email=f"{name}@example.com", consent_text="ok",
                                         ip_hash="h", status=status)
    await store.add_idea(title="team", body="", email=None, consent_text=None, ip_hash=None, from_team=True,
                         status="planned")
    await store.add_idea(title="withdrawn", body="", email=None, consent_text="ok", ip_hash="h", status="planned")
    _, calls = run_script("purge_waitlist.sh", stdout="DELETE 1\n")
    clear, rejected = [calls[i + 1] for i, arg in enumerate(calls) if arg == "-c"][1:3]
    async with await psycopg.AsyncConnection.connect(store.dsn, autocommit=True) as conn:
        await conn.execute("UPDATE feedback_idea SET created_at = now() - interval '13 months' "
                           "WHERE title IN ('old', 'old-pending', 'team', 'withdrawn')")
        await conn.execute("UPDATE feedback_idea SET created_at = now() - interval '31 days' WHERE title = 'old-rejected'")
        await conn.execute("UPDATE feedback_idea SET created_at = now() - interval '29 days' "
                           "WHERE title = 'recent-rejected'")
        await conn.execute("INSERT INTO feedback_vote (idea_id, voter_hash) VALUES (%s, 'v')", (ids["old-rejected"],))
        # old, old-pending y withdrawn (sin correo, pero con hash); la del equipo no tenía nada que borrar
        assert (await conn.execute(clear)).rowcount == 3
        assert (await conn.execute(rejected)).rowcount == 1
        rows = await (await conn.execute("SELECT title, email FROM feedback_idea ORDER BY id")).fetchall()
        kept = await (await conn.execute("SELECT title FROM feedback_idea WHERE consent_text IS NOT NULL "
                                         "OR ip_hash IS NOT NULL ORDER BY id")).fetchall()
        votes = await (await conn.execute("SELECT COUNT(*) FROM feedback_vote")).fetchone()
    assert rows == [("old", None), ("recent", "recent@example.com"), ("old-pending", None),
                    ("recent-rejected", "recent-rejected@example.com"), ("team", None), ("withdrawn", None)]
    assert kept == [("recent",), ("recent-rejected",)]
    assert votes == (0,)


@pytest.mark.db
async def test_the_vote_purge_statement_expires_old_voter_hashes_and_keeps_the_counts(store, run_script):
    """La sentencia de los votos, tal cual, contra el esquema real: a los 12 meses el hash del votante (de la red, sin
    JavaScript, o del token) se cambia por un valor al azar, distinto en cada fila; el voto sigue contando. Correrla
    otra vez no toca los ya vencidos."""
    one = await store.add_idea(title="one", body="", email=None, consent_text=None, ip_hash=None, from_team=True,
                               status="planned")
    two = await store.add_idea(title="two", body="", email=None, consent_text=None, ip_hash=None, from_team=True,
                               status="planned")
    for idea, voter in ((one, "old-a"), (one, "old-b"), (one, "recent"), (two, "old-a")):
        await store.toggle_vote(idea, voter)
    _, calls = run_script("purge_waitlist.sh", stdout="UPDATE 1\n")
    (votes,) = [calls[i + 1] for i, arg in enumerate(calls) if arg == "-c"][3:]
    async with await psycopg.AsyncConnection.connect(store.dsn, autocommit=True) as conn:
        await conn.execute("UPDATE feedback_vote SET created_at = now() - interval '13 months' "
                           "WHERE voter_hash LIKE 'old-%'")
        assert (await conn.execute(votes)).rowcount == 3
        assert (await conn.execute(votes)).rowcount == 0  # los vencidos no se vuelven a tocar
        rows = await (await conn.execute("SELECT idea_id, voter_hash FROM feedback_vote ORDER BY idea_id")).fetchall()
    hashes = [h for _, h in rows]
    assert [i for i, _ in rows] == [one, one, one, two]
    assert "recent" in hashes and not [h for h in hashes if h.startswith("old-")]
    expired = [h for h in hashes if h.startswith("expired:")]
    assert len(expired) == len(set(expired)) == 3
    assert (await store.idea(one))["votes"] == 3 and (await store.idea(two))["votes"] == 1


# --- pyproject.toml y uv.lock ---

def test_the_package_is_named_after_the_repository_and_uv_lock_matches():
    """Ledger 86: el repositorio es público y el nombre del paquete no lleva marcas de terceros; es el del repositorio.
    La imagen instala con `uv sync --frozen`, así que uv.lock dice el mismo nombre."""
    assert tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["name"] == "proyecto-final-fdd"
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    assert [p["name"] for p in lock["package"] if p.get("source") == {"virtual": "."}] == ["proyecto-final-fdd"]


def test_altcha_has_a_fixed_version_in_pyproject_and_uv_lock():
    """La spec del tablero (5.4) pide versión fija: app/web/altcha.py usa la API v2 de altcha 2.x, que la 1.x no tiene,
    así que una instalación sin el lock no debe poder bajar a otra versión."""
    deps = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["dependencies"]
    assert [d for d in deps if re.match(r"altcha\b", d)] == ["altcha==2.5.0"]
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    assert [p["version"] for p in lock["package"] if p["name"] == "altcha"] == ["2.5.0"]
    (project,) = [p for p in lock["package"] if p.get("source") == {"virtual": "."}]
    assert {"name": "altcha", "specifier": "==2.5.0"} in project["metadata"]["requires-dist"]


# --- .env.example ---

def test_env_example_names_the_domain_and_holds_no_secrets():
    pairs = [line.split("=", 1) for line in (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
             if line.strip() and not line.startswith("#")]
    values = dict(pairs)
    assert len(values) == len(pairs)  # sin llaves repetidas
    assert values["DOMAIN"] == ""
    assert values["ANTHROPIC_API_KEY"] == values["ADMIN_PASSWORD"] == values["CONTACT_EMAIL"] == ""
    assert values["SECRET_KEY"] == DEFAULT_SECRET_KEY and values["ENGINE_MODE"] == "replay"
    assert values["PRODUCT_NAME"] == "Answershed"
    # El tamaño que se vende (13 dic) y un tope por experimento que lo deja correr, iguales a los de Settings.
    assert (values["N_B0"], values["N_SB"], values["N_ARM"]) == ("200", "20", "100")
    assert (values["MAX_DAILY_USD"], values["MAX_EXPERIMENT_USD"]) == ("40.0", "40.0")


def test_env_example_and_readme_explain_the_altcha_key():
    """ALTCHA_HMAC_KEY va comentada (vacía se deriva de SECRET_KEY) y el README dice cómo generarla y la regla de prod."""
    lines = (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
    assert "# ALTCHA_HMAC_KEY=" in lines
    note = "\n".join(lines[:lines.index("# ALTCHA_HMAC_KEY=")])
    assert "derived from SECRET_KEY" in note and "openssl rand -hex 32" in note
    step = _readme().split("4. **The production `.env`:**", 1)[1].split("5. **Start everything:**", 1)[0]
    assert ("If you set `ALTCHA_HMAC_KEY`, it must also have 32 or more characters: use the output of "
            "`openssl rand -hex 32`. Left empty, it is derived from `SECRET_KEY`.") in step


# --- README.md ---

def test_readme_is_safe_to_publish():
    text = _readme()
    assert not [word for word in FORBIDDEN if word in text.lower()]
    assert re.search(r"/(?:Users|home)/\w", text) is None  # ninguna ruta local de una máquina
    assert NOT_AFFILIATED in "\n".join(text.splitlines()[:10])


def test_readme_arco_commands_pass_the_address_as_a_psql_variable_not_in_a_shell_string():
    """El correo lo escribe la persona: dentro de un -c "..." de bash, $(...), comillas invertidas y $var se expanden
    como root. Va como variable de psql, leída con read y entregada por stdin (psql no sustituye variables en -c)."""
    section = _arco_section()
    assert "-c \"" not in section and "lower('person" not in section
    assert "read -r -p" in section
    for statement in ("SELECT", "UPDATE", "DELETE"):
        assert re.search(rf"^{statement} .*lower\(:'email'\)", section, re.M), statement
    runs = [line for line in section.splitlines() if "<<'SQL'" in line]
    assert len(runs) == 6 and all('-v email="$email"' in line for line in runs)
    assert "ON_ERROR_STOP=1" in section


def test_readme_arco_sql_has_no_literal_for_the_operator_to_edit():
    """Un valor que la persona da (el correo nuevo, la empresa) y que el operador pega a mano dentro de un literal SQL
    rompe con `Macy's` y, con `Acme'; DELETE FROM waitlist; SELECT '`, borra la lista entera como superusuario. Todo
    valor entra por `read` y `-v nombre="$nombre"`, y el SQL solo lo cita con :'nombre'."""
    runs = _arco_runs()
    assert len(runs) == 6  # access, company, email, delete; y en el tablero, access y remove the email
    for block, command, sql in runs:
        used = set(re.findall(r":'(\w+)'", sql))
        assert used == set(re.findall(r'-v (?!ON_ERROR_STOP)(\w+)="\$\1"', command)), command
        assert all(re.search(rf"^read -r -p '[^']*' {name}$", block, re.M) for name in used), block
        assert "'" not in re.sub(r":'\w+'|''", "", sql), sql  # ningún literal más allá de :'nombre' y ''
    company = next(sql for _, _, sql in runs if "SET company" in sql)
    assert "SET company = NULLIF(:'company', '')" in company
    assert "read -r -p 'New company (empty to remove it): ' company" in _arco_section()


def test_readme_address_change_does_not_fail_on_a_taken_address():
    """Si el correo nuevo ya está en la lista, el UPDATE chocaría con UNIQUE(email) y Postgres escribiría la sentencia,
    con los dos correos ya sustituidos, en el log del contenedor db. Con NOT EXISTS da UPDATE 0 y no hay error."""
    (sql,) = [sql for _, _, sql in _arco_runs() if "SET email = lower" in sql]
    assert " ".join(sql.split()).rstrip(";").endswith(
        "SET email = lower(:'new_email') WHERE lower(email) = lower(:'email') "
        "AND NOT EXISTS (SELECT 1 FROM waitlist WHERE lower(email) = lower(:'new_email'))")
    section = _arco_section()
    assert "`UPDATE 0` here means that the old address isn't on the list, or that the new one already is" in section
    assert "access command" in section.split("`UPDATE 0` here", 1)[1].split("\n", 1)[0]


@pytest.mark.db
async def test_readme_address_change_updates_one_row_and_gives_zero_when_the_new_address_exists(store):
    """La sentencia del README, tal cual, contra el esquema real, con las variables de psql como parámetros."""
    (sql,) = [sql for _, _, sql in _arco_runs() if "SET email = lower" in sql]
    query = _as_query(sql).rstrip().rstrip(";")
    for email in ("old@example.com", "taken@example.com"):
        await store.add_waitlist(email=email, company=None, consent_text="ok", ip_hash=None)
    async with await psycopg.AsyncConnection.connect(store.dsn, autocommit=True) as conn:
        async def emails():
            return sorted(r[0] for r in await (await conn.execute("SELECT email FROM waitlist")).fetchall())

        taken = await conn.execute(query, {"email": "OLD@example.com", "new_email": "Taken@Example.com"})
        assert taken.rowcount == 0 and await emails() == ["old@example.com", "taken@example.com"]
        missing = await conn.execute(query, {"email": "nobody@example.com", "new_email": "fresh@example.com"})
        assert missing.rowcount == 0
        moved = await conn.execute(query, {"email": "OLD@example.com", "new_email": "New@Example.com"})
        assert moved.rowcount == 1 and await emails() == ["new@example.com", "taken@example.com"]


@pytest.mark.db
async def test_readme_company_change_stores_the_value_as_text_and_an_empty_answer_as_null(store):
    (sql,) = [sql for _, _, sql in _arco_runs() if "SET company" in sql]
    query = _as_query(sql).rstrip().rstrip(";")
    await store.add_waitlist(email="ann@example.com", company="Old Co", consent_text="ok", ip_hash=None)
    await store.add_waitlist(email="bob@example.com", company="Bob Co", consent_text="ok", ip_hash=None)
    crafted = "Acme'; DELETE FROM waitlist; SELECT '"
    async with await psycopg.AsyncConnection.connect(store.dsn, autocommit=True) as conn:
        async def companies():
            return dict(await (await conn.execute("SELECT email, company FROM waitlist")).fetchall())

        await conn.execute(query, {"email": "ANN@example.com", "company": crafted})
        assert await companies() == {"ann@example.com": crafted, "bob@example.com": "Bob Co"}
        await conn.execute(query, {"email": "ann@example.com", "company": ""})
        assert await companies() == {"ann@example.com": None, "bob@example.com": "Bob Co"}


def test_readme_arco_covers_the_feedback_board():
    """El aviso promete borrar el correo de una idea si la persona lo pide o retira su consentimiento: el README trae
    los comandos para ver sus ideas y quitarles el correo, y el paso 3 de la restauración los cubre."""
    section = _arco_section()
    assert "**Feedback board ideas:**" in section
    sqls = [" ".join(sql.split()) for _, _, sql in _arco_runs()]
    assert ("SELECT id, title, status, created_at FROM feedback_idea WHERE lower(email) = lower(:'email');"
            in sqls)
    assert ("UPDATE feedback_idea SET email = NULL, consent_text = NULL, ip_hash = NULL "
            "WHERE lower(email) = lower(:'email');" in sqls)
    assert "Without this, people who asked to be deleted are back on the list and their emails are back on their " \
           "ideas." in _readme()


@pytest.mark.db
async def test_readme_feedback_arco_commands_find_and_clear_only_that_persons_ideas(store):
    """Las dos sentencias del tablero del README, tal cual, contra el esquema real."""
    runs = [sql for _, _, sql in _arco_runs() if "feedback_idea" in sql]
    (access,) = [_as_query(sql).rstrip().rstrip(";") for sql in runs if sql.startswith("SELECT")]
    (clear,) = [_as_query(sql).rstrip().rstrip(";") for sql in runs if sql.startswith("UPDATE")]
    for title, email in (("one", "ann@example.com"), ("two", "ann@example.com"), ("other", "bob@example.com")):
        await store.add_idea(title=title, body="", email=email, consent_text="ok", ip_hash="h", status="planned")
    async with await psycopg.AsyncConnection.connect(store.dsn, autocommit=True) as conn:
        found = await (await conn.execute(access, {"email": "ANN@example.com"})).fetchall()
        assert [row[1] for row in found] == ["one", "two"]
        assert (await conn.execute(clear, {"email": "Ann@Example.com"})).rowcount == 2
        rows = await (await conn.execute("SELECT title, email, consent_text, ip_hash FROM feedback_idea "
                                         "ORDER BY id")).fetchall()
    assert rows == [("one", None, None, None), ("two", None, None, None), ("other", "bob@example.com", "ok", "h")]


def test_readme_says_a_late_rejection_deletes_the_idea_the_same_night():
    """Los 30 días de las rechazadas cuentan desde que se envió la idea, no desde que se rechazó: una idea que pasó más
    de 30 días pendiente se borra, con sus votos, la misma noche en que se rechaza."""
    section = _readme().split("### Backups and the waitlist purge", 1)[1].split("\nTo restore a backup", 1)[0]
    assert ("The 30 days count from the day the idea was sent, not from the day it was rejected, so an idea rejected "
            "more than 30 days after it was sent is deleted, with its votes, that same night.") in section


def test_readme_says_what_the_spending_caps_cover_and_what_a_stop_pays_again():
    """M4, dinero D2 y D3, ops X1: los topes suponen un solo worker; cada instalación cuenta solo lo de su base, y los
    dos scripts que llaman directo a la API no cuentan; una corrida en vuelo cuando se detiene el worker se paga otra
    vez al reanudar."""
    import app.pipeline

    readme = _readme()
    caps = readme.split("## Live mode and the spending caps", 1)[1].split("\n## ", 1)[0]
    assert "for everything spent since 00:00 UTC" not in caps
    for needle in (
        "`MAX_DAILY_USD=40` for what this installation's experiments spent since 00:00 UTC",
        "The caps hold only with one worker, the one `compose.yaml` runs.",
        "Each installation counts only the spending in its own database.",
        "so also set a spending limit on the key's workspace in the Anthropic Console.",
        "Two scripts call the API directly and count toward no cap: `probe_path_blocking` (at most about 0.66 USD, "
        "with `--n 20`) and `eval_extraction` (about 0.1 USD). Both run only with `--yes-spend`.",
    ):
        assert needle in caps, needle
    architecture = readme.split("## Architecture", 1)[1].split("\n## ", 1)[0]
    assert "The spending caps assume a single worker" in architecture
    assert ("without repeating finished runs or paying for them twice. Runs that were in flight when the worker "
            "stopped are run, and paid, again.") in architecture
    doc = " ".join(app.pipeline.__doc__.split())
    assert "nunca paga dos veces la misma corrida" not in doc
    assert "Las corridas que estaban en vuelo cuando el worker se detuvo se corren, y se pagan, otra vez." in doc


def test_readme_live_study_rebuilds_the_images_first():
    """Las imágenes locales pueden ser de un commit viejo: un worker sin la guarda de modo gastaría con código anterior."""
    section = _readme().split("### Running the CRM study", 1)[1].split("\n## ", 1)[0]
    assert "docker compose up -d --build" in section
    assert re.search(r"docker compose up -d(?! --build)", section) is None


def test_readme_says_what_caddy_logs_and_what_the_filter_removes():
    """Solo lo verificado contra Caddy 2.11.9: no hay access log; el filtro global quita IP, puerto, cabeceras y URL de
    la petición y tapa dirección:puerto en el texto del error. No promete que ninguna línea lleve una IP."""
    bullet = _readme().split("The web app writes no access log", 1)[1].split("\n", 1)[0]
    assert "Caddy writes no access log" in bullet and "filters its own log" in bullet
    assert "address, port, headers and URL" in bullet and "handle_errors" in bullet
    assert "free of" not in bullet and "no visitor" not in bullet.lower().split("caddy writes", 1)[1]


def test_readme_restore_starts_only_web_until_the_admin_has_cancelled_and_the_deletions_are_redone():
    """Un worker que arranca con la base restaurada retoma los experimentos en cola, corriendo o pausados y vuelve a
    pagar las corridas hechas después del respaldo; las bajas ARCO posteriores al respaldo también vuelven."""
    section = _readme().split("To restore a backup", 1)[1].split("\n### ", 1)[0]
    commands = re.findall(r"docker compose (?:start|up|stop|restart)[\w -]*", section)  # en bloques y en el texto
    assert [c.strip() for c in commands if " start" in c] == ["docker compose start web", "docker compose start worker"]
    assert not any(re.search(r"web\s+worker|worker\s+web", c) for c in commands if " stop" not in c)
    assert "docker compose stop web worker" in section
    steps = {n: text for n, text in re.findall(r"^(\d)\. (.*)$", section, re.M)}
    assert "start only `web`" in steps["1"]
    assert "/admin" in steps["2"] and "queued, running or paused" in steps["2"] and "pays again" in steps["2"]
    assert "deletions and rectifications" in steps["3"] and "CONTACT_EMAIL" in steps["3"]
    assert "docker compose start worker" in steps["4"]
    assert "spending caps count only the runs that are in the database" in section
    assert "don't count toward that day's cap" in section


def test_readme_tells_to_run_every_script_that_writes_files_on_your_machine():
    """Un script que escribe en el repositorio y corre en el contenedor web pierde su resultado en el próximo rebuild
    (probe_path_blocking, de pago, deja data/probes/path_blocking.json). La lista nombra todos los que escriben."""
    writers = {p.stem for p in SCRIPTS.glob("*.py")
               if re.search(r"write_text|write_bytes|open\([^)]*\"w\"|write_atomically|csv\.writer|os\.fdopen", p.read_text())}
    assert writers == {"seed_domain_pool", "export_replay", "create_study", "eval_extraction", "probe_path_blocking",
                       "labeling_kit"}
    sentence = _readme().split("Run the ones that write files into the repository (", 1)[1].split(")", 1)[0]
    assert sorted(re.findall(r"`(\w+)", sentence)) == sorted(writers)


def test_readme_promises_a_runs_csv_only_for_reports_that_ran_on_that_server():
    """O3: un reporte importado (R39) no trae corridas, así que su /r/{token}/runs.csv da 404, y en el VPS eso es todo
    el estudio público (lo prueba test_web_report.py, test_an_imported_report_has_no_runs_csv)."""
    text = _readme()
    assert "each with a CSV of its runs" not in text
    assert ("A report whose experiment ran on that server also has a CSV of its runs at `/r/{token}/runs.csv`. "
            "Imported study reports don't, because their runs stay on the machine that ran them.") in text


def test_readme_says_that_failed_nights_write_a_line_and_use_up_the_backups():
    """O2: una noche fallida escribe su línea FAILED (también si el volcado muere sin mensaje), y la poda corre igual,
    así que 7 noches fallidas seguidas no dejan ningún respaldo: hay que leer el log."""
    section = _readme().split("### Backups and the waitlist purge", 1)[1].split("\nTo restore a backup", 1)[0]
    assert "is recorded in `/var/log/app-backup.log`" not in section and "keeps the old ones" not in section
    for needle in (
        "When the purge fails, it writes a dated `purge FAILED (exit N)` line to `/var/log/app-purge.log`.",
        "A failed night leaves no new backup and writes a dated `backup FAILED (exit N)` line to "
        "`/var/log/app-backup.log`, even when the dump is killed without a message.",
        "Failed nights still use up the backups: after 7 failed nights in a row, none is left.",
        "`grep FAILED /var/log/app-backup.log /var/log/app-purge.log`",
    ):
        assert needle in section, needle


def test_readme_warns_that_the_tests_drop_the_schema_of_their_database():
    """O1: TEST_DATABASE_URL apuntada a `app` borraría el estudio y la demo pagados; la guarda de conftest lo impide y
    el README dice por qué."""
    section = _readme().split("## Development and tests", 1)[1].split("\n## ", 1)[0]
    assert "set `TEST_DATABASE_URL` to use another one" not in section
    for needle in (
        "`TEST_DATABASE_URL` points them at another database.",
        "Never point it at `app`: the tests drop the schema of their database, with every table in it.",
        "They stop before connecting unless the database's name has `test` as one of its parts separated by `_`, "
        "such as `app_test` or `app_test_<label>`.",
    ):
        assert needle in section, needle


def test_readme_covers_every_script_and_ends_with_the_spanish_summary():
    text = _readme()
    commands = ([f"scripts.{p.stem}" for p in SCRIPTS.glob("*.py") if p.stem != "__init__"]
                + [f"scripts/{p.name}" for p in SCRIPTS.glob("*.sh")])
    assert len(commands) >= 10 and [command for command in commands if command not in text] == []
    assert text.rindex("\n## ") == text.index("\n## Resumen en español")
