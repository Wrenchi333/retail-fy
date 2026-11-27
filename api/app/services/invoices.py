"""Create / update / list invoices. Totals are always recomputed here from the lines — never trusted from input."""

import datetime as dt
import uuid
from decimal import Decimal

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.dates import fy_start, today_ist
from app.models import Invoice, InvoiceItem, Shop, Upload
from app.schemas.invoice import InvoiceCounts, InvoiceIn, InvoiceOut, InvoicePage, InvoiceSummary
from app.services.gst_math import compute_invoice, compute_line, supply_type_for, total_mismatch
from app.services.products import ProductMatcher, clean_hsn


class InvoiceNotFound(LookupError):
    pass


class UploadLinkError(ValueError):
    pass


class DuplicateInvoice(Exception):
    def __init__(self, existing: Invoice):
        super().__init__("duplicate invoice")
        self.existing = existing


def _norm(value: str | None) -> str:
    return "".join((value or "").lower().split())


def find_duplicate(db: Session, data: InvoiceIn) -> Invoice | None:
    """An earlier bill with the same type and number, from the same party, in the same financial year.

    Bill numbers restart every April, so other years never count. The party matches on GSTIN, or on name
    (ignoring case and spaces) when one of the two copies has no GSTIN; two different GSTINs never match.
    """
    number = _norm(data.invoice_number)
    if not number:
        return None
    start = fy_start(data.date)
    same_name = func.lower(func.replace(func.coalesce(Invoice.party_name, ""), " ", "")) == _norm(data.party_name)
    if data.party_gstin:
        party = or_(Invoice.party_gstin == data.party_gstin, and_(Invoice.party_gstin.is_(None), same_name))
    elif _norm(data.party_name):
        party = same_name
    else:
        party = and_(Invoice.party_name.is_(None), Invoice.party_gstin.is_(None))
    stmt = select(Invoice).where(
        Invoice.kind == data.kind,
        func.lower(func.replace(func.coalesce(Invoice.invoice_number, ""), " ", "")) == number,
        Invoice.date >= start,
        Invoice.date < start.replace(year=start.year + 1),
        party,
    )
    return db.scalar(stmt.order_by(Invoice.created_at).limit(1))


def _link_upload(db: Session, invoice: Invoice, upload_id: uuid.UUID | None) -> None:
    if upload_id is None or upload_id == invoice.upload_id:
        return
    if db.get(Upload, upload_id) is None:  # scoped: another shop's upload looks missing
        raise UploadLinkError("That uploaded file wasn't found")
    taken = db.scalar(select(Invoice.id).where(Invoice.upload_id == upload_id, Invoice.id != invoice.id))
    if taken:
        raise UploadLinkError("This scanned file is already saved as another invoice")
    invoice.upload_id = upload_id
    invoice.source = "upload"


def _apply(db: Session, shop: Shop, invoice: Invoice, data: InvoiceIn) -> Invoice:
    party_state = data.party_state_code or (data.party_gstin[:2] if data.party_gstin else None)
    supply = data.supply_type or supply_type_for(shop.state_code, party_state)

    matcher = ProductMatcher(db)
    items: list[InvoiceItem] = []
    totals = []
    for n, line in enumerate(data.lines, start=1):
        t = compute_line(line.qty, line.rate_before_gst, line.gst_percent, supply)
        totals.append(t)
        product_id = None
        if data.kind != "expense":
            product = matcher.get(line.product_id) if line.product_id else None
            product = product or matcher.match_or_create(line.name, line.hsn, line.gst_percent, line.unit)
            product_id = product.id
        items.append(
            InvoiceItem(
                product_id=product_id,
                line_no=n,
                name=line.name,
                hsn=clean_hsn(line.hsn),
                qty=line.qty,
                unit=line.unit,
                rate_before_gst=line.rate_before_gst,
                gst_percent=line.gst_percent,
                taxable_value=t.taxable_value,
                cgst=t.cgst,
                sgst=t.sgst,
                igst=t.igst,
                line_total=t.line_total,
            )
        )
    inv = compute_invoice(totals, data.round_off)

    invoice.kind = data.kind
    invoice.invoice_number = data.invoice_number or None
    invoice.date = data.date
    invoice.party_name = data.party_name or None
    invoice.party_gstin = data.party_gstin
    invoice.party_state_code = party_state
    invoice.supply_type = supply
    invoice.expense_category = data.expense_category
    invoice.payment_status = data.payment_status
    invoice.due_date = data.due_date
    invoice.notes = data.notes or None
    invoice.printed_total = data.printed_total
    invoice.taxable_value = inv.taxable_value
    invoice.cgst, invoice.sgst, invoice.igst = inv.cgst, inv.sgst, inv.igst
    invoice.tax_total = inv.tax_total
    invoice.round_off = inv.round_off
    invoice.grand_total = inv.grand_total
    invoice.items = items
    return invoice


