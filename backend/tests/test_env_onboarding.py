"""
Reusable White-Label Environment Onboarding Tests
Verifies that any restaurant can be deployed solely via environment variables
with isolated databases, seed-once admin credentials, production config checks,
and localhost QR URL auto-upgrades.
"""

import pytest
from mongomock_motor import AsyncMongoMockClient

from app.core.config import Settings, settings
from app.core.security import get_password_hash
from app.db.collections import COLLECTION_ADMIN_USERS, COLLECTION_RESTAURANT_SETTINGS
from app.db.mongodb import init_db_indexes
from app.models.restaurant import RestaurantSettingsInDB
from app.services.auth_service import AuthService
from app.services.restaurant_service import RestaurantService


@pytest.mark.asyncio
async def test_custom_env_admin_isolation(monkeypatch):
    """Verify ensure_initial_admin seeds ONLY the configured restaurant admin username(s)."""
    client = AsyncMongoMockClient()
    db = client["test_custom_client_db"]
    await init_db_indexes(db)

    monkeypatch.setattr(settings, "INITIAL_ADMIN_USERNAME", "jayas_admin")
    monkeypatch.setattr(settings, "INITIAL_ADMIN_PASSWORD", "JayaSecret#2026")
    monkeypatch.setattr(settings, "RESTAURANT_NAME", "JAYA'S KITCHEN")
    monkeypatch.setattr(settings, "FORCE_RESET_ADMIN_PASSWORD", False)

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
    assert await db[COLLECTION_ADMIN_USERS].count_documents({}) == 1


@pytest.mark.asyncio
async def test_admin_credentials_persist_across_cold_starts(monkeypatch):
    """Verify cold starts never reset rotated passwords, reactivate disabled users, or wipe extra admins."""
    client = AsyncMongoMockClient()
    db = client["test_admin_persistence_db"]
    await init_db_indexes(db)

    monkeypatch.setattr(settings, "INITIAL_ADMIN_USERNAME", "owner")
    monkeypatch.setattr(settings, "INITIAL_ADMIN_PASSWORD", "InitialPass#2026")
    monkeypatch.setattr(settings, "FORCE_RESET_ADMIN_PASSWORD", False)

    await AuthService.ensure_initial_admin(db)

    # Simulate admin rotating password + adding a second manager + deactivating owner
    new_hash = get_password_hash("RotatedPass#9999")
    await db[COLLECTION_ADMIN_USERS].update_one(
        {"username": "owner"},
        {"$set": {"hashed_password": new_hash, "is_active": False}},
    )
    await db[COLLECTION_ADMIN_USERS].insert_one(
        {
            "username": "manager",
            "hashed_password": get_password_hash("ManagerPass#1234"),
            "full_name": "Shift Manager",
            "is_active": True,
        }
    )

    # Simulate cold start re-running ensure_initial_admin
    await AuthService.ensure_initial_admin(db)

    owner_doc = await db[COLLECTION_ADMIN_USERS].find_one({"username": "owner"})
    manager_doc = await db[COLLECTION_ADMIN_USERS].find_one({"username": "manager"})
    assert owner_doc is not None and owner_doc["is_active"] is False
    assert manager_doc is not None and manager_doc["is_active"] is True
    assert await AuthService.authenticate(db, "owner", "InitialPass#2026") is None
    assert await AuthService.authenticate(db, "manager", "ManagerPass#1234") is not None

    # Only explicit FORCE_RESET_ADMIN_PASSWORD=True resets password for configured username
    monkeypatch.setattr(settings, "FORCE_RESET_ADMIN_PASSWORD", True)
    await AuthService.ensure_initial_admin(db)
    assert await AuthService.authenticate(db, "owner", "InitialPass#2026") is not None
    # Extra admin account is STILL preserved (never deleted)
    assert await db[COLLECTION_ADMIN_USERS].count_documents({}) == 2


@pytest.mark.asyncio
async def test_two_restaurants_are_completely_isolated(monkeypatch):
    """Verify deploying Jaya's Kitchen and Food Palace with separate DBs isolates all data."""
    client = AsyncMongoMockClient()
    db_a = client["restaurant_jayas_kitchen_test"]
    db_b = client["restaurant_food_palace_test"]
    await init_db_indexes(db_a)
    await init_db_indexes(db_b)

    monkeypatch.setattr(settings, "RESTAURANT_NAME", "JAYA'S KITCHEN")
    monkeypatch.setattr(settings, "RESTAURANT_SLUG", "jayas-kitchen")
    monkeypatch.setattr(settings, "RESTAURANT_GOOGLE_REVIEW_URL", "https://g.page/r/jayas-code/review")
    monkeypatch.setattr(settings, "RESTAURANT_QR_BASE_URL", "https://reviews.jayas.example/r")
    res_a = await RestaurantService.ensure_initial_settings(db_a)

    monkeypatch.setattr(settings, "RESTAURANT_NAME", "FOOD PALACE")
    monkeypatch.setattr(settings, "RESTAURANT_SLUG", "food-palace")
    monkeypatch.setattr(settings, "RESTAURANT_GOOGLE_REVIEW_URL", "https://g.page/r/food-palace-code/review")
    monkeypatch.setattr(settings, "RESTAURANT_QR_BASE_URL", "https://reviews.foodpalace.example")
    res_b = await RestaurantService.ensure_initial_settings(db_b)

    assert res_a.slug == "jayas-kitchen"
    assert res_a.qr_destination_url == "https://reviews.jayas.example/r/jayas-kitchen"
    assert res_b.slug == "food-palace"
    # Verify /r is auto-appended when omitted in RESTAURANT_QR_BASE_URL
    assert res_b.qr_destination_url == "https://reviews.foodpalace.example/r/food-palace"
    assert res_a.google_review_url != res_b.google_review_url


