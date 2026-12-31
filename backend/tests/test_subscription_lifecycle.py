"""
Manual Subscription Lifecycle, Expiry Enforcement, Audit History & Permanent QR Test Suite
Single-Tenant Independent Restaurant Deployment (No online payment gateway)
"""

from datetime import datetime, timedelta, timezone
import pytest

from app.core.config import settings
from app.db.collections import COLLECTION_SUBSCRIPTION_RECORDS
from app.services.subscription_service import (
    add_calendar_month,
    add_calendar_months,
    subscription_service,
)


# ==============================================================================
# 1. Deterministic Calendar Month Arithmetic Tests
# ==============================================================================

def test_calendar_month_arithmetic_standard():
    dt = datetime(2026, 3, 15, 10, 30, 0, tzinfo=timezone.utc)
    res = add_calendar_month(dt)
    assert res.year == 2026
    assert res.month == 4
    assert res.day == 15
    assert res.hour == 10
    assert res.minute == 30


def test_calendar_month_arithmetic_jan_31_to_feb():
    # 2026 is not a leap year -> Feb has 28 days
    dt = datetime(2026, 1, 31, 14, 0, 0, tzinfo=timezone.utc)
    res = add_calendar_month(dt)
    assert res.year == 2026
    assert res.month == 2
    assert res.day == 28


def test_calendar_month_arithmetic_multi_month_anchor_preserved():
    dt = datetime(2026, 1, 31, 12, 0, 0, tzinfo=timezone.utc)
    res = add_calendar_months(dt, 2)
    assert res.year == 2026
    assert res.month == 3
    assert res.day == 31


def test_calendar_month_arithmetic_leap_year_feb_29():
    # 2028 is a leap year -> Feb has 29 days
    dt = datetime(2028, 1, 31, 12, 0, 0, tzinfo=timezone.utc)
    res = add_calendar_month(dt)
    assert res.year == 2028
    assert res.month == 2
    assert res.day == 29

    res_mar = add_calendar_month(res)
    assert res_mar.year == 2028
    assert res_mar.month == 3
    assert res_mar.day == 29


def test_calendar_month_arithmetic_december_to_january():
    dt = datetime(2026, 12, 10, 8, 0, 0, tzinfo=timezone.utc)
    res = add_calendar_month(dt)
    assert res.year == 2027
    assert res.month == 1
    assert res.day == 10


def test_calendar_month_arithmetic_31_day_to_30_day_month():
    dt = datetime(2026, 5, 31, 12, 0, 0, tzinfo=timezone.utc)
    res = add_calendar_month(dt)
    assert res.year == 2026
    assert res.month == 6
    assert res.day == 30


# ==============================================================================
# 2. Permanent QR Code Integrity Tests
# ==============================================================================

