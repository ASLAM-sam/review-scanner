"""
Restaurant Administration Endpoints
Protected routes: requires valid administrator Bearer token.
"""

from typing import Optional
from fastapi import APIRouter, Depends, Query
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.api.deps import get_current_admin, get_db
from app.core.validators import is_direct_review_url, is_maps_search_url, validate_google_review_url
from app.models.user import AdminUserInDB
from app.schemas.common import APIResponse
from app.schemas.qr import QRDetailsResponse
from app.schemas.restaurant import RestaurantAdminResponse, RestaurantUpdateRequest
from app.schemas.subscription import (
    ManualSubscriptionActionResponse,
    ManualSubscriptionActivateRequest,
    ManualSubscriptionDeactivateRequest,
    ManualSubscriptionExtendRequest,
    ManualSubscriptionUpdateRequest,
    SubscriptionHistoryResponse,
    SubscriptionStatusResponse,
)
from app.services.qr_service import qr_service
from app.services.restaurant_service import restaurant_service
from app.services.subscription_service import subscription_service

router = APIRouter(prefix="/admin", tags=["Restaurant Administration"])


@router.get("/restaurant", response_model=APIResponse[RestaurantAdminResponse])
async def get_admin_restaurant_settings(
    current_admin: AdminUserInDB = Depends(get_current_admin),
    db: Optional[AsyncIOMotorDatabase] = Depends(get_db),
):
    """Retrieve complete restaurant installation settings for administrator."""
    settings_doc = await restaurant_service.get_settings(db)
    sub_status = await subscription_service.get_current_status(db)
    return APIResponse(
        success=True,
        message="Restaurant settings loaded",
        data=RestaurantAdminResponse(
            id=settings_doc.id,
            name=settings_doc.name,
            slug=settings_doc.slug,
            description=settings_doc.description,
            logo_url=settings_doc.logo_url,
            primary_color=settings_doc.primary_color,
            secondary_color=settings_doc.secondary_color,
            google_review_url=settings_doc.google_review_url,
            qr_destination_url=settings_doc.qr_destination_url,
            contact_phone=settings_doc.contact_phone,
            contact_email=settings_doc.contact_email,
            address=settings_doc.address,
            is_active=settings_doc.is_active,
            subscription_status=sub_status,
            created_at=settings_doc.created_at,
            updated_at=settings_doc.updated_at,
        ),
    )


@router.put("/restaurant", response_model=APIResponse[RestaurantAdminResponse])
async def update_admin_restaurant_settings(
    payload: RestaurantUpdateRequest,
    current_admin: AdminUserInDB = Depends(get_current_admin),
    db: Optional[AsyncIOMotorDatabase] = Depends(get_db),
):
    """Update restaurant branding, Google review URL, and configuration."""
    updated = await restaurant_service.update_settings(db=db, update_data=payload)
    sub_status = await subscription_service.get_current_status(db)
    return APIResponse(
        success=True,
        message="Restaurant settings updated successfully",
        data=RestaurantAdminResponse(
            id=updated.id,
            name=updated.name,
            slug=updated.slug,
            description=updated.description,
            logo_url=updated.logo_url,
            primary_color=updated.primary_color,
            secondary_color=updated.secondary_color,
            google_review_url=updated.google_review_url,
            qr_destination_url=updated.qr_destination_url,
            contact_phone=updated.contact_phone,
            contact_email=updated.contact_email,
            address=updated.address,
            is_active=updated.is_active,
            subscription_status=sub_status,
            created_at=updated.created_at,
            updated_at=updated.updated_at,
        ),
    )


@router.get("/qr", response_model=APIResponse[QRDetailsResponse])
async def get_admin_qr_details(
    current_admin: AdminUserInDB = Depends(get_current_admin),
    db: Optional[AsyncIOMotorDatabase] = Depends(get_db),
):
    """
    Get dynamic QR code details for printing or digital presentation.
    Stable URL ensures the printed QR never needs to be reprinted.
    """
    settings_doc = await restaurant_service.get_settings(db)
    destination = settings_doc.qr_destination_url
    svg_str, data_url = qr_service.generate_qr_assets(destination)

    review_url = (settings_doc.google_review_url or "").strip()
    if not review_url:
        review_status = "pending"
        is_direct = False
        is_maps = False
    else:
        try:
            validated = validate_google_review_url(review_url, allow_empty=False)
            is_maps = is_maps_search_url(validated)
            is_direct = is_direct_review_url(validated)
            review_status = "maps_search" if is_maps else "ready"
        except ValueError:
            review_status = "invalid"
            is_direct = False
            is_maps = False

    return APIResponse(
        success=True,
        message="Dynamic QR code assets generated",
        data=QRDetailsResponse(
            slug=settings_doc.slug,
            destination_url=destination,
            qr_svg=svg_str,
            qr_data_url=data_url,
            google_review_url=review_url,
            is_direct_review_url=is_direct,
            is_maps_search_url=is_maps,
            review_url_status=review_status,
        ),
    )


