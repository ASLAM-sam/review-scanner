"""
Direct QR-to-Google-Review Resolve, URL Validation & Production Safety Tests
"""

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock
import pytest

from app.core.config import settings
from app.db.collections import (
    COLLECTION_QR_SCANS,
    COLLECTION_RESTAURANT_SETTINGS,
    COLLECTION_REVIEW_LINK_CLICKS,
    COLLECTION_SUBSCRIPTION_RECORDS,
)
from app.services.analytics_service import analytics_service
from app.services.subscription_service import subscription_service


@pytest.mark.asyncio
async def test_qr_resolve_active_logs_scan_and_redirect(async_client, mock_db):
    """Active restaurant with valid direct review URL logs 1 unique scan + 1 review redirect."""
    res = await async_client.get(
        "/api/v1/public/qr/resolve?slug=paradise-test-restaurant",
        headers={
            "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)",
            "X-Forwarded-For": "203.0.113.10",
        },
    )
    assert res.status_code == 200
    data = res.json()["data"]
    assert data["subscription_status"] == "active"
    assert data["redirect_url"] == "https://g.page/r/test-review"
    assert data["review_url_status"] == "ready"
    assert data["tracked"] is True

    assert await mock_db[COLLECTION_QR_SCANS].count_documents({"is_unique": True, "is_bot": False}) == 1
    assert await mock_db[COLLECTION_REVIEW_LINK_CLICKS].count_documents({}) == 1


@pytest.mark.asyncio
async def test_qr_resolve_invalid_slug_returns_404(async_client):
    res = await async_client.get("/api/v1/public/qr/resolve?slug=wrong-restaurant")
    assert res.status_code == 404


@pytest.mark.asyncio
@pytest.mark.parametrize("sub_status", ["expired", "inactive", "pending", "cancelled", "payment_failed"])
async def test_qr_resolve_blocks_non_active_subscriptions(async_client, mock_db, sub_status):
    """Non-active subscription must NEVER leak google_review_url or record a review redirect."""
    future = datetime.now(timezone.utc) + timedelta(days=10)
    await mock_db[COLLECTION_SUBSCRIPTION_RECORDS].delete_many({})
    await mock_db[COLLECTION_SUBSCRIPTION_RECORDS].insert_one({
        "plan_id": settings.SUBSCRIPTION_PLAN_ID,
        "plan_name": settings.SUBSCRIPTION_PLAN_NAME,
        "status": sub_status,
        "amount_paise": settings.SUBSCRIPTION_AMOUNT_PAISE,
        "currency": settings.PAYMENT_CURRENCY,
        "billing_interval": "monthly",
        "expires_at": future if sub_status != "expired" else datetime.now(timezone.utc) - timedelta(days=1),
        "created_at": datetime.now(timezone.utc),
        "updated_at": datetime.now(timezone.utc),
    })

    res = await async_client.get("/api/v1/public/qr/resolve?slug=paradise-test-restaurant")
    assert res.status_code == 200
    data = res.json()["data"]
    assert data["subscription_status"] == sub_status
    assert data["redirect_url"] is None
    assert data["review_url_status"] == "blocked_subscription"
    assert await mock_db[COLLECTION_REVIEW_LINK_CLICKS].count_documents({}) == 0


@pytest.mark.asyncio
async def test_qr_resolve_pending_review_url(async_client, mock_db):
    """Empty review URL reports 'pending' and does not log a redirect click."""
    await mock_db[COLLECTION_RESTAURANT_SETTINGS].update_one(
        {"slug": "paradise-test-restaurant"},
        {"$set": {"google_review_url": ""}},
    )
    res = await async_client.get("/api/v1/public/qr/resolve?slug=paradise-test-restaurant")
    assert res.status_code == 200
    data = res.json()["data"]
    assert data["redirect_url"] is None
    assert data["review_url_status"] == "pending"
    assert await mock_db[COLLECTION_REVIEW_LINK_CLICKS].count_documents({}) == 0


@pytest.mark.asyncio
async def test_qr_resolve_invalid_db_url_blocked(async_client, mock_db):
    """Pre-existing unsafe URL in DB must never be returned as redirect_url."""
    await mock_db[COLLECTION_RESTAURANT_SETTINGS].update_one(
        {"slug": "paradise-test-restaurant"},
        {"$set": {"google_review_url": "javascript:alert(1)"}},
    )
    res = await async_client.get("/api/v1/public/qr/resolve?slug=paradise-test-restaurant")
    assert res.status_code == 200
    data = res.json()["data"]
    assert data["redirect_url"] is None
    assert data["review_url_status"] == "invalid"
    assert await mock_db[COLLECTION_REVIEW_LINK_CLICKS].count_documents({}) == 0