@pytest.mark.asyncio
async def test_permanent_qr_integrity_across_subscription_lifecycle(async_client, auth_headers, mock_db):
    """
    CRITICAL TEST:
    The QR code URL must remain permanent and identical before expiry, during expiry, and after manual renewal.
    """
    # 1. Fetch QR details while subscription is active
    qr_res_1 = await async_client.get("/api/v1/admin/qr", headers=auth_headers)
    assert qr_res_1.status_code == 200
    initial_url = qr_res_1.json()["data"]["destination_url"]
    initial_slug = qr_res_1.json()["data"]["slug"]

    # 2. Expire the subscription
    past_date = datetime.now(timezone.utc) - timedelta(days=5)
    await mock_db[COLLECTION_SUBSCRIPTION_RECORDS].delete_many({})
    await mock_db[COLLECTION_SUBSCRIPTION_RECORDS].insert_one({
        "plan_id": settings.SUBSCRIPTION_PLAN_ID,
        "plan_name": settings.SUBSCRIPTION_PLAN_NAME,
        "status": "expired",
        "amount_paise": settings.SUBSCRIPTION_AMOUNT_PAISE,
        "currency": settings.PAYMENT_CURRENCY,
        "billing_interval": "monthly",
        "expires_at": past_date,
        "created_at": past_date,
        "updated_at": past_date,
    })

    assert await subscription_service.get_current_status(mock_db) == "expired"

    # 3. Check QR details while expired -> identical URL
    qr_res_2 = await async_client.get("/api/v1/admin/qr", headers=auth_headers)
    assert qr_res_2.status_code == 200
    assert qr_res_2.json()["data"]["destination_url"] == initial_url
    assert qr_res_2.json()["data"]["slug"] == initial_slug

    # 4. Customer resolves expired QR -> blocked
    resolve_expired = await async_client.get(f"/api/v1/public/qr/resolve?slug={initial_slug}")
    assert resolve_expired.status_code == 200
    assert resolve_expired.json()["data"]["subscription_status"] == "expired"
    assert resolve_expired.json()["data"]["redirect_url"] is None

    # 5. Admin manually renews subscription (+1 month)
    renew_res = await async_client.post(
        "/api/v1/admin/subscription/extend",
        json={"months": 1, "payment_reference": "CASH-2026-001", "notes": "Collected ₹249 cash"},
        headers=auth_headers,
    )
    assert renew_res.status_code == 200
    assert renew_res.json()["data"]["subscription"]["status"] == "active"

    # 6. QR URL remains identical and direct redirect resumes immediately
    qr_res_3 = await async_client.get("/api/v1/admin/qr", headers=auth_headers)
    assert qr_res_3.status_code == 200
    assert qr_res_3.json()["data"]["destination_url"] == initial_url
    assert qr_res_3.json()["data"]["slug"] == initial_slug

    resolve_active = await async_client.get(f"/api/v1/public/qr/resolve?slug={initial_slug}")
    assert resolve_active.status_code == 200
    assert resolve_active.json()["data"]["subscription_status"] == "active"
    assert resolve_active.json()["data"]["redirect_url"] == "https://g.page/r/test-review"


# ==============================================================================
# 3. Server-Side Customer API Expiry Enforcement
# ==============================================================================

@pytest.mark.asyncio
async def test_customer_api_blocked_when_subscription_expired(async_client, mock_db):
    """Customer endpoints strictly reject access when subscription is expired."""
    past = datetime.now(timezone.utc) - timedelta(days=2)
    await mock_db[COLLECTION_SUBSCRIPTION_RECORDS].delete_many({})
    await mock_db[COLLECTION_SUBSCRIPTION_RECORDS].insert_one({
        "plan_id": settings.SUBSCRIPTION_PLAN_ID,
        "plan_name": settings.SUBSCRIPTION_PLAN_NAME,
        "status": "expired",
        "amount_paise": settings.SUBSCRIPTION_AMOUNT_PAISE,
        "currency": settings.PAYMENT_CURRENCY,
        "billing_interval": "monthly",
        "expires_at": past,
        "created_at": past,
        "updated_at": past,
    })

    res = await async_client.get("/api/v1/public/restaurant")
    assert res.status_code == 200
    assert res.json()["data"]["subscription_status"] == "expired"

    fb_res = await async_client.post(
        "/api/v1/public/feedback",
        json={
            "session_id": "test-session-expired",
            "food_rating": 5,
            "service_rating": 5,
            "ambience_rating": 5,
            "overall_experience": "positive",
        },
    )
    assert fb_res.status_code == 403
    assert "SUBSCRIPTION_EXPIRED" in fb_res.json()["detail"]

    click_res = await async_client.post(
        "/api/v1/public/review-click",
        json={"session_id": "test-session-expired"},
    )
    assert click_res.status_code == 403
    assert "SUBSCRIPTION_EXPIRED" in click_res.json()["detail"]

    prompt_res = await async_client.get("/api/v1/public/prompts")
    assert prompt_res.status_code == 403
    assert "SUBSCRIPTION_EXPIRED" in prompt_res.json()["detail"]


# ==============================================================================
# 4. Manual Activation, Extension, Renewal & Deactivation Workflows
# ==============================================================================

