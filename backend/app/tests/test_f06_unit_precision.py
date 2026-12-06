# ruff: noqa: F811
"""F-06: quantities must respect the unit's configured decimal_places; nothing is ever rounded."""

from decimal import Decimal

import pytest
from sqlalchemy import delete

from app.core.errors import AppError
from app.modules.allocations.service import _check_unit, decimal_places_of
from app.modules.donations.models import MeasurementUnit
from app.tests.m0_flow import accept, available, deliver, item, item_ids, offer, receipt, request, verify, window
from app.tests.test_donations import w  # noqa: F401
from app.tests.test_integrity import g  # noqa: F401

# Synthetic test-only units; production precision comes solely from the seeded measurement_units rows.
TEST_UNITS = {"TST_0DP": 0, "TST_1DP": 1, "TST_2DP": 2, "TST_3DP": 3}


@pytest.fixture
def units(db):
    for code, places in TEST_UNITS.items():
        if db.get(MeasurementUnit, code) is None:
            db.add(MeasurementUnit(code=code, display_name=f"Test {places}dp", dimension="MASS", decimal_places=places))
    db.commit()
    yield
    db.execute(delete(MeasurementUnit).where(MeasurementUnit.code.in_(TEST_UNITS)))
    db.commit()


def _err(db, unit, value, **kw) -> str | None:
    try:
        _check_unit(db, unit, Decimal(value), "quantity_value", **kw)
    except AppError as e:
        return e.details[0]["reason"]
    return None


@pytest.mark.parametrize(
    ("unit", "valid", "invalid"),
    [
        ("TST_0DP", ["5", "5.0", "120"], ["5.5", "0.1"]),
        ("TST_1DP", ["5.5", "5.50", "7"], ["5.55", "0.05"]),
        ("TST_2DP", ["5.55", "0.01"], ["5.555"]),
        ("TST_3DP", ["5.555", "0.001"], ["5.5555", "0.0001"]),
    ],
)
def test_unit_precision(db, units, unit, valid, invalid):
    for v in valid:
        assert _err(db, unit, v) is None, v
    for v in invalid:
        reason = _err(db, unit, v)
        assert reason is not None and "never rounded" in reason, v


def test_zero_and_negative_quantities(db, units):
    for v in ("0", "-1", "-0.5"):
        assert _err(db, "TST_3DP", v) is not None
    assert _err(db, "TST_3DP", "0", allow_zero=True) is None
    assert _err(db, "TST_3DP", "-1", allow_zero=True) is not None


def test_no_silent_rounding_helper():
    assert decimal_places_of(Decimal("5.5000")) == 1
    assert decimal_places_of(Decimal("5.5001")) == 4
    assert decimal_places_of(Decimal("50")) == 0


def test_seeded_units_enforced_on_allocation_items(g, db):
    d = available(g, item(qty="10"), item(qty="10"))
    a_id, b_id = item_ids(db, d)
    req, win = request(g, g.ngo, "30"), window(g, g.ngo, "30")
    r = offer(g, d, req, win, "3", items=[(a_id, "1.5"), (b_id, "1.5")])
    assert r.status_code == 422  # PORTION allows whole numbers only
    assert offer(g, d, req, win, "3", items=[(a_id, "1"), (b_id, "2")]).status_code == 201


def test_otp_and_receipt_quantities_respect_unit(g, db):
    d = available(g, item(qty="10"), item(qty="2.5", unit="KG"))
    portion, kg = item_ids(db, d)
    req, win = request(g, g.ngo, "4"), window(g, g.ngo, "30")
    o = offer(g, d, req, win, "4", items=[(portion, "4")]).json()["data"]
    assert accept(g, g.ngo, o["id"]).status_code == 200
    tid, code = deliver(g, g.ngo, o["id"])
    r = verify(g, tid, code, [(portion, "2.5")])
    assert r.status_code == 422 and "whole numbers only" in r.json()["error"]["details"][0]["reason"]
    assert verify(g, tid, code, [(portion, "-1")]).status_code == 422
    assert verify(g, tid, code, [(portion, "4")]).status_code == 200
    bad = receipt(g, g.ngo, tid, [{"donation_item_id": portion, "accepted_quantity": "3.5", "rejected_quantity": "0.5",
                                   "discrepancy_reason": "Half portion spilled"}])  # fmt: skip
    assert bad.status_code == 422 and "never rounded" in bad.json()["error"]["details"][0]["reason"]
    ok = receipt(g, g.ngo, tid, [{"donation_item_id": portion, "accepted_quantity": "4"}])
    assert ok.status_code == 200
    assert kg  # the KG item was never reserved, so it is not part of this task
