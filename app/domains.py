"""Vocabulario compartido de fuentes web: normalización, listas de bloqueo y fugas.

Funciones puras: sin red, sin base de datos.
"""
from __future__ import annotations

import ipaddress
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import tldextract

# Lista de sufijos incluida en el paquete: no baja nada ni escribe caché en disco.
_tld = tldextract.TLDExtract(cache_dir=None, suffix_list_urls=())

_LABEL = re.compile(r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?$")


@dataclass(frozen=True)
class Source:
    host: str
    path: str = ""

    @property
    def label(self) -> str:
        return f"{self.host}/{self.path}" if self.path else self.host


def _host_and_path(raw: str) -> tuple[str, str]:
    """Separa host (minúsculas, sin `www.` inicial ni punto final) y path (sin query/fragmento)."""
    text = raw.strip()
    if "://" not in text:
        text = "https://" + text
    parts = urlsplit(text)
    parts.port  # lanza ValueError si el puerto no es numérico
    host = (parts.hostname or "").lower().rstrip(".")
    if host.startswith("www."):
        host = host[4:]
    return host, parts.path.strip("/")


def _is_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True


def _registered(host: str) -> str:
    return _tld(host).top_domain_under_public_suffix.lower()


def registrable_domain(url_or_host: str) -> str:
    """Dominio registrable (eTLD+1). Si el sufijo no está en la lista pública, una IP o
    `localhost`, devuelve el host en minúsculas sin `www.` inicial. Nunca lanza."""
    try:
        host, _ = _host_and_path(url_or_host)
    except ValueError:
        host = url_or_host.strip().lower()
    if not host or _is_ip(host):
        return host
    return _registered(host) or host


def normalize_source(raw: str) -> Source:
    """Convierte lo que escribe el usuario en un `Source`. Lanza `ValueError` si no es válido."""
    entry = raw.strip()

    def bad(reason: str) -> ValueError:
        return ValueError(f'Invalid source "{raw.strip()}": {reason}.')

    if not entry:
        raise bad("it is empty")
    if re.search(r"\s", entry):
        raise bad("it contains spaces")
    try:
        host, path = _host_and_path(entry)
    except ValueError:
        raise bad("it is not a valid URL or domain") from None
    if "*" in host:
        raise bad("wildcards are not allowed in the domain")
    if not host:
        raise bad("no domain found")
    if _is_ip(host):
        raise bad("IP addresses are not allowed")
    try:
        host = host.encode("idna").decode("ascii")
    except UnicodeError:
        raise bad("it contains invalid characters") from None
    labels = host.split(".")
    if not all(_LABEL.match(label) and len(label) <= 63 for label in labels):
        raise bad("it contains invalid characters")
    if labels[-1].isdigit():
        raise bad("IP addresses are not allowed")
    if len(labels) < 2:
        raise bad("a domain needs at least two parts, like example.com")
    if host == "localhost" or host.endswith(".localhost"):
        raise bad("localhost is not allowed")
    r = _tld(host)
    if r.suffix == host:
        raise bad("it is a public suffix, not a website")
    segments = path.split("/") if path else []
    if any("*" in seg and seg != "*" for seg in segments) or "*" in segments[:-1]:
        raise bad("'*' is only allowed as the last path segment")
    return Source(host, path)


def parse_sources(text: str, limit: int = 10) -> list[Source]:
    """Una fuente por línea o separadas por comas. Rechaza duplicados y pasar de `limit`."""
    sources: list[Source] = []
    seen: set[str] = set()
    for chunk in re.split(r"[\n,]", text):
        if not chunk.strip():
            continue
        src = normalize_source(chunk)
        key = src.label.lower()
        if key in seen:
            raise ValueError(f"Duplicate source: {src.label}.")
        seen.add(key)
        sources.append(src)
    if len(sources) > limit:
        raise ValueError(f"Too many sources: the limit is {limit}, got {len(sources)}.")
    return sources


def read_pool_file(path: str | Path) -> list[str]:
    """Los dominios registrables de un archivo de un dominio por línea (data/domain_pool.txt), sin repetir y en orden."""
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    return sorted({d for d in (registrable_domain(line) for line in lines if line.strip()) if d})


def block_entries(src: Source) -> list[str]:
    """Entradas para `blocked_domains`. Agrega la variante `www.` solo si el host es
    el dominio registrable (los subdominios no la necesitan)."""
    entries = [src.label]
    if src.host == registrable_domain(src.host):
        entries.append(f"www.{src.label}")
    return entries


def is_blocked(url: str, entries: Sequence[str]) -> bool:
    """True si `url` cae dentro de alguna entrada de bloqueo (host y subdominios; path por prefijo de segmentos)."""
    try:
        parts = urlsplit(url if "://" in url else "https://" + url)
        url_host = (parts.hostname or "").lower().rstrip(".")
    except ValueError:
        return False
    if not url_host:
        return False
    url_path = parts.path.strip("/").lower()
    for entry in entries:
        e_host, _, e_path = entry.strip().lower().partition("/")
        e_path = e_path.strip("/")
        if not (url_host == e_host or url_host.endswith("." + e_host)):
            continue
        if not e_path:
            return True
        if e_path.endswith("*"):
            if url_path.startswith(e_path[:-1]):
                return True
        elif url_path == e_path or url_path.startswith(e_path + "/"):
            return True
    return False
