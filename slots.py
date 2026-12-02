"""Appointment rules that do not talk to AWS.

Working hours are 10:00 to 18:00 India time. Each appointment is one hour.
The last slot starts at 17:00 and ends at 18:00, so 18:00 is not a start time.

"Today" uses Asia/Kolkata. Sarvam callers are in India. UTC would treat
late evening and early morning as the wrong calendar day.
"""

import os
import re
from datetime import datetime
from zoneinfo import ZoneInfo

import db

# 10:00, 11:00, ... 17:00. Change this tuple if the clinic hours change.
WORKING_SLOTS = tuple(f"{hour:02d}:00" for hour in range(10, 18))

DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")
TIME_PATTERN = re.compile(r"^\d{2}:\d{2}$")
REQUIRED_BOOKING_FIELDS = ("customer_name", "phone_number", "date", "time")


class ValidationError(Exception):
    """The caller sent a date, time, or customer detail this API cannot accept."""

    def __init__(self, error_code, message, extra=None):
        super().__init__(message)
        self.error_code = error_code
        self.message = message
        self.extra = extra or {}


def current_time():
    """Current time in the clinic timezone. Tests replace this function."""
    zone_name = os.getenv("APPOINTMENT_TIMEZONE", "Asia/Kolkata").strip() or "Asia/Kolkata"
    return datetime.now(ZoneInfo(zone_name))


def as_text(value):
    """Return a stripped string, or None when the value is not usable text."""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, bool) or value is None:
        return None
    # JSON may send a phone number as a number. Bool is a subclass of int, so it is rejected above.
    if isinstance(value, int):
        return str(value)
    return None


def parse_date(value):
    text = as_text(value)
    if text is None or not DATE_PATTERN.match(text):
        raise ValidationError(
            "invalid_date",
            "Date must be in YYYY-MM-DD format, for example 2026-12-02.",
        )
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError as exc:
        raise ValidationError(
            "invalid_date",
            "That date is not a real calendar date. Use YYYY-MM-DD, for example 2026-12-02.",
        ) from exc


def ensure_not_past_date(day, now):
    if day < now.date():
        raise ValidationError(
            "past_date",
            "That date is in the past. Please choose today or a future date.",
        )


def parse_slot(value, day, now):
    text = as_text(value)
    if text is None or not TIME_PATTERN.match(text):
        raise ValidationError(
            "invalid_time",
            "Time must be a one-hour slot in 24-hour HH:MM format, for example 14:00.",
        )
    if text not in WORKING_SLOTS:
        raise ValidationError(
            "invalid_time",
            "That time is outside working hours. Bookable start times are 10:00 through 17:00. The last appointment ends at 18:00.",
        )
    slot_start = datetime.combine(
        day,
        datetime.strptime(text, "%H:%M").time(),
        tzinfo=now.tzinfo,
    )
    # A slot can be booked until the moment it starts.
    if slot_start <= now:
        raise ValidationError(
            "time_in_past",
            "That time has already passed. Please choose a later slot.",
        )
    return text


def clean_name(value):
    text = as_text(value)
    if text is None:
        raise ValidationError("invalid_name", "Customer name is required.")
    text = re.sub(r"\s+", " ", text)
    has_letter = re.search(r"[^\W\d_]", text, flags=re.UNICODE) is not None
    if not text or len(text) > 80 or not has_letter:
        raise ValidationError(
            "invalid_name",
            "Customer name must contain letters and be 80 characters or fewer.",
        )
    return text


def normalize_phone(value):
    """Accept 9876543210, +91 9876543210, or 09876543210. Store 10 digits."""
    text = as_text(value)
    if text is None:
        raise ValidationError(
            "invalid_phone",
            "Phone number must be a 10-digit Indian mobile number, for example 9876543210.",
        )
    digits = re.sub(r"\D", "", text)
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if len(digits) != 10 or digits[0] not in "6789":
        raise ValidationError(
            "invalid_phone",
            "Phone number must be a 10-digit Indian mobile number, for example 9876543210.",
        )
    return digits


def _free_slots(day, now, items):
    booked = {item.get("time") for item in items if item.get("status") == "booked"}
    free = []
    for slot in WORKING_SLOTS:
        if slot in booked:
            continue
        slot_start = datetime.combine(
            day,
            datetime.strptime(slot, "%H:%M").time(),
            tzinfo=now.tzinfo,
        )
        if slot_start <= now:
            continue
        free.append(slot)
    return free


def get_available_slots(date_value):
    """Return (date_text, free_slot_list) or raise ValidationError / DatabaseError."""
    now = current_time()
    day = parse_date(date_value)
    ensure_not_past_date(day, now)
    items = db.list_appointments_for_date(day.isoformat())
    return day.isoformat(), _free_slots(day, now, items)


def book(payload):
    """Validate the request, then ask DynamoDB to save it only if the slot is free."""
    if not isinstance(payload, dict):
        raise ValidationError(
            "invalid_json",
            "Send a JSON object with customer_name, phone_number, date, and time.",
        )

    missing = [field for field in REQUIRED_BOOKING_FIELDS if as_text(payload.get(field)) in (None, "")]
    if missing:
        raise ValidationError(
            "missing_fields",
            "These fields are required: " + ", ".join(missing) + ".",
            extra={"fields": missing},
        )

    now = current_time()
    name = clean_name(payload.get("customer_name"))
    phone = normalize_phone(payload.get("phone_number"))
    day = parse_date(payload.get("date"))
    ensure_not_past_date(day, now)
    slot = parse_slot(payload.get("time"), day, now)
    created_at = now.isoformat(timespec="seconds")

    saved = db.save_booking(
        customer_name=name,
        phone_number=phone,
        date_value=day.isoformat(),
        time_value=slot,
        created_at=created_at,
    )
    return {
        "success": True,
        "booking_id": saved["booking_id"],
        "customer_name": saved["customer_name"],
        "date": saved["date"],
        "time": saved["time"],
        "message": "Appointment booked successfully",
    }
