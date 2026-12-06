"""Expires due offers, then donations whose window ended. Run: python -m app.jobs.process_expiries"""

from app.db.session import get_sessionmaker
from app.modules.allocations.service import expire_offers
from app.modules.donations.service import expire_due


def main() -> dict[str, int]:
    with get_sessionmaker()() as db:
        offers = expire_offers(db)
        donations = expire_due(db)
        db.commit()
    result = {"expired_offers": offers, "expired_donations": donations}
    print(" ".join(f"{k}={v}" for k, v in result.items()))
    return result


if __name__ == "__main__":
    main()
