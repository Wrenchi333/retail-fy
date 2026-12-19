from dataclasses import asdict

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from app.api.deps import CurrentCtx
from app.core.dates import today_ist
from app.models import Product, StockAdjustment
from app.schemas.inventory import AdjustmentIn, AdjustmentOut, InventoryOut, StockLineOut
from app.services.inventory import stock_levels

router = APIRouter(prefix="/api/inventory", tags=["inventory"])


@router.get("", response_model=InventoryOut)
def inventory(ctx: CurrentCtx) -> InventoryOut:
    inv = stock_levels(ctx.db, ctx.shop_id)
    return InventoryOut(
        today=inv.today,
        stock_value=inv.stock_value,
        low_count=sum(s.status == "low" for s in inv.items),
        out_count=sum(s.status == "out" for s in inv.items),
        forecast_message=inv.forecast_message,
        items=[StockLineOut(**asdict(s)) for s in inv.items],
    )


@router.post("/adjustments", response_model=AdjustmentOut, status_code=status.HTTP_201_CREATED)
def adjust(body: AdjustmentIn, ctx: CurrentCtx) -> StockAdjustment:
    # The scoped session only finds this shop's products, so another shop's id is a 404 too.
    if ctx.db.scalar(select(Product.id).where(Product.id == body.product_id)) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Product not found")
    day = body.date or today_ist()
    if day > today_ist():
        raise HTTPException(422, "Date can't be in the future")
    adj = StockAdjustment(
        product_id=body.product_id, date=day, qty=body.qty, reason=body.reason,
        note=body.note or None, created_by=ctx.user.id,
    )
    ctx.db.add(adj)
    ctx.db.commit()
    return adj
