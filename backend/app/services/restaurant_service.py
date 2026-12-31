"""
Restaurant Settings Service
Manages restaurant branding, configuration, and environment-driven defaults.
Reusable across independent single-tenant deployments with zero restaurant hardcoding.
"""

from datetime import datetime, timezone
from typing import Optional
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.core.config import settings
from app.core.logging import logger
from app.core.validators import is_localhost_url, normalize_qr_base_url, validate_google_review_url
from app.db.collections import COLLECTION_RESTAURANT_SETTINGS
from app.models.restaurant import RestaurantSettingsInDB
from app.schemas.restaurant import RestaurantUpdateRequest


class RestaurantService:
    @staticmethod
    def get_fallback_settings() -> RestaurantSettingsInDB:
        """Construct settings object from environment variables."""
        slug = settings.RESTAURANT_SLUG or "unconfigured"
        name = settings.RESTAURANT_NAME or "Restaurant"
        qr_base = normalize_qr_base_url(settings.RESTAURANT_QR_BASE_URL) if settings.RESTAURANT_QR_BASE_URL else ""
        qr_url = f"{qr_base}/{slug}" if qr_base and settings.RESTAURANT_SLUG else ""

        return RestaurantSettingsInDB(
            name=name,
            slug=slug,
            description=settings.RESTAURANT_DESCRIPTION,
            logo_url=settings.RESTAURANT_LOGO_URL,
            primary_color=settings.RESTAURANT_PRIMARY_COLOR,
            secondary_color=settings.RESTAURANT_SECONDARY_COLOR,
            google_review_url=settings.RESTAURANT_GOOGLE_REVIEW_URL,
            qr_destination_url=qr_url,
            contact_phone=settings.RESTAURANT_CONTACT_PHONE,
            contact_email=settings.RESTAURANT_CONTACT_EMAIL,
            address=settings.RESTAURANT_ADDRESS,
            is_active=True,
        )

    @classmethod
    async def ensure_initial_settings(cls, db: Optional[AsyncIOMotorDatabase]) -> RestaurantSettingsInDB:
        """Seed initial configuration in database if missing; never hardcode or delete client data."""
        if db is None:
            return cls.get_fallback_settings()

        # Check if a matching slug record already exists
        existing = None
        if settings.RESTAURANT_SLUG:
            existing = await db[COLLECTION_RESTAURANT_SETTINGS].find_one({"slug": settings.RESTAURANT_SLUG})

        if not existing:
            # Check if DB already has another restaurant record (single-tenant mismatch guard)
            other = await db[COLLECTION_RESTAURANT_SETTINGS].find_one({"is_active": True})
            if other:
                if settings.RESTAURANT_SLUG and other.get("slug") != settings.RESTAURANT_SLUG:
                    logger.warning(
                        f"Database already contains restaurant slug '{other.get('slug')}', "
                        f"which differs from configured RESTAURANT_SLUG '{settings.RESTAURANT_SLUG}'. "
                        f"Refusing to overwrite or delete existing data. Verify MONGODB_DB_NAME isolation."
                    )
                existing = other

        if existing:
            # Upgrade localhost QR URL automatically when a real production RESTAURANT_QR_BASE_URL is configured
            current_qr = existing.get("qr_destination_url", "")
            env_qr_base = (
                normalize_qr_base_url(settings.RESTAURANT_QR_BASE_URL)
                if settings.RESTAURANT_QR_BASE_URL
                else ""
            )
            if env_qr_base and is_localhost_url(current_qr) and not is_localhost_url(env_qr_base):
                upgraded_qr = f"{env_qr_base}/{existing['slug']}"
                await db[COLLECTION_RESTAURANT_SETTINGS].update_one(
                    {"_id": existing["_id"]},
                    {"$set": {"qr_destination_url": upgraded_qr, "updated_at": datetime.now(timezone.utc)}},
                )
                existing["qr_destination_url"] = upgraded_qr
                logger.info(f"Upgraded localhost QR URL to configured production URL: {upgraded_qr}")

            existing["_id"] = str(existing["_id"])
            return RestaurantSettingsInDB(**existing)

        # Seed new installation settings strictly from environment configuration
        fallback = cls.get_fallback_settings()
        if fallback.slug == "unconfigured":
            logger.warning(
                "RESTAURANT_SLUG is not configured; returning unpersisted fallback settings until env vars are set."
            )
            return fallback

        doc = fallback.model_dump(by_alias=False, exclude={"id"})
        result = await db[COLLECTION_RESTAURANT_SETTINGS].insert_one(doc)
        logger.info(f"Initialized restaurant settings for '{fallback.name}' ({fallback.slug}) with ID {result.inserted_id}")
        doc["_id"] = str(result.inserted_id)
        return RestaurantSettingsInDB(**doc)

    @classmethod
    async def get_settings(cls, db: Optional[AsyncIOMotorDatabase]) -> RestaurantSettingsInDB:
        """Fetch current restaurant settings."""
        if db is None:
            return cls.get_fallback_settings()

        doc = None
        if settings.RESTAURANT_SLUG:
            doc = await db[COLLECTION_RESTAURANT_SETTINGS].find_one(
                {"slug": settings.RESTAURANT_SLUG, "is_active": True}
            )
        if not doc:
            doc = await db[COLLECTION_RESTAURANT_SETTINGS].find_one({"is_active": True})
        if not doc:
            return await cls.ensure_initial_settings(db)

        doc["_id"] = str(doc["_id"])
        return RestaurantSettingsInDB(**doc)

    @classmethod
    async def update_settings(
        cls,
        db: Optional[AsyncIOMotorDatabase],
        update_data: RestaurantUpdateRequest,
    ) -> RestaurantSettingsInDB:
        """Update existing restaurant settings with validated fields."""
        current = await cls.get_settings(db)
        if db is None:
            return current

        update_dict = {
            k: v for k, v in update_data.model_dump(exclude_unset=True).items() if v is not None
        }
        if not update_dict:
            return current

        if "google_review_url" in update_dict and update_dict["google_review_url"]:
            update_dict["google_review_url"] = validate_google_review_url(
                update_dict["google_review_url"], allow_empty=False
            )

        update_dict["updated_at"] = datetime.now(timezone.utc)
        await db[COLLECTION_RESTAURANT_SETTINGS].update_one(
            {"slug": current.slug},
            {"$set": update_dict},
        )
        logger.info(f"Updated restaurant settings for '{current.slug}': {list(update_dict.keys())}")
        return await cls.get_settings(db)


restaurant_service = RestaurantService()
