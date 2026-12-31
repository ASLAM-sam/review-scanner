"""
Manual Subscription Schemas
Pydantic schemas for manual subscription administration API validation.
Payments are collected offline and verified manually by the operator/admin.
"""

from datetime import datetime
from typing import List, Literal, Optional
from pydantic import BaseModel, Field

SubscriptionLifecycleStatus = Literal["active", "inactive", "expired", "cancelled"]


class SubscriptionStatusResponse(BaseModel):
    status: str = Field(..., description="'active', 'inactive', 'expired', 'cancelled'")
    plan_id: str
    plan_name: str
    amount_paise: int
    amount_display: str
    currency: str
    billing_interval: str
    started_at: Optional[datetime] = None
    current_period_start: Optional[datetime] = None
    current_period_end: Optional[datetime] = None
    expires_at: datetime
    remaining_days: int
    is_expired: bool
    can_renew: bool
    payment_reference: Optional[str] = None
    notes: Optional[str] = None
    updated_by: Optional[str] = None
    action: Optional[str] = None
    updated_at: Optional[datetime] = None


class ManualSubscriptionActivateRequest(BaseModel):
    started_at: Optional[datetime] = None
    expires_at: Optional[datetime] = None
    months: int = Field(default=1, ge=1, le=36)
    payment_reference: Optional[str] = Field(default=None, max_length=120)
    notes: Optional[str] = Field(default=None, max_length=500)


class ManualSubscriptionExtendRequest(BaseModel):
    months: int = Field(default=1, ge=1, le=36)
    expires_at: Optional[datetime] = None
    payment_reference: Optional[str] = Field(default=None, max_length=120)
    notes: Optional[str] = Field(default=None, max_length=500)


class ManualSubscriptionDeactivateRequest(BaseModel):
    status: Literal["inactive", "cancelled"] = "inactive"
    notes: Optional[str] = Field(default=None, max_length=500)


class ManualSubscriptionUpdateRequest(BaseModel):
    status: SubscriptionLifecycleStatus
    started_at: Optional[datetime] = None
    expires_at: Optional[datetime] = None
    payment_reference: Optional[str] = Field(default=None, max_length=120)
    notes: Optional[str] = Field(default=None, max_length=500)


class ManualSubscriptionActionResponse(BaseModel):
    subscription: SubscriptionStatusResponse
    message: str


class SubscriptionHistoryItem(BaseModel):
    id: Optional[str] = None
    status: str
    action: Optional[str] = None
    amount_paise: int
    amount_display: str
    currency: str
    started_at: Optional[datetime] = None
    current_period_start: Optional[datetime] = None
    current_period_end: Optional[datetime] = None
    expires_at: datetime
    payment_reference: Optional[str] = None
    notes: Optional[str] = None
    updated_by: Optional[str] = None
    created_at: datetime


class SubscriptionHistoryResponse(BaseModel):
    records: List[SubscriptionHistoryItem]
    total: int