@router.get("/subscription", response_model=APIResponse[SubscriptionStatusResponse])
async def get_subscription_status(
    current_admin: AdminUserInDB = Depends(get_current_admin),
    db: Optional[AsyncIOMotorDatabase] = Depends(get_db),
):
    """Retrieve detailed subscription status, plan pricing, and period dates for this installation."""
    details = await subscription_service.get_subscription_details(db)
    return APIResponse(
        success=True,
        message="Subscription status retrieved",
        data=details,
    )


@router.get("/subscription/history", response_model=APIResponse[SubscriptionHistoryResponse])
async def get_subscription_history(
    limit: int = Query(default=50, ge=1, le=200),
    current_admin: AdminUserInDB = Depends(get_current_admin),
    db: Optional[AsyncIOMotorDatabase] = Depends(get_db),
):
    """Retrieve chronological manual subscription lifecycle and audit history."""
    history = await subscription_service.get_subscription_history(db=db, limit=limit)
    return APIResponse(
        success=True,
        message="Subscription history retrieved",
        data=history,
    )


@router.post("/subscription/activate", response_model=APIResponse[ManualSubscriptionActionResponse])
async def activate_subscription_manually(
    payload: ManualSubscriptionActivateRequest,
    current_admin: AdminUserInDB = Depends(get_current_admin),
    db: Optional[AsyncIOMotorDatabase] = Depends(get_db),
):
    """Manually activate the restaurant subscription after verifying offline payment."""
    result = await subscription_service.activate_manual(
        db=db,
        payload=payload,
        admin_username=current_admin.username,
    )
    return APIResponse(
        success=True,
        message=result.message,
        data=result,
    )


@router.post("/subscription/extend", response_model=APIResponse[ManualSubscriptionActionResponse])
async def extend_subscription_manually(
    payload: ManualSubscriptionExtendRequest,
    current_admin: AdminUserInDB = Depends(get_current_admin),
    db: Optional[AsyncIOMotorDatabase] = Depends(get_db),
):
    """
    Manually extend an active subscription or renew an expired/inactive/cancelled one.
    Preserves remaining paid days when extending before expiry.
    """
    result = await subscription_service.extend_manual(
        db=db,
        payload=payload,
        admin_username=current_admin.username,
    )
    return APIResponse(
        success=True,
        message=result.message,
        data=result,
    )


@router.post("/subscription/deactivate", response_model=APIResponse[ManualSubscriptionActionResponse])
async def deactivate_subscription_manually(
    payload: ManualSubscriptionDeactivateRequest,
    current_admin: AdminUserInDB = Depends(get_current_admin),
    db: Optional[AsyncIOMotorDatabase] = Depends(get_db),
):
    """Manually deactivate ('inactive') or cancel ('cancelled') the restaurant subscription."""
    result = await subscription_service.deactivate_manual(
        db=db,
        payload=payload,
        admin_username=current_admin.username,
    )
    return APIResponse(
        success=True,
        message=result.message,
        data=result,
    )


@router.put("/subscription", response_model=APIResponse[ManualSubscriptionActionResponse])
async def update_subscription_manually(
    payload: ManualSubscriptionUpdateRequest,
    current_admin: AdminUserInDB = Depends(get_current_admin),
    db: Optional[AsyncIOMotorDatabase] = Depends(get_db),
):
    """Manually update subscription status, start/expiry dates, reference, and notes."""
    result = await subscription_service.update_manual(
        db=db,
        payload=payload,
        admin_username=current_admin.username,
    )
    return APIResponse(
        success=True,
        message=result.message,
        data=result,
    )

