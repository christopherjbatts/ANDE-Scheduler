"""Technician name display and ordering: last name first, alphabetical by last name.

Stored names are never rewritten. A stored "First Last" is shown as "Last, First";
a name already stored as "Last, First" is shown as entered (spacing normalised).
"""
from __future__ import annotations


def split_name(name: str | None) -> tuple[str, str]:
    """Return (last, first)."""
    raw = " ".join(str(name or "").split())
    if not raw:
        return "", ""
    if "," in raw:
        last, _, first = raw.partition(",")
        return last.strip(), " ".join(first.split())
    parts = raw.split(" ")
    if len(parts) == 1:
        return parts[0], ""
    return parts[-1], " ".join(parts[:-1])


def display_name(name: str | None) -> str:
    last, first = split_name(name)
    if last and first:
        return f"{last}, {first}"
    return last or first


def name_sort_key(name: str | None) -> tuple[str, str, str]:
    last, first = split_name(name)
    return (last.casefold(), first.casefold(), str(name or "").casefold())


def same_person_key(name: str | None) -> str:
    """Key that treats 'Flavio Silva' and 'Silva, Flavio' as the same name."""
    last, first = split_name(name)
    return f"{last} {first}".strip().casefold()
