from typing import Literal, Optional
from pydantic import BaseModel, Field


class BidRequest(BaseModel):
    request_id: str
    publisher_id: str
    geo: Literal["US", "UK", "DE", "IN"]
    device: Literal["ctv", "mobile_app", "mobile_web", "desktop"]
    hour: int = Field(ge=0, le=23)
    floor: Optional[float] = Field(default=None, ge=0)


class BidResponse(BaseModel):
    filled: bool
    winner: Optional[str]
    price: Optional[float]
    latency_ms: float
