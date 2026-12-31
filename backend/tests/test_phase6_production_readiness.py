"""
Production Readiness & Security Audit Test Suite
Verifies:
1. Removed Razorpay & webhook routes return 404 (no dead payment endpoints remain)
2. Cookie-based dual authentication (HttpOnly cookie set on login, accepted on /auth/me, cleared on /auth/logout)
3. Production configuration security invariants (weak SECRET_KEY rejection, inactive default subscription)
4. Route-specific rate limiter classification (no legacy payment/webhook buckets)
5. Fail-closed subscription status when database is unavailable in production
"""

import pytest
from pydantic import ValidationError

from app.core.config import Settings, settings
from app.middleware.rate_limiter import RateLimiterMiddleware
from app.services.subscription_service import subscription_service


# ==============================================================================
# 1. Removed Payment Gateway Endpoints Verification
# ==============================================================================

@pytest.mark.asyncio
async def test_legacy_razorpay_and_webhook_endpoints_removed(async_client, auth_headers):
    """Confirm Razorpay order, verification, payment history, and webhook endpoints no longer exist."""
    assert (
        await async_client.post("/api/v1/webhook/razorpay", json={"event": "payment.captured"})
    ).status_code == 404
    assert (
        await async_client.post("/api/v1/admin/subscription/create-order", headers=auth_headers)
    ).status_code == 404
    assert (
        await async_client.post(
            "/api/v1/admin/subscription/verify-payment",
            json={
                "razorpay_order_id": "order_removed",
                "razorpay_payment_id": "pay_removed",
                "razorpay_signature": "sig_removed",
            },
            headers=auth_headers,
        )
    ).status_code == 404
    assert (
        await async_client.get("/api/v1/admin/subscription/payments", headers=auth_headers)
    ).status_code == 404


# ==============================================================================
# 2. Dual Authentication (Cookie + Bearer Header) & Logout Tests
# ==============================================================================

@pytest.mark.asyncio
async def test_cookie_authentication_and_logout(async_client):
    """
    Verify complete cookie session lifecycle:
    1. POST /auth/login returns access token AND sets admin_access_token HttpOnly cookie.
    2. GET /auth/me succeeds with ONLY the cookie (no Authorization header).
    3. POST /auth/logout clears the admin_access_token cookie.
    4. Subsequent GET /auth/me fails with HTTP 401.
    """
    login_res = await async_client.post(
        "/api/v1/auth/login",
        json={"username": "aslam", "password": "aslam0077"},
    )
    assert login_res.status_code == 200
    assert "admin_access_token" in login_res.cookies
    cookie_token = login_res.cookies["admin_access_token"]
    assert len(cookie_token) > 20

    me_res = await async_client.get(
        "/api/v1/auth/me",
        cookies={"admin_access_token": cookie_token},
    )
    assert me_res.status_code == 200
    assert me_res.json()["data"]["username"] == "aslam"

    logout_res = await async_client.post(
        "/api/v1/auth/logout",
        cookies={"admin_access_token": cookie_token},
    )
    assert logout_res.status_code == 200
    assert logout_res.json()["data"]["authenticated"] is False

    unauth_res = await async_client.get("/api/v1/auth/me")
    assert unauth_res.status_code == 401


# ==============================================================================
# 3. Production Configuration Security Invariants
# ==============================================================================

def test_production_rejects_weak_or_default_secret_key():
    """Production mode must reject default or short SECRET_KEY."""
    with pytest.raises(ValidationError):
        Settings(
            ENVIRONMENT="production",
            SECRET_KEY="insecure-default-secret-key-change-in-production-min-32-chars-long",
        )

    with pytest.raises(ValidationError):
        Settings(
            ENVIRONMENT="production",
            SECRET_KEY="short-key",
        )


def test_production_enforces_inactive_default_subscription():
    """
    Commercial installation invariant:
    In production, SUBSCRIPTION_STATUS_DEFAULT is forced to 'inactive'
    unless explicitly configured with ALLOW_COMPLIMENTARY_TRIAL=True.
    """
    prod_settings = Settings(
        ENVIRONMENT="production",
        SECRET_KEY="production-secure-random-key-with-over-32-characters-minimum!",
        SUBSCRIPTION_STATUS_DEFAULT="active",
        ALLOW_COMPLIMENTARY_TRIAL=False,
    )
    assert prod_settings.SUBSCRIPTION_STATUS_DEFAULT == "inactive"
    assert prod_settings.SUBSCRIPTION_REQUIRED is True

    trial_settings = Settings(
        ENVIRONMENT="production",
        SECRET_KEY="production-secure-random-key-with-over-32-characters-minimum!",
        SUBSCRIPTION_STATUS_DEFAULT="active",
        ALLOW_COMPLIMENTARY_TRIAL=True,
    )
    assert trial_settings.SUBSCRIPTION_STATUS_DEFAULT == "active"


@pytest.mark.asyncio
async def test_production_subscription_status_fails_closed_when_db_none(monkeypatch):
    """Production mode with unavailable database must never allow active QR access."""
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "SUBSCRIPTION_REQUIRED", True)
    monkeypatch.setattr(settings, "SUBSCRIPTION_STATUS_DEFAULT", "active")
    assert await subscription_service.get_current_status(db=None) == "inactive"


# ==============================================================================
# 4. Route Rate Limiter Bucket Categorization Tests
# ==============================================================================

def test_rate_limiter_categories_and_limits():
    """Verify rate limiter initializes manual subscription bucket and no legacy gateway buckets."""
    middleware = RateLimiterMiddleware(app=None)
    assert "subscription" in middleware.request_history
    assert "scan" in middleware.request_history
    assert "auth" in middleware.request_history
    assert "feedback" in middleware.request_history
    assert "default" in middleware.request_history
    assert "payment" not in middleware.request_history
    assert "webhook" not in middleware.request_history
