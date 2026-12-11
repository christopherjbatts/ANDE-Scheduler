"""Double-booking detector.

Two assignments for the same technician conflict when their inclusive date
ranges overlap:  a.start <= b.end  and  b.start <= a.end.
"""
from __future__ import annotations

from collections import defaultdict


def overlaps(a_start: str, a_end: str, b_start: str, b_end: str) -> bool:
    # ISO dates compare correctly as strings
    return a_start <= b_end and b_start <= a_end


def find_conflicts(assignments: list[dict]) -> list[dict]:
    by_tech: dict[int, list[dict]] = defaultdict(list)
    for a in assignments:
        by_tech[a["technician_id"]].append(a)
    out = []
    for tech_id, items in by_tech.items():
        items.sort(key=lambda x: (x["start_date"], x["end_date"], x["id"]))
        for i, a in enumerate(items):
            for b in items[i + 1:]:
                if b["start_date"] > a["end_date"]:
                    break
                out.append({
                    "technician_id": tech_id,
                    "technician_name": a.get("technician_name", ""),
                    "a_id": a["id"], "a_client": a["client"],
                    "b_id": b["id"], "b_client": b["client"],
                    "overlap_start": max(a["start_date"], b["start_date"]),
                    "overlap_end": min(a["end_date"], b["end_date"]),
                })
    out.sort(key=lambda c: (c["overlap_start"], c["technician_name"]))
    return out


def all_conflicts(conn) -> list[dict]:
    rows = conn.execute(
        """SELECT a.id, a.technician_id, a.client, a.start_date, a.end_date, t.name AS technician_name
           FROM assignments a JOIN technicians t ON t.id = a.technician_id""").fetchall()
    return find_conflicts([dict(r) for r in rows])


def conflicts_for(conn, technician_id: int, start: str, end: str, exclude_id: int | None = None) -> list[dict]:
    rows = conn.execute(
        """SELECT id, client, location, start_date, end_date, shift FROM assignments
           WHERE technician_id = ? AND start_date <= ? AND end_date >= ? AND id IS NOT ?
           ORDER BY start_date""",
        (technician_id, end, start, exclude_id)).fetchall()
    return [dict(r) for r in rows]


def conflicting_ids(conflicts: list[dict]) -> set[int]:
    s = set()
    for c in conflicts:
        s.add(c["a_id"]); s.add(c["b_id"])
    return s
