"""Match invoice lines to the shop's products (fuzzy on name + HSN), creating products when new."""

import re
import uuid
from decimal import Decimal
from difflib import SequenceMatcher

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Product

MATCH_THRESHOLD = 0.88
_UNIT_WORDS = {"kg": "kg", "kgs": "kg", "g": "g", "gm": "g", "gms": "g", "gram": "g", "grams": "g", "l": "l",
               "ltr": "l", "litre": "l", "liter": "l", "ml": "ml", "pc": "pcs", "pcs": "pcs", "pkt": "pack"}


def name_key(name: str) -> str:
    """'Aashirvaad Atta 5Kg.' -> 'aashirvaad atta 5 kg' (lower-case, no punctuation, numbers split from units)."""
    s = name.lower()
    s = re.sub(r"(\d)([a-z])", r"\1 \2", s)
    s = re.sub(r"([a-z])(\d)", r"\1 \2", s)
    words = re.sub(r"[^a-z0-9.]+", " ", s).replace(" .", " ").split()
    return " ".join(_UNIT_WORDS.get(w.strip("."), w.strip(".")) for w in words if w.strip("."))[:200]


def clean_hsn(hsn: str | None) -> str | None:
    if not hsn:
        return None
    digits = re.sub(r"\D", "", hsn)
    return digits[:8] or None


class ProductMatcher:
    """Caches the shop's products for one request. Session must be scoped to the shop."""

    def __init__(self, db: Session):
        self.db = db
        self._products: list[Product] | None = None

    @property
    def products(self) -> list[Product]:
        if self._products is None:
            self._products = list(self.db.scalars(select(Product)))
        return self._products

    def find(self, name: str, hsn: str | None) -> Product | None:
        key, hsn = name_key(name), clean_hsn(hsn)
        if not key:
            return None
        best, best_score = None, 0.0
        for p in self.products:
            if hsn and p.hsn and p.hsn != hsn:
                continue  # different HSN: a different product even if the name is similar
            if p.name_key == key:
                return p
            score = SequenceMatcher(None, p.name_key, key).ratio()
            if score > best_score:
                best, best_score = p, score
        return best if best_score >= MATCH_THRESHOLD else None

    def match_or_create(self, name: str, hsn: str | None, gst_percent: Decimal, unit: str) -> Product:
        product = self.find(name, hsn)
        if product is None:
            key, code = name_key(name), clean_hsn(hsn)
            product = Product(name=name.strip()[:200], name_key=key, hsn=code, default_gst_percent=gst_percent, unit=unit)
            try:
                with self.db.begin_nested():  # savepoint: a clash undoes only this insert
                    self.db.add(product)
                    self.db.flush()
            except IntegrityError:
                # Another save created the same product a moment ago — use that one.
                product = self.db.scalar(
                    select(Product).where(Product.name_key == key, func.coalesce(Product.hsn, "") == (code or ""))
                )
                if product is None:
                    raise
            self.products.append(product)
        else:
            # Fill in details the product was missing.
            if not product.hsn and clean_hsn(hsn):
                product.hsn = clean_hsn(hsn)
            if product.default_gst_percent is None:
                product.default_gst_percent = gst_percent
        return product

    def get(self, product_id: uuid.UUID) -> Product | None:
        return self.db.get(Product, product_id)  # scoped: another shop's id returns None
