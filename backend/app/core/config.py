"""
Application Configuration Module
Independent Single-Tenant Deployment Configuration
Reusable across any restaurant exclusively through environment variables.
"""

from typing import List, Optional, Union
from urllib.parse import urlparse
from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.validators import (
    is_localhost_url,
    is_maps_search_url,
    is_placeholder_value,
    normalize_qr_base_url,
    validate_google_review_url,
    validate_slug,
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    # Application settings
    APP_NAME: str = "Restaurant QR-to-Google-Review System"
    ENVIRONMENT: str = "development"
    DEBUG: bool = True
    ENABLE_DOCS: bool = True
    API_V1_PREFIX: str = "/api/v1"
    SECRET_KEY: str = "insecure-default-secret-key-change-in-production-min-32-chars-long"

    @field_validator("SECRET_KEY")
    @classmethod
    def validate_secret_key(cls, v: str) -> str:
        if len(v) < 32:
            raise ValueError("SECRET_KEY must be at least 32 characters long for cryptographic security.")
        return v

    # CORS
    ALLOWED_ORIGINS: Union[List[str], str] = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]
    ALLOWED_ORIGIN_REGEX: Optional[str] = r"^https:\/\/.*\.vercel\.app$"
    COOKIE_SAMESITE: str = "lax"
    COOKIE_SECURE: bool = False

    @field_validator("COOKIE_SAMESITE")
    @classmethod
    def validate_cookie_samesite(cls, v: str) -> str:
        normalized = v.strip().lower()
        if normalized not in {"lax", "strict", "none"}:
            raise ValueError("COOKIE_SAMESITE must be one of: lax, strict, none")
        return normalized

    @field_validator("ALLOWED_ORIGINS", mode="before")
    @classmethod
    def assemble_cors_origins(cls, v: Union[str, List[str]]) -> List[str]:
        if isinstance(v, str):
            return [i.strip() for i in v.split(",") if i.strip()]
        elif isinstance(v, list):
            return v
        return ["http://localhost:3000", "http://127.0.0.1:3000"]

    # Database settings (Independent DB per restaurant)
    MONGODB_URI: str = "mongodb://localhost:27017"
    MONGODB_DB_NAME: str = "restaurant_db"
    MONGODB_CONNECT_TIMEOUT_MS: int = 5000

    # Authentication & JWT (No hardcoded production credentials)
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24  # 24 hours
    INITIAL_ADMIN_USERNAME: str = ""
    INITIAL_ADMIN_PASSWORD: str = ""
    FORCE_RESET_ADMIN_PASSWORD: bool = False

    # Restaurant Installation Settings (Must be supplied via environment variables per restaurant)
    RESTAURANT_NAME: str = ""
    RESTAURANT_SLUG: str = ""
    RESTAURANT_DESCRIPTION: str = ""
    RESTAURANT_LOGO_URL: str = ""
    RESTAURANT_PRIMARY_COLOR: str = "#16a34a"
    RESTAURANT_SECONDARY_COLOR: str = "#15803d"
    RESTAURANT_GOOGLE_REVIEW_URL: str = ""
    RESTAURANT_QR_BASE_URL: str = "http://localhost:3000/r"
    RESTAURANT_CONTACT_PHONE: str = ""
    RESTAURANT_CONTACT_EMAIL: str = ""
    RESTAURANT_ADDRESS: str = ""
    RESTAURANT_TIMEZONE: str = "Asia/Kolkata"

    @field_validator("RESTAURANT_TIMEZONE")
    @classmethod
    def validate_timezone(cls, v: str) -> str:
        try:
            import zoneinfo
            zoneinfo.ZoneInfo(v)
            return v
        except Exception:
            raise ValueError(
                f"Invalid IANA timezone name: {v}. Must be a valid timezone like 'Asia/Kolkata' or 'America/New_York'."
            )

    @field_validator("RESTAURANT_SLUG")
    @classmethod
    def validate_restaurant_slug(cls, v: str) -> str:
        cleaned = (v or "").strip()
        if not cleaned:
            return ""
        return validate_slug(cleaned)

    @field_validator("RESTAURANT_QR_BASE_URL")
    @classmethod
    def validate_and_normalize_qr_base_url(cls, v: str) -> str:
        cleaned = (v or "").strip()
        if not cleaned:
            return ""
        return normalize_qr_base_url(cleaned)

    @field_validator("RESTAURANT_GOOGLE_REVIEW_URL")
    @classmethod
    def validate_env_google_review_url(cls, v: str) -> str:
        cleaned = (v or "").strip()
        if not cleaned:
            return ""
        if not (cleaned.startswith("http://") or cleaned.startswith("https://")):
            raise ValueError(f"URL must start with http:// or https://: {cleaned}")
        return cleaned

    # Security & Rate Limiting
    MAX_REQUEST_BODY_SIZE: int = 1_048_576  # 1 MB
    RATE_LIMIT_PER_MINUTE: int = 120
    RATE_LIMIT_SCAN_PER_MINUTE: int = 60
    RATE_LIMIT_SUBSCRIPTION_PER_MINUTE: int = 30

    # Manual Subscription Configuration (Payments collected offline)
    SUBSCRIPTION_REQUIRED: bool = True
    SUBSCRIPTION_STATUS_DEFAULT: str = "active"
    ALLOW_COMPLIMENTARY_TRIAL: bool = False
    SUBSCRIPTION_PLAN_NAME: str = "Standard Monthly"
    SUBSCRIPTION_PLAN_ID: str = "plan_standard_monthly"
    SUBSCRIPTION_AMOUNT_PAISE: int = 24900  # ₹249 per month in integer paise
    SUBSCRIPTION_BILLING_INTERVAL: str = "monthly"
    PAYMENT_CURRENCY: str = "INR"
    SUBSCRIPTION_GRACE_DAYS: int = 0  # Zero grace days by default; configurable

    @model_validator(mode="after")
    def validate_production_invariants(self) -> "Settings":
        """Enforce strict security and billing invariants for production deployment."""
        if self.ENVIRONMENT == "production":
            if "insecure-default" in self.SECRET_KEY or len(self.SECRET_KEY) < 32:
                raise ValueError(
                    "In production, SECRET_KEY must be a unique, cryptographically random key of >=32 chars."
                )
            # Commercial installations must strictly require subscription in production
            self.SUBSCRIPTION_REQUIRED = True
            # In production, default must be inactive unless explicitly granted a complimentary trial
            if self.SUBSCRIPTION_STATUS_DEFAULT == "active" and not self.ALLOW_COMPLIMENTARY_TRIAL:
                self.SUBSCRIPTION_STATUS_DEFAULT = "inactive"
            self.COOKIE_SECURE = True
        if self.COOKIE_SAMESITE == "none":
            self.COOKIE_SECURE = True
        return self

    def validate_production_startup_config(self) -> List[str]:
        """
        Validate all deployment-critical settings on application startup in production.
        Raises ValueError on unsafe/missing critical configuration.
        Returns non-fatal warning strings (e.g. pending Google Review URL).
        """
        warnings: List[str] = []
        if self.ENVIRONMENT != "production":
            return warnings

        errors: List[str] = []

        if "insecure-default" in self.SECRET_KEY or is_placeholder_value(self.SECRET_KEY) or len(self.SECRET_KEY) < 32:
            errors.append("SECRET_KEY must be a unique random secret of at least 32 characters.")

        if not self.MONGODB_URI or not self.MONGODB_URI.startswith(("mongodb://", "mongodb+srv://")):
            errors.append("MONGODB_URI must be a valid mongodb:// or mongodb+srv:// connection string.")
        elif is_localhost_url(self.MONGODB_URI):
            errors.append("MONGODB_URI must not point to localhost in production.")

        if not (self.MONGODB_DB_NAME or "").strip() or self.MONGODB_DB_NAME.strip() == "restaurant_db":
            warnings.append("MONGODB_DB_NAME is using generic default 'restaurant_db'; assign a unique DB per restaurant.")

        if not (self.RESTAURANT_NAME or "").strip():
            errors.append("RESTAURANT_NAME must be configured in production.")

        if not (self.RESTAURANT_SLUG or "").strip():
            errors.append("RESTAURANT_SLUG must be configured in production.")

        if not (self.RESTAURANT_QR_BASE_URL or "").strip():
            errors.append("RESTAURANT_QR_BASE_URL must be configured in production.")
        elif is_localhost_url(self.RESTAURANT_QR_BASE_URL):
            errors.append("RESTAURANT_QR_BASE_URL must not point to localhost in production.")
        elif urlparse(self.RESTAURANT_QR_BASE_URL).scheme != "https":
            errors.append("RESTAURANT_QR_BASE_URL must use https:// in production.")

        non_local_origins = [o for o in self.ALLOWED_ORIGINS if o and not is_localhost_url(o)]
        if not non_local_origins and not (self.ALLOWED_ORIGIN_REGEX or "").strip():
            errors.append("ALLOWED_ORIGINS must include the restaurant's production frontend origin.")

        if not (self.RESTAURANT_GOOGLE_REVIEW_URL or "").strip():
            warnings.append(
                "RESTAURANT_GOOGLE_REVIEW_URL is empty (PENDING). Admin portal remains accessible to configure it, "
                "but customer QR redirects will return 503 until a verified Google Review URL is saved."
            )
        else:
            try:
                validated_url = validate_google_review_url(self.RESTAURANT_GOOGLE_REVIEW_URL, allow_empty=False)
                if is_maps_search_url(validated_url):
                    warnings.append(
                        "RESTAURANT_GOOGLE_REVIEW_URL is a Google Maps search URL, not a direct write-review link "
                        "(prefer https://g.page/r/.../review or https://search.google.com/local/writereview?placeid=...)."
                    )
            except ValueError as exc:
                errors.append(str(exc))

        if self.ENABLE_DOCS:
            warnings.append("ENABLE_DOCS=True exposes /docs and /openapi.json in production. Set ENABLE_DOCS=False.")

        if errors:
            raise ValueError("Invalid production configuration: " + " | ".join(errors))

        return warnings


settings = Settings()
