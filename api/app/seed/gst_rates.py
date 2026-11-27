"""Load the GST rate table from a CSV file (upsert on item + HSN).

    python -m app.seed.gst_rates                        # bundled app/seed/data/gst_rates.csv
    python -m app.seed.gst_rates --file new.csv --as-of 2026-04-01
    python -m app.seed.gst_rates --prune                # also delete rows missing from the file
    python -m app.seed.gst_rates --if-empty             # only when the table is empty (used on API start-up,
                                                        # so a restart never undoes rates loaded by hand)

Edit the CSV and re-run to update rates without a deploy. Row order is the display order. Columns:
item, category, hsn, rate, previous_rate, note, keywords
Rates follow GST 2.0 (goods from 22 Sep 2025; tobacco and pan masala from 1 Feb 2026), per the
56th GST Council press release (PIB, 3 Sep 2025) and the Feb 2026 tobacco notifications.
"""

import argparse
import csv
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, Field, StringConstraints
from sqlalchemy import delete, func, select, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db import new_session
from app.models import GstRate
from app.services.gst_math import GST_SLABS

DEFAULT_FILE = Path(__file__).parent / "data" / "gst_rates.csv"
AS_OF = date(2026, 2, 1)
SLABS = set(GST_SLABS)
# Earlier (pre-GST 2.0) slabs, allowed in previous_rate only.
OLD_SLABS = SLABS | {Decimal(x) for x in ("12", "28")}


def _blank_to_none(v):
    return None if isinstance(v, str) and not v.strip() else v


Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
OptText = Annotated[str | None, BeforeValidator(_blank_to_none)]


class GstRateRow(BaseModel):
    item: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    category: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    hsn: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=20)]
    rate: Decimal = Field(ge=0, le=40)
    previous_rate: Annotated[Decimal | None, BeforeValidator(_blank_to_none)] = None
    note: OptText = None
    keywords: OptText = None

    def model_post_init(self, _ctx) -> None:
        if self.rate not in SLABS:
            raise ValueError(f"{self.item}: {self.rate}% is not a current GST slab")
        if self.previous_rate is not None and self.previous_rate not in OLD_SLABS:
            raise ValueError(f"{self.item}: unexpected earlier rate {self.previous_rate}%")


def load_csv(path: Path = DEFAULT_FILE) -> list[GstRateRow]:
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = [GstRateRow.model_validate(r) for r in csv.DictReader(f)]
    keys = [(r.item, r.hsn) for r in rows]
    if len(keys) != len(set(keys)):
        raise ValueError("Duplicate item + HSN rows in the CSV")
    return rows


def upsert_rates(db: Session, rows: list[GstRateRow], as_of: date = AS_OF, prune: bool = False) -> int:
    if not rows:
        return 0
    values = [{**r.model_dump(), "as_of": as_of, "sort_order": n} for n, r in enumerate(rows)]
    stmt = insert(GstRate).values(values)
    stmt = stmt.on_conflict_do_update(
        constraint="uq_gst_rates_item_hsn",
        set_={
            "category": stmt.excluded.category,
            "rate": stmt.excluded.rate,
            "previous_rate": stmt.excluded.previous_rate,
            "note": stmt.excluded.note,
            "keywords": stmt.excluded.keywords,
            "as_of": stmt.excluded.as_of,
            "sort_order": stmt.excluded.sort_order,
            "updated_at": func.now(),
        },
    )
    db.execute(stmt)
    if prune:
        keep = [(r.item, r.hsn) for r in rows]
        db.execute(delete(GstRate).where(tuple_(GstRate.item, GstRate.hsn).not_in(keep)))
    return len(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--file", type=Path, default=DEFAULT_FILE)
    parser.add_argument("--as-of", type=date.fromisoformat, default=AS_OF, help="date the rates were verified")
    parser.add_argument("--prune", action="store_true", help="delete rows not in the file")
    parser.add_argument("--if-empty", action="store_true", help="do nothing if the table already has rates")
    args = parser.parse_args()

    rows = load_csv(args.file)
    with new_session() as db:
        if args.if_empty and db.scalar(select(func.count()).select_from(GstRate)):
            print("GST rate table already loaded — leaving it as is (run without --if-empty to update).")
            return
        n = upsert_rates(db, rows, args.as_of, args.prune)
        db.commit()
        total = db.scalar(select(func.count()).select_from(GstRate))
    print(f"Loaded {n} GST rates (as of {args.as_of}); table now has {total} rows")


if __name__ == "__main__":
    main()