@pytest.mark.asyncio
async def test_admin_can_access_and_renew_when_subscription_is_expired(async_client, auth_headers, mock_db):
    """Admins remain able to inspect and manually renew an expired subscription."""
    past = datetime.now(timezone.utc) - timedelta(days=1)
    await mock_db[COLLECTION_SUBSCRIPTION_RECORDS].delete_many({})
    await mock_db[COLLECTION_SUBSCRIPTION_RECORDS].insert_one({
        "plan_id": settings.SUBSCRIPTION_PLAN_ID,
        "plan_name": settings.SUBSCRIPTION_PLAN_NAME,
        "status": "expired",
        "amount_paise": settings.SUBSCRIPTION_AMOUNT_PAISE,
        "currency": settings.PAYMENT_CURRENCY,
        "billing_interval": "monthly",
        "expires_at": past,
        "created_at": past,
        "updated_at": past,
    })

    sub_res = await async_client.get("/api/v1/admin/subscription", headers=auth_headers)
    assert sub_res.status_code == 200
    sub_data = sub_res.json()["data"]
    assert sub_data["status"] == "expired"
    assert sub_data["is_expired"] is True
    assert sub_data["amount_paise"] == 24900
    assert sub_data["amount_display"] == "₹249"

    renew_res = await async_client.post(
        "/api/v1/admin/subscription/extend",
        json={"months": 1, "payment_reference": "UPI-REF-9988", "notes": "Verified UPI payment"},
        headers=auth_headers,
    )
    assert renew_res.status_code == 200
    assert renew_res.json()["data"]["subscription"]["status"] == "active"
    assert renew_res.json()["data"]["subscription"]["action"] == "renewed"
    assert await subscription_service.get_current_status(mock_db) == "active"


@pytest.mark.asyncio
async def test_manual_activate_custom_dates_and_audit_history(async_client, auth_headers, mock_db):
    """Admin can activate with explicit start/expiry dates and verify audit metadata."""
    start = datetime.now(timezone.utc) - timedelta(hours=1)
    expiry = datetime.now(timezone.utc) + timedelta(days=45)

    res = await async_client.post(
        "/api/v1/admin/subscription/activate",
        json={
            "started_at": start.isoformat(),
            "expires_at": expiry.isoformat(),
            "payment_reference": "RCPT-42",
            "notes": "Manual offline payment verified",
        },
        headers=auth_headers,
    )
    assert res.status_code == 200
    sub = res.json()["data"]["subscription"]
    assert sub["status"] == "active"
    assert sub["action"] == "activated"
    assert sub["payment_reference"] == "RCPT-42"
    assert sub["updated_by"] == "aslam"

    hist_res = await async_client.get("/api/v1/admin/subscription/history", headers=auth_headers)
    assert hist_res.status_code == 200
    hist = hist_res.json()["data"]
    assert hist["total"] >= 1
    assert hist["records"][0]["action"] == "activated"
    assert hist["records"][0]["payment_reference"] == "RCPT-42"
    assert hist["records"][0]["notes"] == "Manual offline payment verified"
    assert hist["records"][0]["updated_by"] == "aslam"


