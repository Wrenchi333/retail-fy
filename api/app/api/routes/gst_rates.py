from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import CurrentCtx
from app.schemas.gst import GstRateOut, GstRatesOut
from app.services.gst_math import GST_SLABS
from app.services.gst_rates import categories, latest_as_of, search_rates

router = APIRouter(prefix="/api", tags=["gst"])


@router.get("/gst-rates", response_model=GstRatesOut)
def list_gst_rates(
    ctx: CurrentCtx,
    q: Annotated[str | None, Query(max_length=100, description="words to find in item, category, HSN or keywords")] = None,
    rate: Annotated[Decimal | None, Query(ge=0, le=40)] = None,
    category: Annotated[str | None, Query(max_length=80)] = None,
    limit: Annotated[int | None, Query(ge=1, le=500)] = None,
) -> GstRatesOut:
    items = search_rates(ctx.db, q=q, rate=rate, category=category, limit=limit)
    return GstRatesOut(
        as_of=latest_as_of(ctx.db),
        count=len(items),
        categories=categories(ctx.db),
        slabs=list(GST_SLABS),
        items=[GstRateOut.model_validate(i) for i in items],
    )
