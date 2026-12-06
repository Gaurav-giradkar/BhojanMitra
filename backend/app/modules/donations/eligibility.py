"""Deterministic evaluator for an admin-published eligibility policy. It holds no thresholds of its own."""

from datetime import datetime
from decimal import Decimal
from typing import Any

RULE_TYPES = (
    "DECLARATION",
    "REQUIRED_FIELD",
    "CATEGORY_GATE",
    "MAX_HOURS_PREPARED_TO_AVAILABLE_UNTIL",
    "USE_BY_COVERS_AVAILABILITY",
)
ITEM_FIELDS = ("prepared_at", "declared_use_by_at", "handling_notes")
MISSING = ("PREPARED_AT_MISSING", "USE_BY_MISSING")
_SEVERITY = {"PASS": 0, "REVIEW_REQUIRED": 1, "FAIL": 2}


def _dt(v: str | None) -> datetime | None:
    return datetime.fromisoformat(v) if v else None


def _row(rule: dict, result: str, reason: str, message: str, item: int | None = None) -> dict[str, Any]:
    return {
        "rule_code": rule["code"],
        "result": result,
        "reason_code": reason,
        "safe_message": message,
        "evidence_reference": {"rule_type": rule["type"], **({"item_index": item} if item is not None else {})},
    }


def _items_for(rule: dict, facts: dict) -> list[dict]:
    cats = set(rule.get("category_codes") or [])
    return [i for i in facts["items"] if not cats or i["food_category_code"] in cats]


def _item_check(rule: dict, item: dict, facts: dict) -> tuple[str, str] | None:
    """Returns (reason_code, message) when the item does not meet the rule, else None."""
    t = rule["type"]
    if t == "REQUIRED_FIELD":
        return None if item.get(rule["field"]) else ("FIELD_MISSING", rule["safe_message"])
    if t == "CATEGORY_GATE":
        return ("CATEGORY_GATED", rule["safe_message"])
    if t == "MAX_HOURS_PREPARED_TO_AVAILABLE_UNTIL":
        prepared = _dt(item.get("prepared_at"))
        if prepared is None:
            return ("PREPARED_AT_MISSING", "Preparation time is needed to evaluate this condition.")
        hours = Decimal((_dt(facts["available_until"]) - prepared).total_seconds()) / 3600  # type: ignore[operator]
        return ("TIME_LIMIT_EXCEEDED", rule["safe_message"]) if hours > Decimal(str(rule["max_hours"])) else None
    if t == "USE_BY_COVERS_AVAILABILITY":
        use_by = _dt(item.get("declared_use_by_at"))
        if use_by is None:
            return ("USE_BY_MISSING", "A use-by time is needed to evaluate this condition.")
        bad = use_by < _dt(facts["available_until"])  # type: ignore[operator]
        return ("USE_BY_BEFORE_WINDOW_END", rule["safe_message"]) if bad else None
    return None


def evaluate(rules: list[dict], facts: dict) -> tuple[str, list[dict[str, Any]]]:
    rows: list[dict[str, Any]] = []
    for rule in rules:
        items = _items_for(rule, facts)
        if rule["type"] == "DECLARATION":
            if not items:
                rows.append(_row(rule, "PASS", "NOT_APPLICABLE", "Not applicable to these items."))
            elif rule["code"] in facts["declarations"]:
                rows.append(_row(rule, "PASS", "DECLARATION_CONFIRMED", "Declaration confirmed."))
            else:
                rows.append(_row(rule, rule["outcome"], "DECLARATION_NOT_CONFIRMED", rule["safe_message"]))
            continue
        if not items:
            rows.append(_row(rule, "PASS", "NOT_APPLICABLE", "Not applicable to these items."))
        for item in items:
            miss = _item_check(rule, item, facts)
            if miss is None:
                rows.append(_row(rule, "PASS", "CONDITION_MET", "Condition met.", item["index"]))
            else:
                # Unknown facts never pass; they take the rule's configured missing_outcome, else its outcome.
                result = rule.get("missing_outcome") or rule["outcome"] if miss[0] in MISSING else rule["outcome"]
                rows.append(_row(rule, result, miss[0], miss[1], item["index"]))
    worst = max((r["result"] for r in rows), key=_SEVERITY.__getitem__, default="PASS")
    return worst, rows