@pytest.mark.asyncio
async def test_qr_resolve_bot_and_repeat_ip_dedup_and_head_skip(async_client, mock_db):
    """Bots, 5-min repeat IPs, and track=false (HEAD) must not inflate unique metrics."""
    # 1. track=false -> zero DB writes
    head_res = await async_client.get("/api/v1/public/qr/resolve?slug=paradise-test-restaurant&track=false")
    assert head_res.status_code == 200
    assert await mock_db[COLLECTION_QR_SCANS].count_documents({}) == 0
    assert await mock_db[COLLECTION_REVIEW_LINK_CLICKS].count_documents({}) == 0

    # 2. Bot UA -> is_bot=True, is_unique=False, zero review clicks
    bot_res = await async_client.get(
        "/api/v1/public/qr/resolve?slug=paradise-test-restaurant",
        headers={"User-Agent": "WhatsApp/2.23.0 A", "X-Forwarded-For": "203.0.113.50"},
    )
    assert bot_res.status_code == 200
    assert await mock_db[COLLECTION_QR_SCANS].count_documents({"is_bot": True, "is_unique": False}) == 1
    assert await mock_db[COLLECTION_REVIEW_LINK_CLICKS].count_documents({}) == 0

    # 3. Real customer visit #1 -> unique scan + 1 redirect click
    await async_client.get(
        "/api/v1/public/qr/resolve?slug=paradise-test-restaurant",
        headers={"User-Agent": "Mozilla/5.0 Android", "X-Forwarded-For": "203.0.113.77"},
    )
    # 4. Repeat visit #2 from same IP within 5 mins -> non-unique scan, no extra redirect click
    await async_client.get(
        "/api/v1/public/qr/resolve?slug=paradise-test-restaurant",
        headers={"User-Agent": "Mozilla/5.0 Android", "X-Forwarded-For": "203.0.113.77"},
    )
    assert await mock_db[COLLECTION_QR_SCANS].count_documents({"is_unique": True, "is_bot": False}) == 1
    assert await mock_db[COLLECTION_QR_SCANS].count_documents({"is_unique": False, "is_bot": False}) == 1
    assert await mock_db[COLLECTION_REVIEW_LINK_CLICKS].count_documents({}) == 1

    # 5. Monthly analytics matches summary.total_scans (duplicate refresh excluded from both)
    dash = await analytics_service.get_dashboard_analytics(mock_db)
    assert dash.summary.total_scans == 1
    assert sum(m.scans for m in dash.monthly_activity.months) == 1
    assert dash.summary.total_review_link_clicks == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "bad_url",
    [
        "javascript:alert(1)",
        "http://g.page/r/abc123/review",
        "https://evil.example.com/review",
        "https://g.page.evil.com/r/abc123/review",
        "https://google.com.attacker.com/maps",
        "https://g.page/r/replace-with-code/review",
        "https://search.google.com/local/writereview",  # missing placeid
    ],
)
async def test_admin_settings_rejects_unsafe_google_review_urls(async_client, auth_headers, bad_url):
    res = await async_client.put(
        "/api/v1/admin/restaurant",
        json={"google_review_url": bad_url},
        headers=auth_headers,
    )
    assert res.status_code == 422


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "good_url",
    [
        "https://g.page/r/CbXxYzValidCode/review",
        "https://search.google.com/local/writereview?placeid=ChIJTestPlaceId123",
        "https://maps.app.goo.gl/AbCdEf123456",
        "https://www.google.co.in/maps/place/Test+Restaurant",
    ],
)
async def test_admin_settings_accepts_valid_google_review_urls(async_client, auth_headers, good_url):
    res = await async_client.put(
        "/api/v1/admin/restaurant",
        json={"google_review_url": good_url},
        headers=auth_headers,
    )
    assert res.status_code == 200
    assert res.json()["data"]["google_review_url"] == good_url


@pytest.mark.asyncio
async def test_subscription_status_fails_closed_on_db_error(monkeypatch):
    """DB failures must never silently return 'active'."""
    monkeypatch.setattr(settings, "SUBSCRIPTION_REQUIRED", True)
    monkeypatch.setattr(
        subscription_service,
        "get_latest_subscription",
        AsyncMock(side_effect=RuntimeError("MongoDB timeout")),
    )
    status_str = await subscription_service.get_current_status(db=object())
    assert status_str == "inactive"


@pytest.mark.asyncio
async def test_admin_restaurant_reports_real_subscription_status(async_client, auth_headers, mock_db):
    """Admin restaurant GET must report real expired status rather than defaulting to 'active'."""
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
    res = await async_client.get("/api/v1/admin/restaurant", headers=auth_headers)
    assert res.status_code == 200
    assert res.json()["data"]["subscription_status"] == "expired"
