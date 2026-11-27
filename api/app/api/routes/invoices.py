import datetime as dt
import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Response, status
from sqlalchemy import func, select

from app.api.deps import CurrentCtx
from app.models import Product
from app.schemas.invoice import EXPENSE_CATEGORIES, InvoiceIn, InvoiceOut, InvoicePage, ProductOut
from app.services.invoices import (
    DuplicateInvoice,
    InvoiceNotFound,
    UploadLinkError,
    create_invoice,
    delete_invoice,
    get_invoice,
    list_invoices,
    to_out,
    update_invoice,
)
from app.services.products import name_key

router = APIRouter(prefix="/api", tags=["invoices"])


def _not_found() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, "Invoice not found")


@router.get("/invoices", response_model=InvoicePage)
def invoices(
    ctx: CurrentCtx,
    kind: Literal["sale", "purchase", "expense"] | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    date_from: Annotated[dt.date | None, Query(alias="from")] = None,
    date_to: Annotated[dt.date | None, Query(alias="to")] = None,
    payment_status: Literal["paid", "unpaid"] | None = None,
    overdue: bool = False,
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> InvoicePage:
    return list_invoices(
        ctx.db, kind=kind, q=q, date_from=date_from, date_to=date_to,
        payment_status=payment_status, overdue=overdue, page=page, page_size=page_size,
    )


@router.post("/invoices", response_model=InvoiceOut, status_code=status.HTTP_201_CREATED)
def create(body: InvoiceIn, ctx: CurrentCtx) -> InvoiceOut:
    try:
        invoice = create_invoice(ctx.db, ctx.shop, ctx.user.id, body)
    except DuplicateInvoice as e:
        old = e.existing
        who = old.party_name or old.party_gstin or "this party"
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {
                "code": "duplicate_invoice",
                "message": f"Bill {old.invoice_number} from {who} is already saved (dated {old.date:%d %b %Y}).",
                "duplicate_of": str(old.id),
            },
        ) from None
    except UploadLinkError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from None
    ctx.db.commit()
    return to_out(get_invoice(ctx.db, invoice.id))


@router.get("/invoices/{invoice_id}", response_model=InvoiceOut)
def read(invoice_id: uuid.UUID, ctx: CurrentCtx) -> InvoiceOut:
    try:
        return to_out(get_invoice(ctx.db, invoice_id))
    except InvoiceNotFound:
        raise _not_found() from None


@router.put("/invoices/{invoice_id}", response_model=InvoiceOut)
def update(invoice_id: uuid.UUID, body: InvoiceIn, ctx: CurrentCtx) -> InvoiceOut:
    try:
        update_invoice(ctx.db, ctx.shop, invoice_id, body)
    except InvoiceNotFound:
        raise _not_found() from None
    except UploadLinkError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from None
    ctx.db.commit()
    return to_out(get_invoice(ctx.db, invoice_id))


@router.delete("/invoices/{invoice_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete(invoice_id: uuid.UUID, ctx: CurrentCtx) -> Response:
    try:
        delete_invoice(ctx.db, invoice_id)
    except InvoiceNotFound:
        raise _not_found() from None
    ctx.db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/products", response_model=list[ProductOut], tags=["products"])
def products(ctx: CurrentCtx, q: Annotated[str | None, Query(max_length=100)] = None, limit: int = Query(10, ge=1, le=50)):
    stmt = select(Product)
    if q and (key := name_key(q)):
        stmt = stmt.where(Product.name_key.contains(key, autoescape=True)).order_by(
            Product.name_key.startswith(key, autoescape=True).desc(), func.length(Product.name)
        )
    else:
        stmt = stmt.order_by(Product.name)
    return list(ctx.db.scalars(stmt.limit(limit)))


@router.get("/meta/expense-categories", response_model=list[str], tags=["meta"])
def expense_categories() -> list[str]:
    return EXPENSE_CATEGORIES
