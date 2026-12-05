"""Quality-control rules for EXFOR tables and points.

Table-level rules (a failing table is excluded as a whole, with the rule's reason):
  T1  SF6 must be SIG (integrated cross-section).
  T2  SF9 must be blank. EVAL, DERIV, CALC, ... are not experimental observations.
  T3  SF8 must be blank (cross-section) or SFC (astrophysical S-factor). AV, MXW, D4PI, ... are
      averaged or differential quantities with a different definition.
  T4  The unit must match the quantity: B for SIG, B*EV for SFC.
  T5  Target and process must match the catalog reaction (guards against mis-filed tables).
  T6  Curated decisions (``backend/catalog/qa_decisions.json``) with documented evidence.

Point-level rules:
  P1  Non-finite energy or value (NAN in the table): dropped.
  P2  Value ≤ 0 (non-detection or upper limit): dropped. The log target is undefined.
  P3  Duplicates: the same measurement given twice in one EXFOR entry (as SIG and as SFC), or
      an identical (E, σ) pair in two tables. The first occurrence is kept: SIG before SFC,
      then by entry id.

The consistency check against ENDF/B-VIII.0 only *flags* tables. Excluding data because they
disagree with the evaluation, and then comparing the model with that same evaluation, would be
circular. Every flagged table therefore needs an explicit curated decision.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from backend.data_pipeline.exfor_tables import ExforTable

DECISIONS_FILE = Path(__file__).resolve().parent.parent / "catalog" / "qa_decisions.json"

EXPECTED_UNIT = {"SIG": "B", "SFC": "B*EV"}
EXFOR_PARTICLE_CODE = {"n": "N", "p": "P", "d": "D", "t": "T", "h": "HE3", "a": "A", "g": "G"}


@dataclass(frozen=True)
class TableVerdict:
    accepted: bool
    quantity: str | None  # "SIG" or "SFC" when accepted
    rule: str | None
    reason: str | None


def classify_table(table: ExforTable, expected_process: str, expected_target: tuple[int, int]) -> TableVerdict:
    code = table.reaction_code
    if code.sf6 != "SIG":
        return TableVerdict(False, None, "T1", f"not an integrated cross-section (EXFOR SF6 = {code.sf6!r})")
    if code.sf9:
        return TableVerdict(False, None, "T2", f"not experimental: EXFOR data type {code.sf9}")
    if code.sf8 not in ("", "SFC"):
        return TableVerdict(False, None, "T3", f"modifier {code.sf8}: averaged or differential quantity, not a pointwise cross-section")
    quantity = "SFC" if code.sf8 == "SFC" else "SIG"
    if table.data_unit != EXPECTED_UNIT[quantity]:
        return TableVerdict(False, None, "T4", f"unexpected unit {table.data_unit} for {quantity}")
    if (table.target_Z, table.target_A) != expected_target or code.process != expected_process:
        return TableVerdict(False, None, "T5", f"table is {code.raw}, expected process {expected_process} on Z={expected_target[0]}, A={expected_target[1]}")
    return TableVerdict(True, quantity, None, None)


def _id_matches(pattern: str, entry_id: str) -> bool:
    return entry_id == pattern or entry_id.startswith(pattern + "-")


@dataclass(frozen=True)
class QaDecision:
    exfor: str
    action: str  # "keep" or "exclude"
    reason: str
    evidence: str
    decided: str
    overlap_with: tuple[str, ...] = ()  # tables whose cross-entry overlap with this one was reviewed

    def matches(self, entry_id: str) -> bool:
        return _id_matches(self.exfor, entry_id)

    def covers_overlap_with(self, other_entry_id: str) -> bool:
        return any(_id_matches(p, other_entry_id) for p in self.overlap_with)


@dataclass(frozen=True)
class QaDecisions:
    threshold_dex: float
    decisions: tuple[QaDecision, ...]

    @classmethod
    def load(cls, path: Path = DECISIONS_FILE) -> QaDecisions:
        raw = json.loads(path.read_text(encoding="utf-8"))
        decisions = tuple(QaDecision(**{**d, "overlap_with": tuple(d.get("overlap_with", ()))}) for d in raw["decisions"])
        for d in decisions:
            if d.action not in ("keep", "exclude") or not d.reason.strip() or not d.evidence.strip():
                raise ValueError(f"QA decision for {d.exfor} needs action keep/exclude, a reason and evidence")
        return cls(float(raw["consistency_flag_threshold_dex"]), decisions)

    def for_table(self, entry_id: str) -> list[QaDecision]:
        return [d for d in self.decisions if d.matches(entry_id)]

    def overlap_reviewed(self, a: str, b: str) -> bool:
        """True if a decision on one table explicitly names the other as a reviewed overlap."""
        return any(d.covers_overlap_with(b) for d in self.for_table(a)) or any(d.covers_overlap_with(a) for d in self.for_table(b))