def is_overdue(inv: Invoice, today: dt.date | None = None) -> bool:
    return inv.payment_status == "unpaid" and inv.due_date is not None and inv.due_date < (today or today_ist())


def to_out(inv: Invoice) -> InvoiceOut:
    out = InvoiceOut.model_validate(inv)
    out.overdue = is_overdue(inv)
    out.total_mismatch = total_mismatch(inv.printed_total, inv.grand_total)
    return out


def create_invoice(db: Session, shop: Shop, user_id: uuid.UUID | None, data: InvoiceIn, source: str = "manual") -> Invoice:
    if not data.allow_duplicate and (existing := find_duplicate(db, data)):
        raise DuplicateInvoice(existing)
    invoice = Invoice(source=source, created_by=user_id)
    _apply(db, shop, invoice, data)
    _link_upload(db, invoice, data.upload_id)
    db.add(invoice)
    db.flush()
    return invoice


def get_invoice(db: Session, invoice_id: uuid.UUID) -> Invoice:
    invoice = db.scalar(select(Invoice).where(Invoice.id == invoice_id).options(selectinload(Invoice.items)))
    if invoice is None:
        raise InvoiceNotFound(invoice_id)
    return invoice


def update_invoice(db: Session, shop: Shop, invoice_id: uuid.UUID, data: InvoiceIn) -> Invoice:
    invoice = get_invoice(db, invoice_id)
    _apply(db, shop, invoice, data)
    _link_upload(db, invoice, data.upload_id)
    db.flush()
    return invoice


def delete_invoice(db: Session, invoice_id: uuid.UUID) -> None:
    db.delete(get_invoice(db, invoice_id))
    db.flush()


def list_invoices(
    db: Session,
    *,
    kind: str | None = None,
    q: str | None = None,
    date_from: dt.date | None = None,
    date_to: dt.date | None = None,
    payment_status: str | None = None,
    overdue: bool = False,
    page: int = 1,
    page_size: int = 25,
) -> InvoicePage:
    today = today_ist()
    filters = []
    if q:
        term = q.strip().lower()
        cols = (Invoice.party_name, Invoice.invoice_number, Invoice.expense_category, Invoice.party_gstin)
        filters.append(or_(*[func.lower(func.coalesce(c, "")).contains(term, autoescape=True) for c in cols]))
    if date_from:
        filters.append(Invoice.date >= date_from)
    if date_to:
        filters.append(Invoice.date <= date_to)
    if payment_status:
        filters.append(Invoice.payment_status == payment_status)
    if overdue:
        filters.append(and_(Invoice.payment_status == "unpaid", Invoice.due_date < today))

    # Tab counts ignore the kind filter so every tab shows its own number.
    counts = InvoiceCounts()
    for k, n in db.execute(select(Invoice.kind, func.count()).where(*filters).group_by(Invoice.kind)):
        setattr(counts, k, n)
        counts.all += n

    where = [*filters, Invoice.kind == kind] if kind else filters
    total, amount = db.execute(
        select(func.count(), func.coalesce(func.sum(Invoice.grand_total), 0)).select_from(Invoice).where(*where)
    ).one()
    rows = db.scalars(
        select(Invoice)
        .where(*where)
        .order_by(Invoice.date.desc(), Invoice.created_at.desc(), Invoice.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    items = []
    for inv in rows:
        s = InvoiceSummary.model_validate(inv)
        s.overdue = is_overdue(inv, today)
        items.append(s)
    return InvoicePage(items=items, total=total, page=page, page_size=page_size, counts=counts, total_amount=Decimal(amount))
