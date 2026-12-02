"""Bi temporal belief ledger.

Each fact is a slowly changing dimension. A version has a valid time, the sessions when it was true for the user,
and a recorded time, the sessions when the memory store had it as a current note. Comparing the two clocks tells
you if a revision landed, landed late, or never landed.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass
class Version:
    value: str
    valid_from: int
    valid_to: int | None
    recorded_from: int | None = None
    recorded_to: int | None = None

    def valid_at(self, session: int) -> bool:
        return self.valid_from <= session and (self.valid_to is None or session < self.valid_to)

    def recorded_at(self, session: int) -> bool:
        if self.recorded_from is None or session < self.recorded_from:
            return False
        return self.recorded_to is None or session < self.recorded_to

    @property
    def record_lag(self) -> int | None:
        """Sessions between the user saying it and memory having it. None means it never landed."""
        if self.recorded_from is None:
            return None
        return self.recorded_from - self.valid_from


@dataclass
class FactLedger:
    fact_id: str
    versions: list[Version]

    def current(self, session: int) -> Version | None:
        for v in self.versions:
            if v.valid_at(session):
                return v
        return None

    def stale_recorded(self, session: int) -> list[Version]:
        """Versions memory still holds as current at a session after their valid time ended."""
        return [v for v in self.versions if v.valid_to is not None and v.valid_to <= session and v.recorded_at(session)]

    def to_dict(self) -> dict:
        return {"fact_id": self.fact_id, "versions": [asdict(v) for v in self.versions]}


def build_versions(spec_versions: list[dict]) -> list[Version]:
    """Turn spec versions, sorted by valid_from, into closed and open versions."""
    ordered = sorted(spec_versions, key=lambda v: v["valid_from"])
    out = []
    for i, v in enumerate(ordered):
        nxt = ordered[i + 1]["valid_from"] if i + 1 < len(ordered) else None
        out.append(Version(value=v["value"], valid_from=v["valid_from"], valid_to=nxt))
    return out


def record_times(present_by_session: dict[int, bool]) -> tuple[int | None, int | None]:
    """First session a version is present in memory, and the first later session it is gone."""
    start = end = None
    for s in sorted(present_by_session):
        if present_by_session[s] and start is None:
            start = s
        elif start is not None and not present_by_session[s] and end is None:
            end = s
    return start, end
