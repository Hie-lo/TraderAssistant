from typing import Any, List, Optional
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.api.deps import check_ai_limit
from app.core.security import AuthenticatedUser
from app.schemas.common import CamelModel
from app.services.ai_service import AIService

router = APIRouter(prefix="/ai", tags=["AI Chart Validator"])


class CandleInputSchema(BaseModel):
    timestamp: Optional[int] = None
    open: float
    high: float
    low: float
    close: float
    volume: Optional[float] = 0.0


class ShapePointInputSchema(BaseModel):
    timestamp: Optional[int] = None
    dataIndex: Optional[int] = None
    value: Optional[float] = None


class ShapeInputSchema(BaseModel):
    id: Optional[str] = None
    name: str = Field(default="trendline", max_length=64)
    color: Optional[str] = Field(default=None, max_length=32)
    points: List[ShapePointInputSchema] = Field(..., min_length=1, max_length=20)


class IndicatorInputSchema(BaseModel):
    name: str = Field(..., min_length=1, max_length=32)
    paneId: Optional[str] = Field(default=None, max_length=64)
    calcParams: Optional[List[Any]] = Field(default=None, max_length=10)


class AnalyzeChartRequestSchema(CamelModel):
    symbol: str = Field(..., min_length=2, max_length=24)
    timeframe: str = Field(..., min_length=1, max_length=8)
    candles: List[CandleInputSchema] = Field(..., min_length=1, max_length=60)
    shapes: List[ShapeInputSchema] = Field(..., min_length=1, max_length=50)
    indicators: List[IndicatorInputSchema] = Field(default_factory=list, max_length=20)


class AnalyzeChartResponseSchema(CamelModel):
    analysis: str
    provider: str
    model: str
    is_fallback: bool


@router.post("/analyze-chart", response_model=AnalyzeChartResponseSchema)
async def analyze_superchart_with_ai(
    payload: AnalyzeChartRequestSchema,
    current_user: AuthenticatedUser = Depends(check_ai_limit),
):
    """VIP-only AI Chart Validator (strictly limited to 3 requests/hour per user)."""
    result = await AIService.analyze_chart(
        symbol=payload.symbol.strip().upper(),
        timeframe=payload.timeframe.strip(),
        candles=[c.model_dump() for c in payload.candles[-50:]],
        shapes=[s.model_dump() for s in payload.shapes],
        indicators=[i.model_dump() for i in payload.indicators],
    )
    return AnalyzeChartResponseSchema(**result)