@pytest.mark.asyncio
async def test_early_renewal_extends_from_existing_expiry(async_client, auth_headers, mock_db):
    """Extending an active subscription adds calendar months to existing expires_at."""
    now = datetime.now(timezone.utc)
    existing_expiry = now + timedelta(days=15)
    await mock_db[COLLECTION_SUBSCRIPTION_RECORDS].delete_many({})
    await mock_db[COLLECTION_SUBSCRIPTION_RECORDS].insert_one({
        "plan_id": settings.SUBSCRIPTION_PLAN_ID,
        "plan_name": settings.SUBSCRIPTION_PLAN_NAME,
        "status": "active",
        "amount_paise": settings.SUBSCRIPTION_AMOUNT_PAISE,
        "currency": settings.PAYMENT_CURRENCY,
        "billing_interval": "monthly",
        "started_at": now - timedelta(days=15),
        "current_period_start": now - timedelta(days=15),
        "current_period_end": existing_expiry,
        "expires_at": existing_expiry,
        "created_at": now - timedelta(days=15),
        "updated_at": now,
    })

    res = await async_client.post(
        "/api/v1/admin/subscription/extend",
        json={"months": 1},
        headers=auth_headers,
    )
    assert res.status_code == 200
    new_expiry_str = res.json()["data"]["subscription"]["expires_at"]
    new_expiry = datetime.fromisoformat(new_expiry_str.replace("Z", "+00:00"))
    expected_expiry = add_calendar_month(existing_expiry)
    assert abs((new_expiry - expected_expiry).total_seconds()) < 5
    assert res.json()["data"]["subscription"]["action"] == "extended"


@pytest.mark.asyncio
@pytest.mark.parametrize("target_status", ["inactive", "cancelled"])
async def test_manual_deactivate_and_cancel_block_qr_redirect(async_client, auth_headers, target_status):
    """Deactivating or cancelling immediately blocks customer QR resolution."""
    res = await async_client.post(
        "/api/v1/admin/subscription/deactivate",
        json={"status": target_status, "notes": f"Paused ({target_status})"},
        headers=auth_headers,
    )
    assert res.status_code == 200
    assert res.json()["data"]["subscription"]["status"] == target_status

    qr_resolve = await async_client.get("/api/v1/public/qr/resolve?slug=paradise-test-restaurant")
    assert qr_resolve.status_code == 200
    assert qr_resolve.json()["data"]["subscription_status"] == target_status
    assert qr_resolve.json()["data"]["redirect_url"] is None


@pytest.mark.asyncio
async def test_manual_update_rejects_invalid_dates(async_client, auth_headers):
    """Invalid date ranges and past expiry dates for active status must be rejected."""
    now = datetime.now(timezone.utc)
    # Expiry before start
    res1 = await async_client.post(
        "/api/v1/admin/subscription/activate",
        json={
            "started_at": (now + timedelta(days=10)).isoformat(),
            "expires_at": (now + timedelta(days=5)).isoformat(),
        },
        headers=auth_headers,
    )
    assert res1.status_code == 400

    # Active status with past expiry
    res2 = await async_client.put(
        "/api/v1/admin/subscription",
        json={
            "status": "active",
            "expires_at": (now - timedelta(days=1)).isoformat(),
        },
        headers=auth_headers,
    )
    assert res2.status_code == 400


# ==============================================================================
# 5. Authorization & Security Tests
# ==============================================================================

@pytest.mark.asyncio
async def test_unauthorized_manual_subscription_requests_rejected(async_client):
    """All manual subscription endpoints must reject anonymous/unauthenticated callers."""
    assert (await async_client.get("/api/v1/admin/subscription")).status_code == 401
    assert (await async_client.get("/api/v1/admin/subscription/history")).status_code == 401
    assert (await async_client.post("/api/v1/admin/subscription/activate", json={"months": 1})).status_code == 401
    assert (await async_client.post("/api/v1/admin/subscription/extend", json={"months": 1})).status_code == 401
    assert (
        await async_client.post("/api/v1/admin/subscription/deactivate", json={"status": "inactive"})
    ).status_code == 401
    assert (
        await async_client.put("/api/v1/admin/subscription", json={"status": "active"})
    ).status_code == 401


@pytest.mark.asyncio
async def test_manual_mutations_fail_closed_when_db_unavailable():
    """Manual subscription updates must return HTTP 503 if MongoDB is unavailable."""
    from fastapi import HTTPException
    from app.schemas.subscription import ManualSubscriptionActivateRequest

    with pytest.raises(HTTPException) as exc_info:
        await subscription_service.activate_manual(
            db=None,
            payload=ManualSubscriptionActivateRequest(months=1),
            admin_username="aslam",
        )
    assert exc_info.value.status_code == 503
