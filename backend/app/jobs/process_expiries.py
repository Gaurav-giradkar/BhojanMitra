"""Marks donations whose availability window has ended as EXPIRED. Run: python -m app.jobs.process_expiries"""

from app.db.session import get_sessionmaker
from app.modules.donations.service import expire_due


def main() -> int:
    with get_sessionmaker()() as db:
        n = expire_due(db)
        db.commit()
    print(f"expired_donations={n}")
    return n


if __name__ == "__main__":
    main()
