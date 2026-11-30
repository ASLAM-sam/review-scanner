"""
White-Label Environment Onboarding Tests
Verifies that deploying a new restaurant solely via environment variables properly
isolates admin users, upgrades localhost QR URLs, and enforces production webhook secrets.
"""

import pytest
from mongomock_motor import AsyncMongoMockClient

from app.core.config import settings
from app.db.collections import COLLECTION_ADMIN_USERS, COLLECTION_RESTAURANT_SETTINGS
from app.db.mongodb import init_db_indexes
from app.models.restaurant import RestaurantSettingsInDB
from app.services.auth_service import AuthService
from app.services.payment_adapter import PaymentAdapter
from app.services.restaurant_service import RestaurantService


@pytest.mark.asyncio
async def test_custom_env_admin_isolation(monkeypatch):
    """Verify ensure_initial_admin seeds ONLY the configured restaurant admin username(s)."""
    client = AsyncMongoMockClient()
    db = client["test_custom_client_db"]
    await init_db_indexes(db)

    monkeypatch.setattr(settings, "INITIAL_ADMIN_USERNAME", "jayas_admin")
    monkeypatch.setattr(settings, "INITIAL_ADMIN_PASSWORD", "JayaSecret#2026")
    monkeypatch.setattr(settings, "RESTAURANT_NAME", "Jaya's Kitchen")

    seeded = await AuthService.ensure_initial_admin(db)
    assert seeded is not None
    assert seeded.username == "jayas_admin"

    # Must NOT seed hardcoded dev usernames like 'aslam' or 'admin'
    assert await AuthService.get_by_username(db, "aslam") is None
    assert await AuthService.get_by_username(db, "admin") is None

    # Configured username authenticates with configured password
    authed = await AuthService.authenticate(db, "jayas_admin", "JayaSecret#2026")
    assert authed is not None
    assert authed.username == "jayas_admin"

    total_admins = await db[COLLECTION_ADMIN_USERS].count_documents({})
    assert total_admins == 1


@pytest.mark.asyncio
async def test_qr_url_auto_upgrades_from_localhost_to_production(monkeypatch):
    """Verify localhost qr_destination_url upgrades automatically when production RESTAURANT_QR_BASE_URL is set."""
    client = AsyncMongoMockClient()
    db = client["test_qr_upgrade_db"]
    await init_db_indexes(db)

    # Simulate first boot before frontend URL was added
    initial = RestaurantSettingsInDB(
        name="Jaya's Kitchen",
        slug="jayas-kitchen",
        google_review_url="https://g.page/r/jayas/review",
        qr_destination_url="http://localhost:3000/r/jayas-kitchen",
        is_active=True,
    )
    await db[COLLECTION_RESTAURANT_SETTINGS].insert_one(initial.model_dump(by_alias=False, exclude={"id"}))

    # Simulate redeploy after adding production frontend URL to backend env vars
    monkeypatch.setattr(settings, "RESTAURANT_SLUG", "jayas-kitchen")
    monkeypatch.setattr(settings, "RESTAURANT_QR_BASE_URL", "https://jayas-kitchen.vercel.app/r")

    updated = await RestaurantService.ensure_initial_settings(db)
    assert updated.qr_destination_url == "https://jayas-kitchen.vercel.app/r/jayas-kitchen"


def test_webhook_rejects_empty_secret_in_production(monkeypatch):
    """Verify production mode never falls back to test webhook secrets."""
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "RAZORPAY_WEBHOOK_SECRET", "")

    mock_sig = PaymentAdapter.generate_test_webhook_signature(b'{"event":"payment.refunded"}')
    assert PaymentAdapter.verify_webhook_signature(b'{"event":"payment.refunded"}', mock_sig) is False


@pytest.mark.asyncio
async def test_legacy_paradise_demo_purged_and_jayas_kitchen_seeded(monkeypatch):
    """Verify legacy demo paradise-restaurant record is removed and Jaya's Kitchen seeds cleanly."""
    client = AsyncMongoMockClient()
    db = client["test_jayas_clean_db"]
    await init_db_indexes(db)

    # Seed legacy demo record first
    legacy = RestaurantSettingsInDB(
        name="Paradise Restaurant",
        slug="paradise-restaurant",
        google_review_url="https://g.page/r/old-demo",
        qr_destination_url="http://localhost:3000/r/paradise-restaurant",
        is_active=True,
    )
    await db[COLLECTION_RESTAURANT_SETTINGS].insert_one(legacy.model_dump(by_alias=False, exclude={"id"}))

    monkeypatch.setattr(settings, "RESTAURANT_NAME", "Jaya's Kitchen")
    monkeypatch.setattr(settings, "RESTAURANT_SLUG", "jayas-kitchen")
    monkeypatch.setattr(
        settings,
        "RESTAURANT_DESCRIPTION",
        "Casual restaurant serving Telugu regional dishes, biryanis, pulaos, starters, and soups",
    )
    monkeypatch.setattr(settings, "RESTAURANT_CONTACT_PHONE", "+91 96661 59311")
    monkeypatch.setattr(
        settings,
        "RESTAURANT_ADDRESS",
        "Badangpet, Nadergul, Main Road, Dawoodkhanguda, Hyderabad, Telangana 500112",
    )

    seeded = await RestaurantService.ensure_initial_settings(db)
    assert seeded.name == "Jaya's Kitchen"
    assert seeded.slug == "jayas-kitchen"
    assert seeded.contact_phone == "+91 96661 59311"
    assert await db[COLLECTION_RESTAURANT_SETTINGS].find_one({"slug": "paradise-restaurant"}) is None


@pytest.mark.asyncio
async def test_serverless_health_then_auth_seeding_order(monkeypatch):
    """Verify cold-start /health followed by get_db() still guarantees admin & restaurant seeding."""
    from app.api.deps import ensure_db_ready
    from app.db.mongodb import close_mongo_connection, db_client

    await close_mongo_connection()
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setattr(settings, "ENVIRONMENT", "test")
    monkeypatch.setattr(settings, "MONGODB_URI", "mongodb://localhost:27017")
    monkeypatch.setattr(settings, "INITIAL_ADMIN_USERNAME", "aslam")
    monkeypatch.setattr(settings, "INITIAL_ADMIN_PASSWORD", "aslam0077")

    # Ensure cold start connects + seeds atomically without waiting 15s on localhost
    db = await ensure_db_ready()
    assert db is not None
    assert db_client.seeded is True
    assert await AuthService.authenticate(db, "aslam", "aslam0077") is not None

    await close_mongo_connection()