@pytest.mark.asyncio
async def test_existing_db_record_is_not_deleted_on_slug_mismatch(monkeypatch):
    """Verify ensure_initial_settings never silently deletes existing restaurant records."""
    client = AsyncMongoMockClient()
    db = client["test_slug_mismatch_db"]
    await init_db_indexes(db)

    existing = RestaurantSettingsInDB(
        name="Existing Restaurant",
        slug="existing-venue",
        google_review_url="https://g.page/r/existing/review",
        qr_destination_url="https://existing.vercel.app/r/existing-venue",
        is_active=True,
    )
    await db[COLLECTION_RESTAURANT_SETTINGS].insert_one(existing.model_dump(by_alias=False, exclude={"id"}))

    monkeypatch.setattr(settings, "RESTAURANT_NAME", "Another Restaurant")
    monkeypatch.setattr(settings, "RESTAURANT_SLUG", "another-venue")

    loaded = await RestaurantService.ensure_initial_settings(db)
    assert loaded.slug == "existing-venue"
    assert await db[COLLECTION_RESTAURANT_SETTINGS].find_one({"slug": "existing-venue"}) is not None


@pytest.mark.asyncio
async def test_qr_url_auto_upgrades_from_localhost_to_production(monkeypatch):
    """Verify localhost qr_destination_url upgrades automatically when production RESTAURANT_QR_BASE_URL is set."""
    client = AsyncMongoMockClient()
    db = client["test_qr_upgrade_db"]
    await init_db_indexes(db)

    initial = RestaurantSettingsInDB(
        name="JAYA'S KITCHEN",
        slug="jayas-kitchen",
        google_review_url="https://g.page/r/jayas/review",
        qr_destination_url="http://localhost:3000/r/jayas-kitchen",
        is_active=True,
    )
    await db[COLLECTION_RESTAURANT_SETTINGS].insert_one(initial.model_dump(by_alias=False, exclude={"id"}))

    monkeypatch.setattr(settings, "RESTAURANT_SLUG", "jayas-kitchen")
    monkeypatch.setattr(settings, "RESTAURANT_QR_BASE_URL", "https://jayas-kitchen.vercel.app/r")

    updated = await RestaurantService.ensure_initial_settings(db)
    assert updated.qr_destination_url == "https://jayas-kitchen.vercel.app/r/jayas-kitchen"


def test_production_startup_config_validation():
    """Verify production config rejects unsafe/localhost/placeholder values and allows pending review URL."""
    base_kwargs = dict(
        ENVIRONMENT="production",
        DEBUG=False,
        ENABLE_DOCS=False,
        SECRET_KEY="a" * 40,
        MONGODB_URI="mongodb+srv://user:pass@cluster0.mongodb.net/?retryWrites=true&w=majority",
        MONGODB_DB_NAME="restaurant_jayas_kitchen",
        ALLOWED_ORIGINS="https://reviews.jayas.in",
        ALLOWED_ORIGIN_REGEX="",
        RESTAURANT_NAME="JAYA'S KITCHEN",
        RESTAURANT_SLUG="jayas-kitchen",
        RESTAURANT_QR_BASE_URL="https://reviews.jayas.in",
        RESTAURANT_GOOGLE_REVIEW_URL="",
    )
    # Empty Google Review URL -> allowed with PENDING warning
    cfg_pending = Settings(**base_kwargs)
    assert cfg_pending.RESTAURANT_QR_BASE_URL == "https://reviews.jayas.in/r"
    warnings = cfg_pending.validate_production_startup_config()
    assert any("PENDING" in w for w in warnings)

    # Localhost MongoDB URI -> hard fail
    with pytest.raises(ValueError):
        Settings(**{**base_kwargs, "MONGODB_URI": "mongodb://localhost:27017"}).validate_production_startup_config()

    # Localhost QR URL -> hard fail
    with pytest.raises(ValueError):
        Settings(**{**base_kwargs, "RESTAURANT_QR_BASE_URL": "http://localhost:3000/r"}).validate_production_startup_config()

    # Phishing / non-Google review URL -> hard fail
    with pytest.raises(ValueError):
        Settings(**{**base_kwargs, "RESTAURANT_GOOGLE_REVIEW_URL": "https://evil.phishing.org/review"}).validate_production_startup_config()


@pytest.mark.asyncio
async def test_serverless_health_then_auth_seeding_order(monkeypatch):
    """Verify cold-start /health followed by get_db() still guarantees admin & restaurant seeding."""
    from app.api.deps import ensure_db_ready
    from app.db.mongodb import close_mongo_connection, db_client

    await close_mongo_connection()
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setattr(settings, "ENVIRONMENT", "test")
    monkeypatch.setattr(settings, "MONGODB_URI", "mongodb://localhost:27017")
    monkeypatch.setattr(settings, "INITIAL_ADMIN_USERNAME", "client_owner")
    monkeypatch.setattr(settings, "INITIAL_ADMIN_PASSWORD", "ClientOwner#2026")
    monkeypatch.setattr(settings, "FORCE_RESET_ADMIN_PASSWORD", False)

    db = await ensure_db_ready()
    assert db is not None
    assert db_client.seeded is True
    assert await AuthService.authenticate(db, "client_owner", "ClientOwner#2026") is not None

    await close_mongo_connection()
