"""
Manual Subscription Management Service
Handles manual subscription activation, renewal, extension, deactivation,
calendar-month arithmetic, expiry enforcement, audit history, and permanent QR integrity.
Payments are collected and verified offline outside the application.
Single-Tenant Independent Restaurant Deployment
"""

import calendar
from datetime import datetime, timedelta, timezone
from typing import Optional
from fastapi import HTTPException, status
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.core.config import settings
from app.core.logging import logger
from app.db.collections import COLLECTION_SUBSCRIPTION_RECORDS
from app.models.subscription import SubscriptionRecord
from app.schemas.subscription import (
    ManualSubscriptionActionResponse,
    ManualSubscriptionActivateRequest,
    ManualSubscriptionDeactivateRequest,
    ManualSubscriptionExtendRequest,
    ManualSubscriptionUpdateRequest,
    SubscriptionHistoryItem,
    SubscriptionHistoryResponse,
    SubscriptionStatusResponse,
)


def add_calendar_months(dt: datetime, months: int = 1) -> datetime:
    """
    Deterministic calendar-month addition preserving the anchor day when possible.
    Handles variable month lengths and leap years correctly:
      Jan 31 + 1 month  -> Feb 28 (or Feb 29 on leap year)
      Jan 31 + 2 months -> Mar 31
      May 31 + 1 month  -> Jun 30
    Preserves exact hour, minute, second, microsecond, and tzinfo.
    """
    total_months = (dt.month - 1) + months
    year = dt.year + (total_months // 12)
    month = (total_months % 12) + 1
    _, max_days = calendar.monthrange(year, month)
    day = min(dt.day, max_days)
    return dt.replace(year=year, month=month, day=day)


def add_calendar_month(dt: datetime) -> datetime:
    """Deterministic single calendar month addition."""
    return add_calendar_months(dt, 1)


def _normalize_utc(dt: Optional[datetime]) -> Optional[datetime]:
    """Ensure datetime values are timezone-aware UTC."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _clean_optional_text(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned if cleaned else None


class SubscriptionService:
    @staticmethod
    def format_amount_display(amount_paise: int, currency: str = "INR") -> str:
        """Format integer paise into display currency string, e.g. 24900 -> '₹249'."""
        rupees = amount_paise // 100
        if currency == "INR":
            return f"₹{rupees}"
        return f"{currency} {rupees}"

    @classmethod
    def _build_status_response(
        cls, sub: SubscriptionRecord, current_status: str
    ) -> SubscriptionStatusResponse:
        now = datetime.now(timezone.utc)
        expiry_date = _normalize_utc(sub.expires_at) or now
        is_expired = (current_status == "expired") or (now >= expiry_date)
        remaining_seconds = max(0, int((expiry_date - now).total_seconds()))
        remaining_days = remaining_seconds // 86400

        return SubscriptionStatusResponse(
            status=current_status,
            plan_id=sub.plan_id or settings.SUBSCRIPTION_PLAN_ID,
            plan_name=sub.plan_name or settings.SUBSCRIPTION_PLAN_NAME,
            amount_paise=settings.SUBSCRIPTION_AMOUNT_PAISE,
            amount_display=cls.format_amount_display(
                settings.SUBSCRIPTION_AMOUNT_PAISE, settings.PAYMENT_CURRENCY
            ),
            currency=settings.PAYMENT_CURRENCY,
            billing_interval=settings.SUBSCRIPTION_BILLING_INTERVAL,
            started_at=_normalize_utc(sub.started_at),
            current_period_start=_normalize_utc(sub.current_period_start),
            current_period_end=_normalize_utc(sub.current_period_end),
            expires_at=expiry_date,
            remaining_days=remaining_days,
            is_expired=is_expired,
            can_renew=True,
            payment_reference=sub.payment_reference,
            notes=sub.notes,
            updated_by=sub.updated_by,
            action=sub.action,
            updated_at=_normalize_utc(sub.updated_at),
        )

    @classmethod
    async def get_latest_subscription(
        cls, db: Optional[AsyncIOMotorDatabase]
    ) -> Optional[SubscriptionRecord]:
        """Fetch the latest subscription record for this installation."""
        if db is None:
            return None
        doc = await db[COLLECTION_SUBSCRIPTION_RECORDS].find_one(
            sort=[("created_at", -1), ("_id", -1)]
        )
        if not doc:
            return None
        return SubscriptionRecord(**doc)

    @classmethod
    async def ensure_initial_subscription(
        cls, db: Optional[AsyncIOMotorDatabase]
    ) -> SubscriptionRecord:
        """
        Ensure an initial subscription record exists on fresh deployment.
        Production defaults to 'inactive' until manually activated after offline payment.
        """
        existing = await cls.get_latest_subscription(db)
        if existing:
            return existing

        now = datetime.now(timezone.utc)
        initial_status = settings.SUBSCRIPTION_STATUS_DEFAULT
        expires_at = add_calendar_month(now) if initial_status == "active" else now
        sub = SubscriptionRecord(
            plan_id=settings.SUBSCRIPTION_PLAN_ID,
            plan_name=settings.SUBSCRIPTION_PLAN_NAME,
            status=initial_status,
            amount_paise=settings.SUBSCRIPTION_AMOUNT_PAISE,
            currency=settings.PAYMENT_CURRENCY,
            billing_interval=settings.SUBSCRIPTION_BILLING_INTERVAL,
            started_at=now if initial_status == "active" else None,
            current_period_start=now if initial_status == "active" else None,
            current_period_end=expires_at,
            expires_at=expires_at,
            action="initial",
            notes="Initial installation record",
            created_at=now,
            updated_at=now,
        )
        if db is not None:
            await db[COLLECTION_SUBSCRIPTION_RECORDS].insert_one(
                sub.model_dump(by_alias=False, exclude={"id"})
            )
            logger.info("Initialized default subscription record for restaurant installation.")
        return sub

    @classmethod
    async def get_current_status(cls, db: Optional[AsyncIOMotorDatabase]) -> str:
        """
        Get current subscription status: 'active', 'inactive', 'expired', 'cancelled'.
        Fails closed ('inactive') on database error or missing production database.
        """
        if not settings.SUBSCRIPTION_REQUIRED:
            return settings.SUBSCRIPTION_STATUS_DEFAULT

        if db is None:
            if settings.ENVIRONMENT == "production":
                logger.error("Subscription check with unavailable DB in production (failing closed).")
                return "inactive"
            return settings.SUBSCRIPTION_STATUS_DEFAULT

        try:
            sub = await cls.get_latest_subscription(db)
            if not sub:
                sub = await cls.ensure_initial_subscription(db)

            # Preserve explicit admin deactivation/cancellation status
            if sub.status in ("inactive", "cancelled"):
                return sub.status

            now = datetime.now(timezone.utc)
            expiry_date = _normalize_utc(sub.expires_at) or now
            grace_boundary = expiry_date + timedelta(days=settings.SUBSCRIPTION_GRACE_DAYS)

            if now >= grace_boundary:
                if sub.status == "active":
                    await db[COLLECTION_SUBSCRIPTION_RECORDS].update_one(
                        {"_id": sub.id} if sub.id else {"created_at": sub.created_at},
                        {"$set": {"status": "expired", "updated_at": now}},
                    )
                return "expired"

            return sub.status
        except Exception as exc:
            logger.error(f"Error checking subscription status (failing closed): {exc}")
            return "inactive"

    @classmethod
    async def is_active(cls, db: Optional[AsyncIOMotorDatabase]) -> bool:
        """Centralized boolean check for whether QR redirects and customer services can operate."""
        status_str = await cls.get_current_status(db)
        return status_str == "active"

    @classmethod
    async def get_subscription_details(
        cls, db: Optional[AsyncIOMotorDatabase]
    ) -> SubscriptionStatusResponse:
        """Retrieve full subscription status and period details for the admin portal."""
        sub = await cls.ensure_initial_subscription(db)
        current_status = await cls.get_current_status(db)
        return cls._build_status_response(sub, current_status)

    @classmethod
    def _require_db(cls, db: Optional[AsyncIOMotorDatabase]) -> AsyncIOMotorDatabase:
        if db is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Database unavailable. Subscription changes could not be persisted.",
            )
        return db

    @classmethod
    async def _append_record(
        cls, db: AsyncIOMotorDatabase, record: SubscriptionRecord
    ) -> SubscriptionRecord:
        result = await db[COLLECTION_SUBSCRIPTION_RECORDS].insert_one(
            record.model_dump(by_alias=False, exclude={"id"})
        )
        record.id = str(result.inserted_id)
        return record

    @classmethod
    async def activate_manual(
        cls,
        db: Optional[AsyncIOMotorDatabase],
        payload: ManualSubscriptionActivateRequest,
        admin_username: str,
    ) -> ManualSubscriptionActionResponse:
        """
        Manually activate a restaurant subscription after offline payment verification.
        Inserts a new immutable audit record in subscription_records.
        """
        database = cls._require_db(db)
        now = datetime.now(timezone.utc)
        start = _normalize_utc(payload.started_at) or now

        if payload.expires_at is not None:
            expiry = _normalize_utc(payload.expires_at)
            assert expiry is not None
            if expiry <= start:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Expiry date must be after the start date.",
                )
            if expiry <= now:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Expiry date must be in the future to activate the subscription.",
                )
        else:
            expiry = add_calendar_months(start, payload.months)
            if expiry <= now:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Calculated expiry date must be in the future to activate the subscription.",
                )

        record = SubscriptionRecord(
            plan_id=settings.SUBSCRIPTION_PLAN_ID,
            plan_name=settings.SUBSCRIPTION_PLAN_NAME,
            status="active",
            amount_paise=settings.SUBSCRIPTION_AMOUNT_PAISE,
            currency=settings.PAYMENT_CURRENCY,
            billing_interval=settings.SUBSCRIPTION_BILLING_INTERVAL,
            started_at=start,
            current_period_start=start,
            current_period_end=expiry,
            expires_at=expiry,
            payment_reference=_clean_optional_text(payload.payment_reference),
            notes=_clean_optional_text(payload.notes),
            updated_by=admin_username,
            action="activated",
            created_at=now,
            updated_at=now,
        )
        await cls._append_record(database, record)
        logger.info(
            f"Subscription manually activated by '{admin_username}'. Expiry: {expiry.isoformat()}"
        )
        return ManualSubscriptionActionResponse(
            subscription=cls._build_status_response(record, "active"),
            message="Subscription activated manually. Permanent QR code is live.",
        )

    @classmethod
    async def extend_manual(
        cls,
        db: Optional[AsyncIOMotorDatabase],
        payload: ManualSubscriptionExtendRequest,
        admin_username: str,
    ) -> ManualSubscriptionActionResponse:
        """
        Manually extend an active subscription or renew an expired/inactive/cancelled one.
        Preserves remaining paid time when extending an active, unexpired subscription.
        """
        database = cls._require_db(db)
        now = datetime.now(timezone.utc)
        current = await cls.get_latest_subscription(database)
        current_expiry = _normalize_utc(current.expires_at) if current else None

        is_currently_active = (
            current is not None
            and current.status == "active"
            and current_expiry is not None
            and current_expiry > now
        )

        if is_currently_active and current is not None and current_expiry is not None:
            base_expiry = current_expiry
            if payload.expires_at is not None:
                new_expiry = _normalize_utc(payload.expires_at)
                assert new_expiry is not None
                if new_expiry <= base_expiry:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Extended expiry date must be after the current expiry date.",
                    )
            else:
                new_expiry = add_calendar_months(base_expiry, payload.months)
            started_at = _normalize_utc(current.started_at) or _normalize_utc(current.current_period_start) or now
            period_start = _normalize_utc(current.current_period_start) or started_at
            action = "extended"
            msg = f"Subscription extended to {new_expiry.date().isoformat()}. Permanent QR URL unchanged."
        else:
            if payload.expires_at is not None:
                new_expiry = _normalize_utc(payload.expires_at)
                assert new_expiry is not None
                if new_expiry <= now:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Renewal expiry date must be in the future.",
                    )
            else:
                new_expiry = add_calendar_months(now, payload.months)
            started_at = (_normalize_utc(current.started_at) if (current and current.started_at) else None) or now
            period_start = now
            action = "renewed"
            msg = f"Subscription renewed until {new_expiry.date().isoformat()}. Existing QR code is active again."

        record = SubscriptionRecord(
            plan_id=settings.SUBSCRIPTION_PLAN_ID,
            plan_name=settings.SUBSCRIPTION_PLAN_NAME,
            status="active",
            amount_paise=settings.SUBSCRIPTION_AMOUNT_PAISE,
            currency=settings.PAYMENT_CURRENCY,
            billing_interval=settings.SUBSCRIPTION_BILLING_INTERVAL,
            started_at=started_at,
            current_period_start=period_start,
            current_period_end=new_expiry,
            expires_at=new_expiry,
            payment_reference=_clean_optional_text(payload.payment_reference),
            notes=_clean_optional_text(payload.notes),
            updated_by=admin_username,
            action=action,
            created_at=now,
            updated_at=now,
        )
        await cls._append_record(database, record)
        logger.info(
            f"Subscription manually {action} by '{admin_username}'. New expiry: {new_expiry.isoformat()}"
        )
        return ManualSubscriptionActionResponse(
            subscription=cls._build_status_response(record, "active"),
            message=msg,
        )

    @classmethod
    async def deactivate_manual(
        cls,
        db: Optional[AsyncIOMotorDatabase],
        payload: ManualSubscriptionDeactivateRequest,
        admin_username: str,
    ) -> ManualSubscriptionActionResponse:
        """Manually deactivate ('inactive') or cancel ('cancelled') the subscription."""
        database = cls._require_db(db)
        now = datetime.now(timezone.utc)
        current = await cls.get_latest_subscription(database)

        expires_at = _normalize_utc(current.expires_at) if current else now
        action = "cancelled" if payload.status == "cancelled" else "deactivated"

        record = SubscriptionRecord(
            plan_id=settings.SUBSCRIPTION_PLAN_ID,
            plan_name=settings.SUBSCRIPTION_PLAN_NAME,
            status=payload.status,
            amount_paise=settings.SUBSCRIPTION_AMOUNT_PAISE,
            currency=settings.PAYMENT_CURRENCY,
            billing_interval=settings.SUBSCRIPTION_BILLING_INTERVAL,
            started_at=_normalize_utc(current.started_at) if current else None,
            current_period_start=_normalize_utc(current.current_period_start) if current else None,
            current_period_end=_normalize_utc(current.current_period_end) if current else expires_at,
            expires_at=expires_at or now,
            payment_reference=current.payment_reference if current else None,
            notes=_clean_optional_text(payload.notes),
            updated_by=admin_username,
            action=action,
            created_at=now,
            updated_at=now,
        )
        await cls._append_record(database, record)
        logger.info(
            f"Subscription manually {action} by '{admin_username}' (status={payload.status})."
        )
        return ManualSubscriptionActionResponse(
            subscription=cls._build_status_response(record, payload.status),
            message=f"Subscription marked as {payload.status}. Customer QR redirects are now paused.",
        )

    @classmethod
    async def update_manual(
        cls,
        db: Optional[AsyncIOMotorDatabase],
        payload: ManualSubscriptionUpdateRequest,
        admin_username: str,
    ) -> ManualSubscriptionActionResponse:
        """Manually update subscription status, start date, expiry date, reference, and notes."""
        database = cls._require_db(db)
        now = datetime.now(timezone.utc)
        current = await cls.get_latest_subscription(database)

        started_at = (
            _normalize_utc(payload.started_at)
            if payload.started_at is not None
            else (_normalize_utc(current.started_at) if current else None)
        )
        expires_at = (
            _normalize_utc(payload.expires_at)
            if payload.expires_at is not None
            else (_normalize_utc(current.expires_at) if current else now)
        )
        assert expires_at is not None

        if payload.status == "active":
            if started_at is not None and expires_at <= started_at:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Expiry date must be after the start date.",
                )
            if expires_at <= now:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Expiry date must be in the future when setting status to active.",
                )
            if started_at is None:
                started_at = now
        elif started_at is not None and payload.expires_at is not None and expires_at <= started_at:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Expiry date must be after the start date.",
            )

        period_start = (
            _normalize_utc(payload.started_at)
            if payload.started_at is not None
            else (_normalize_utc(current.current_period_start) if current else started_at)
        )

        record = SubscriptionRecord(
            plan_id=settings.SUBSCRIPTION_PLAN_ID,
            plan_name=settings.SUBSCRIPTION_PLAN_NAME,
            status=payload.status,
            amount_paise=settings.SUBSCRIPTION_AMOUNT_PAISE,
            currency=settings.PAYMENT_CURRENCY,
            billing_interval=settings.SUBSCRIPTION_BILLING_INTERVAL,
            started_at=started_at,
            current_period_start=period_start,
            current_period_end=expires_at,
            expires_at=expires_at,
            payment_reference=_clean_optional_text(payload.payment_reference),
            notes=_clean_optional_text(payload.notes),
            updated_by=admin_username,
            action="updated",
            created_at=now,
            updated_at=now,
        )
        await cls._append_record(database, record)
        effective_status = await cls.get_current_status(database)
        logger.info(
            f"Subscription manually updated by '{admin_username}' "
            f"(status={effective_status}, expires_at={expires_at.isoformat()})."
        )
        return ManualSubscriptionActionResponse(
            subscription=cls._build_status_response(record, effective_status),
            message=f"Subscription updated (status: {effective_status}).",
        )

    @classmethod
    async def get_subscription_history(
        cls, db: Optional[AsyncIOMotorDatabase], limit: int = 50
    ) -> SubscriptionHistoryResponse:
        """Retrieve chronological subscription lifecycle audit history."""
        if db is None:
            return SubscriptionHistoryResponse(records=[], total=0)

        safe_limit = max(1, min(limit, 200))
        cursor = (
            db[COLLECTION_SUBSCRIPTION_RECORDS]
            .find({})
            .sort([("created_at", -1), ("_id", -1)])
            .limit(safe_limit)
        )
        records = []
        async for doc in cursor:
            amount_paise = doc.get("amount_paise", settings.SUBSCRIPTION_AMOUNT_PAISE)
            currency = doc.get("currency", settings.PAYMENT_CURRENCY)
            expires_at = _normalize_utc(doc.get("expires_at")) or datetime.now(timezone.utc)
            created_at = _normalize_utc(doc.get("created_at")) or expires_at
            records.append(
                SubscriptionHistoryItem(
                    id=str(doc["_id"]) if doc.get("_id") is not None else None,
                    status=doc.get("status", "inactive"),
                    action=doc.get("action"),
                    amount_paise=amount_paise,
                    amount_display=cls.format_amount_display(amount_paise, currency),
                    currency=currency,
                    started_at=_normalize_utc(doc.get("started_at")),
                    current_period_start=_normalize_utc(doc.get("current_period_start")),
                    current_period_end=_normalize_utc(doc.get("current_period_end")),
                    expires_at=expires_at,
                    payment_reference=doc.get("payment_reference"),
                    notes=doc.get("notes"),
                    updated_by=doc.get("updated_by"),
                    created_at=created_at,
                )
            )

        return SubscriptionHistoryResponse(records=records, total=len(records))


subscription_service = SubscriptionService()
