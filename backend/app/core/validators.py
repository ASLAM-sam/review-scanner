"""
Shared Input & Configuration Validators
Centralizes strict validation for restaurant slugs, Google Review URLs, and QR URLs.
Single-Tenant Reusable Restaurant QR-to-Google-Review System
"""

import re
from urllib.parse import parse_qs, urlparse

# URL-safe lowercase hyphenated slug, e.g. "jayas-kitchen", "food-palace"
SLUG_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")

# Placeholder fragments that must never be treated as real production URLs
PLACEHOLDER_MARKERS = (
    "replace-with",
    "your-google-review-link",
    "your-google-place-id",
    "your-backend",
    "your-frontend",
    "example.com",
    "<",
    ">",
)

# Official Google hostname matching (strictly anchored to avoid lookalikes like google.com.evil.com)
_GOOGLE_REGIONAL_HOST_RE = re.compile(
    r"^(?:www\.|maps\.)?google\.(?:com|co\.[a-z]{2}|com\.[a-z]{2}|[a-z]{2,3})$",
    re.IGNORECASE,
)

_CONTROL_OR_SPACE_RE = re.compile(r"[\s\x00-\x1f\x7f]")


def is_placeholder_value(value: str) -> bool:
    """Return True if a string contains obvious template placeholders."""
    lowered = value.lower()
    return any(marker in lowered for marker in PLACEHOLDER_MARKERS)


def is_localhost_url(url: str) -> bool:
    """Return True if URL hostname targets localhost/loopback."""
    if not url:
        return False
    try:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower().rstrip(".")
        return host in ("localhost", "127.0.0.1", "::1")
    except Exception:
        return False


def validate_slug(slug: str) -> str:
    """Validate URL-safe lowercase restaurant slug."""
    cleaned = (slug or "").strip()
    if not cleaned:
        raise ValueError("Restaurant slug must not be empty.")
    if len(cleaned) > 120:
        raise ValueError("Restaurant slug must be at most 120 characters.")
    if not SLUG_PATTERN.match(cleaned):
        raise ValueError(
            f"Invalid restaurant slug '{slug}'. Use lowercase letters, numbers, and hyphens only (e.g. 'food-palace')."
        )
    return cleaned


def validate_http_url(url: str, field_name: str = "URL", allow_empty: bool = False) -> str:
    """Validate a generic http:// or https:// URL without credentials or control chars."""
    cleaned = (url or "").strip()
    if not cleaned:
        if allow_empty:
            return ""
        raise ValueError(f"{field_name} must not be empty.")
    if len(cleaned) > 1000:
        raise ValueError(f"{field_name} must be at most 1000 characters.")
    if _CONTROL_OR_SPACE_RE.search(cleaned):
        raise ValueError(f"{field_name} must not contain whitespace or control characters.")
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError(f"{field_name} must start with http:// or https:// and include a valid host.")
    if parsed.username or parsed.password:
        raise ValueError(f"{field_name} must not contain embedded credentials.")
    return cleaned


def normalize_qr_base_url(url: str) -> str:
    """
    Validate RESTAURANT_QR_BASE_URL and ensure it ends with '/r'.
    Allows operators to supply either 'https://domain.com' or 'https://domain.com/r'.
    """
    cleaned = (url or "").strip()
    if not cleaned:
        return ""
    validated = validate_http_url(cleaned, field_name="RESTAURANT_QR_BASE_URL")
    parsed = urlparse(validated)
    path = parsed.path.rstrip("/")
    if not path.endswith("/r"):
        path = f"{path}/r" if path else "/r"
    return f"{parsed.scheme}://{parsed.netloc}{path}"


def is_official_google_host_and_path(url: str) -> bool:
    """
    Verify URL targets an official Google domain suitable for Google Reviews / Maps.
    Strictly prevents open-redirect phishing hosts like 'g.page.evil.com' or 'google.com.attacker.com'.
    """
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower().rstrip(".")
    path = parsed.path or "/"

    if host == "g.page":
        return path.startswith("/r/") and len(path) > 3
    if host == "maps.app.goo.gl":
        return len(path) > 1
    if host == "goo.gl":
        return path.startswith("/maps")
    if host == "search.google.com":
        if not path.startswith("/local/writereview"):
            return False
        qs = parse_qs(parsed.query)
        return bool(qs.get("placeid", [""])[0].strip())
    if _GOOGLE_REGIONAL_HOST_RE.match(host):
        return True
    return False


def is_maps_search_url(url: str) -> bool:
    """Return True if URL is a generic Google Maps search link rather than a direct review-writing URL."""
    if not url:
        return False
    try:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower().rstrip(".")
        path = (parsed.path or "").lower()
        if "google." in host and path.startswith("/maps/search"):
            return True
        return False
    except Exception:
        return False


def is_direct_review_url(url: str) -> bool:
    """Return True if URL is a recognized direct Google Review writing link."""
    if not url:
        return False
    try:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower().rstrip(".")
        path = parsed.path or "/"
        if host == "g.page" and path.startswith("/r/"):
            return True
        if host == "search.google.com" and path.startswith("/local/writereview"):
            qs = parse_qs(parsed.query)
            return bool(qs.get("placeid", [""])[0].strip())
        return False
    except Exception:
        return False


def validate_google_review_url(url: str, allow_empty: bool = False) -> str:
    """
    Strictly validate a restaurant's Google Review URL.
    Enforces HTTPS, rejects placeholders/whitespace/credentials, and restricts hosts to Google domains.
    """
    cleaned = (url or "").strip()
    if not cleaned:
        if allow_empty:
            return ""
        raise ValueError("Google Review URL must not be empty.")
    if len(cleaned) > 1000:
        raise ValueError("Google Review URL must be at most 1000 characters.")
    if _CONTROL_OR_SPACE_RE.search(cleaned):
        raise ValueError("Google Review URL must not contain whitespace or control characters.")
    if is_placeholder_value(cleaned):
        raise ValueError("Google Review URL appears to be a placeholder. Provide the restaurant's real Google Review URL.")

    parsed = urlparse(cleaned)
    if parsed.scheme != "https":
        raise ValueError("Google Review URL must use https://.")
    if not parsed.hostname:
        raise ValueError("Google Review URL must include a valid hostname.")
    if parsed.username or parsed.password:
        raise ValueError("Google Review URL must not contain embedded credentials.")
    if not is_official_google_host_and_path(cleaned):
        raise ValueError(
            "Google Review URL must point to an official Google Review or Google Maps link "
            "(e.g. https://g.page/r/.../review or https://search.google.com/local/writereview?placeid=...)."
        )
    return cleaned
