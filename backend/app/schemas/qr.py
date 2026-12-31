"""
QR Code API Schemas
"""

from typing import Optional
from pydantic import BaseModel, Field


class QRScanRequest(BaseModel):
    session_id: Optional[str] = Field(default=None, description="Optional client-generated or previous session ID")
    referrer: Optional[str] = Field(default=None, max_length=500)


class QRScanResponse(BaseModel):
    session_id: str
    destination_url: str
    subscription_status: str = "active"  # "active", "expired", "inactive", etc.
    restaurant_name: str
    restaurant_slug: str


class QRResolveResponse(BaseModel):
    session_id: str
    subscription_status: str
    restaurant_name: str
    restaurant_slug: str
    redirect_url: Optional[str] = None
    review_url_status: str = "ready"  # "ready", "maps_search", "pending", "invalid", "blocked_subscription"
    tracked: bool = True


class QRDetailsResponse(BaseModel):
    slug: str
    destination_url: str
    qr_svg: str
    qr_data_url: str
    google_review_url: Optional[str] = ""
    is_direct_review_url: bool = False
    is_maps_search_url: bool = False
    review_url_status: str = "ready"  # "ready", "maps_search", "pending", "invalid"
