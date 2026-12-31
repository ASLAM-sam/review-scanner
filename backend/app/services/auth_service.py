"""
Admin Authentication Service
Manages seed-once initial admin bootstrap, credential verification, and user lookup.
Passwords and admin accounts are NEVER overwritten on serverless cold starts unless
FORCE_RESET_ADMIN_PASSWORD=True is explicitly enabled for emergency recovery.
"""

from datetime import datetime, timezone
from typing import Optional
from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.core.config import settings
from app.core.logging import logger
from app.core.security import get_password_hash, verify_password
from app.db.collections import COLLECTION_ADMIN_USERS
from app.models.user import AdminUserInDB


class AuthService:
    @classmethod
    def get_configured_usernames(cls) -> list[str]:
        """Parse comma-separated INITIAL_ADMIN_USERNAME(s) from environment configuration."""
        raw = (settings.INITIAL_ADMIN_USERNAME or "").strip()
        if not raw:
            return []
        usernames = [u.strip().lower() for u in raw.split(",") if u.strip()]
        return list(dict.fromkeys(usernames))

    @classmethod
    async def ensure_initial_admin(cls, db: Optional[AsyncIOMotorDatabase]) -> Optional[AdminUserInDB]:
        """
        Seed initial admin account(s) ONCE when admin_users collection is empty.
        Preserves existing accounts, rotated passwords, and deactivated flags across cold starts.
        Only resets passwords if FORCE_RESET_ADMIN_PASSWORD=True is explicitly configured.
        """
        if db is None:
            return None

        existing_count = await db[COLLECTION_ADMIN_USERS].count_documents({})

        # Normal path: admin(s) already exist -> do NOT overwrite passwords, reactivate, or delete accounts
        if existing_count > 0 and not settings.FORCE_RESET_ADMIN_PASSWORD:
            existing_doc = await db[COLLECTION_ADMIN_USERS].find_one({})
            if existing_doc:
                existing_doc["_id"] = str(existing_doc["_id"])
                logger.info("Admin account(s) already exist; skipping initial seed to preserve credentials.")
                if "username" in existing_doc:
                    return AdminUserInDB(**existing_doc)
            return None

        allowed_users = cls.get_configured_usernames()
        raw_password = settings.INITIAL_ADMIN_PASSWORD or ""

        if not allowed_users or not raw_password:
            if existing_count == 0 and settings.ENVIRONMENT == "production":
                raise ValueError(
                    "INITIAL_ADMIN_USERNAME and INITIAL_ADMIN_PASSWORD must be configured "
                    "to bootstrap the first admin account in production."
                )
            logger.warning(
                "INITIAL_ADMIN_USERNAME or INITIAL_ADMIN_PASSWORD is not configured; skipping admin seed."
            )
            return None

        if settings.ENVIRONMENT == "production" and len(raw_password) < 8:
            raise ValueError("INITIAL_ADMIN_PASSWORD must be at least 8 characters long in production.")

        hashed_pw = get_password_hash(raw_password)
        display_label = settings.RESTAURANT_NAME or "Restaurant"
        first_admin: Optional[AdminUserInDB] = None

        if existing_count > 0 and settings.FORCE_RESET_ADMIN_PASSWORD:
            logger.warning(
                "FORCE_RESET_ADMIN_PASSWORD=True is active! Resetting password for configured "
                "INITIAL_ADMIN_USERNAME account(s). Set FORCE_RESET_ADMIN_PASSWORD=False after recovery."
            )

        for uname in allowed_users:
            existing = await db[COLLECTION_ADMIN_USERS].find_one({"username": uname})
            if existing:
                # Only reachable when FORCE_RESET_ADMIN_PASSWORD=True
                await db[COLLECTION_ADMIN_USERS].update_one(
                    {"_id": existing["_id"]},
                    {
                        "$set": {
                            "hashed_password": hashed_pw,
                            "updated_at": datetime.now(timezone.utc),
                            "is_active": True,
                        }
                    },
                )
                existing["_id"] = str(existing["_id"])
                existing["hashed_password"] = hashed_pw
                existing["is_active"] = True
                if not first_admin:
                    first_admin = AdminUserInDB(**existing)
            else:
                admin_obj = AdminUserInDB(
                    username=uname,
                    hashed_password=hashed_pw,
                    full_name=f"{display_label} Admin",
                    is_active=True,
                )
                doc = admin_obj.model_dump(by_alias=False, exclude={"id"})
                result = await db[COLLECTION_ADMIN_USERS].insert_one(doc)
                doc["_id"] = str(result.inserted_id)
                if not first_admin:
                    first_admin = AdminUserInDB(**doc)

        logger.info(f"Initialized/recovered admin account(s): {', '.join(allowed_users)}")
        return first_admin

    @classmethod
    async def get_by_username(cls, db: Optional[AsyncIOMotorDatabase], username: str) -> Optional[AdminUserInDB]:
        normalized = username.strip().lower()
        if db is None:
            configured = cls.get_configured_usernames()
            if (
                settings.ENVIRONMENT != "production"
                and normalized in configured
                and settings.INITIAL_ADMIN_PASSWORD
            ):
                return AdminUserInDB(
                    id="mock-admin-id",
                    username=normalized,
                    hashed_password=get_password_hash(settings.INITIAL_ADMIN_PASSWORD),
                    full_name=f"{settings.RESTAURANT_NAME or 'Restaurant'} Admin",
                    is_active=True,
                )
            return None

        doc = await db[COLLECTION_ADMIN_USERS].find_one({"username": normalized})
        if not doc:
            return None
        doc["_id"] = str(doc["_id"])
        return AdminUserInDB(**doc)

    @classmethod
    async def get_by_id(cls, db: Optional[AsyncIOMotorDatabase], user_id: str) -> Optional[AdminUserInDB]:
        if db is None:
            configured = cls.get_configured_usernames()
            if (
                settings.ENVIRONMENT != "production"
                and configured
                and settings.INITIAL_ADMIN_PASSWORD
            ):
                return AdminUserInDB(
                    id="mock-admin-id",
                    username=configured[0],
                    hashed_password=get_password_hash(settings.INITIAL_ADMIN_PASSWORD),
                    full_name=f"{settings.RESTAURANT_NAME or 'Restaurant'} Admin",
                    is_active=True,
                )
            return None

        try:
            doc = await db[COLLECTION_ADMIN_USERS].find_one({"_id": ObjectId(user_id)})
            if not doc:
                return None
            doc["_id"] = str(doc["_id"])
            return AdminUserInDB(**doc)
        except Exception:
            return None

    @classmethod
    async def authenticate(
        cls,
        db: Optional[AsyncIOMotorDatabase],
        username: str,
        password: str,
    ) -> Optional[AdminUserInDB]:
        """Verify admin credentials."""
        user = await cls.get_by_username(db, username)
        if not user or not user.is_active:
            return None
        if not verify_password(password, user.hashed_password):
            return None
        return user


auth_service = AuthService()
