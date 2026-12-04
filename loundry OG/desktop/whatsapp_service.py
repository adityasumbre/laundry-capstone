"""Phone-number helpers for WhatsApp sharing.

This module deliberately contains **no messaging API client**: there is no Meta
Graph client, no access token, no media upload and no HTTP call anywhere in this
app. Sharing is done either by opening a click-to-chat link
(``whatsapp_share``) or by driving the user's own WhatsApp Web session
(``whatsapp_web``).

What remains here is the shared phone-number parsing used by both paths.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent


class WhatsAppError(Exception):
    """Base error for the WhatsApp features."""

    stage = "WhatsApp"


class WhatsAppValidationError(WhatsAppError):
    stage = "Validation"


def load_env_file(path=None):
    """Minimal .env reader. Existing environment variables always win."""
    path = Path(path) if path else APP_DIR / ".env"
    if not path.is_file():
        return {}
    values = {}
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.lower().startswith("export "):
            line = line[7:].strip()
        key, sep, value = line.partition("=")
        if not sep:
            continue
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key:
            values[key] = value
    return values


def _digits(value):
    return re.sub(r"\D", "", str(value or ""))


def normalize_mobile(number, country_code=None):
    """Return the number in E.164 form (``+919876543210``).

    Raises WhatsAppValidationError when the number is missing or unusable.
    """
    env = load_env_file()
    for key, value in env.items():
        os.environ.setdefault(key, value)
    cc = (country_code or os.environ.get("WHATSAPP_COUNTRY_CODE") or "91").lstrip("+")

    raw = str(number or "").strip()
    if not raw:
        raise WhatsAppValidationError("Customer mobile number is missing.")

    digits = _digits(raw)
    if not digits:
        raise WhatsAppValidationError(
            f"Mobile number '{raw}' contains no digits.")
    if len(digits) < 8:
        raise WhatsAppValidationError(
            f"Mobile number '{raw}' is too short to be a valid WhatsApp number.")
    if len(digits) > 15:
        raise WhatsAppValidationError(
            f"Mobile number '{raw}' has {len(digits)} digits; WhatsApp allows at "
            f"most 15 (country code included).")

    if raw.startswith("00"):
        digits = digits[2:]
    if digits.startswith("0") and len(digits) == 11:
        digits = digits[1:]          # dialing trunk prefix: 0 + 10-digit local
    if len(digits) == len(cc) + 10 and digits.startswith(cc):
        pass                        # already international, e.g. 9198...
    elif len(digits) <= 10:
        digits = cc + digits         # local national number
    elif not digits.startswith(cc):
        digits = cc + digits         # unrecognised prefix, treat as national

    if len(digits) < 8 or len(digits) > 15:
        raise WhatsAppValidationError(
            f"Mobile number '{raw}' is not a valid WhatsApp number for country "
            f"code +{cc}.")
    return "+" + digits
