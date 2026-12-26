"""Player name normalization for joining injury reports ↔ DARKO ↔ NBA API."""

from __future__ import annotations

import re
import unicodedata


def strip_accents(s: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c)
    )


def normalize_name(name: str) -> str:
    """Lowercase, strip accents/punctuation, collapse whitespace."""
    if not name:
        return ""
    s = strip_accents(name).lower().strip()
    s = s.replace(".", " ")
    s = re.sub(r"[''`]", "", s)
    # Fix glued suffixes from PDF text: smithjr → smith jr
    s = re.sub(r"([a-z])(jr|sr|ii|iii|iv)\b", r"\1 \2", s)
    s = re.sub(r"[^a-z0-9\s\-]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    # Jr/Sr/II/III suffixes dropped for matching
    s = re.sub(r"\b(jr|sr|ii|iii|iv)\b", "", s).strip()
    s = re.sub(r"\s+", " ", s)
    return s


def injury_report_to_display(name: str) -> str:
    """'Brown, Jaylen' → 'Jaylen Brown'."""
    if not name:
        return ""
    if "," in name:
        last, first = name.split(",", 1)
        return f"{first.strip()} {last.strip()}"
    return name.strip()


def display_to_key(name: str) -> str:
    return normalize_name(name)


def injury_to_key(name: str) -> str:
    return normalize_name(injury_report_to_display(name))
