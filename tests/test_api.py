"""API tests against a fake DynamoDB table. No AWS account is used."""

from datetime import datetime
from zoneinfo import ZoneInfo

import boto3
import pytest
from botocore.exceptions import ClientError

import db
import slots

IST = ZoneInfo("Asia/Kolkata")
MORNING = datetime(2026, 12, 1, 9, 0, tzinfo=IST)


@pytest.fixture
def morning(monkeypatch):
    monkeypatch.setattr(slots, "current_time", lambda: MORNING)


def booking(client, **overrides):
    payload = {
        "customer_name": "Rahul",
        "phone_number": "9876543210",
        "date": "2026-12-02",
        "time": "14:00",
    }
    payload.update(overrides)
    return client.post("/api/book-appointment", json=payload)


def table():
    return boto3.resource("dynamodb", region_name="ap-south-1").Table("Appointments")


def test_health_connects(client):
    response = client.get("/api/health")
    body = response.get_json()
    assert response.status_code == 200
    assert body["success"] is True
    assert body["table"] == "Appointments"
    assert body["region"] == "ap-south-1"
    assert body["status"] == "ACTIVE"
    assert body["message"] == "Connected to DynamoDB successfully"


def test_all_slots_are_free_on_a_future_date(client, morning):
    response = client.get("/api/available-slots?date=2026-12-02")
    body = response.get_json()
    assert response.status_code == 200
    assert body == {
        "success": True,
        "date": "2026-12-02",
        "available_slots": ["10:00", "11:00", "12:00", "13:00", "14:00", "15:00", "16:00", "17:00"],
        "available_slots_text": "10:00, 11:00, 12:00, 13:00, 14:00, 15:00, 16:00, 17:00",
        "message": "Available slots retrieved successfully",
    }


def test_booked_slot_is_hidden_and_cancelled_slot_is_free(client, morning):
    booked = booking(client)
    assert booked.status_code == 200

    table().put_item(
        Item={
            "date": "2026-12-02",
            "time": "15:00",
            "customer_name": "Old Customer",
            "phone_number": "9123456780",
            "status": "cancelled",
            "booking_id": "APT-OLD00001",
            "created_at": "2026-12-01T09:00:00+05:30",
        }
    )

    response = client.get("/api/available-slots?date=2026-12-02")
    assert response.get_json()["available_slots"] == [
        "10:00",
        "11:00",
        "12:00",
        "13:00",
        "15:00",
        "16:00",
        "17:00",
    ]


def test_successful_booking_shape(client, morning):
    response = booking(client, phone_number="+91 98765-43210", customer_name="  Rahul   Sharma  ")
    body = response.get_json()
    assert response.status_code == 200
    assert body["success"] is True
    assert body["customer_name"] == "Rahul Sharma"
    assert body["date"] == "2026-12-02"
    assert body["time"] == "14:00"
    assert body["message"] == "Appointment booked successfully"
    assert len(body["booking_id"]) == 12
    assert body["booking_id"].startswith("APT-")

    item = table().get_item(Key={"date": "2026-12-02", "time": "14:00"})["Item"]
    assert item["phone_number"] == "9876543210"
    assert item["status"] == "booked"
    assert item["booking_id"] == body["booking_id"]
    assert item["created_at"] == "2026-12-01T09:00:00+05:30"


def test_second_booking_does_not_overwrite_the_first(client, morning):
    first = booking(client)
    second = booking(client, customer_name="Priya", phone_number="9123456780")
    assert second.status_code == 409
    assert second.get_json() == {
        "success": False,
        "error": "slot_already_booked",
        "message": "That time is already booked. Please choose a different slot.",
    }
    item = table().get_item(Key={"date": "2026-12-02", "time": "14:00"})["Item"]
    assert item["customer_name"] == "Rahul"
    assert item["booking_id"] == first.get_json()["booking_id"]


def test_cancelled_slot_can_be_booked_by_a_new_customer(client, morning):
    table().put_item(
        Item={
            "date": "2026-12-02",
            "time": "14:00",
            "customer_name": "Old Customer",
            "phone_number": "9123456780",
            "status": "cancelled",
            "booking_id": "APT-OLD00001",
            "created_at": "2026-12-01T08:00:00+05:30",
        }
    )
    response = booking(client)
    assert response.status_code == 200
    item = table().get_item(Key={"date": "2026-12-02", "time": "14:00"})["Item"]
    assert item["customer_name"] == "Rahul"
    assert item["status"] == "booked"
    assert item["booking_id"] != "APT-OLD00001"


def test_two_different_slots_can_both_be_booked(client, morning):
    assert booking(client, time="10:00").status_code == 200
    assert booking(client, time="11:00", customer_name="Priya", phone_number="9123456780").status_code == 200


def test_missing_and_invalid_booking_fields(client, morning):
    missing = client.post("/api/book-appointment", json={"customer_name": "Rahul"})
    assert missing.status_code == 400
    assert missing.get_json()["error"] == "missing_fields"
    assert "phone_number" in missing.get_json()["fields"]

    bad_phone = booking(client, phone_number="12345")
    assert bad_phone.status_code == 400
    assert bad_phone.get_json()["error"] == "invalid_phone"

    bad_date = booking(client, date="02-12-2026")
    assert bad_date.status_code == 400
    assert bad_date.get_json()["error"] == "invalid_date"

    not_a_day = booking(client, date="2026-02-31")
    assert not_a_day.status_code == 400
    assert not_a_day.get_json()["error"] == "invalid_date"

    past = booking(client, date="2026-11-30")
    assert past.status_code == 400
    assert past.get_json()["error"] == "past_date"

    bad_time = booking(client, time="18:00")
    assert bad_time.status_code == 400
    assert bad_time.get_json()["error"] == "invalid_time"

    bad_name = booking(client, customer_name="123")
    assert bad_name.status_code == 400
    assert bad_name.get_json()["error"] == "invalid_name"

    not_json = client.post("/api/book-appointment", data="hello", content_type="application/json")
    assert not_json.status_code == 400
    assert not_json.get_json()["error"] == "invalid_json"


def test_phone_number_sent_as_json_number(client, morning):
    response = booking(client, phone_number=9876543210)
    assert response.status_code == 200
    item = table().get_item(Key={"date": "2026-12-02", "time": "14:00"})["Item"]
    assert item["phone_number"] == "9876543210"


def test_past_times_today_are_not_offered_or_bookable(client, monkeypatch):
    monkeypatch.setattr(
        slots,
        "current_time",
        lambda: datetime(2026, 12, 2, 14, 30, tzinfo=IST),
    )
    listed = client.get("/api/available-slots?date=2026-12-02")
    assert listed.get_json()["available_slots"] == ["15:00", "16:00", "17:00"]

    rejected = booking(client, date="2026-12-02", time="14:00")
    assert rejected.status_code == 400
    assert rejected.get_json()["error"] == "time_in_past"

    accepted = booking(client, date="2026-12-02", time="15:00")
    assert accepted.status_code == 200


def test_no_slots_left_message(client, morning):
    for slot in slots.WORKING_SLOTS:
        assert booking(client, time=slot, phone_number=f"98765432{slot[:2]}").status_code == 200
    response = client.get("/api/available-slots?date=2026-12-02")
    body = response.get_json()
    assert body["success"] is True
    assert body["available_slots"] == []
    assert body["available_slots_text"] == ""
    assert body["message"] == "No appointment slots are available on this date."


def test_missing_date_query_and_unknown_route(client):
    missing = client.get("/api/available-slots")
    assert missing.status_code == 400
    assert missing.get_json()["error"] == "missing_fields"

    unknown = client.get("/api/does-not-exist")
    assert unknown.status_code == 404
    assert unknown.get_json()["success"] is False

    wrong_method = client.get("/api/book-appointment")
    assert wrong_method.status_code == 405


def test_api_key_protects_routes(client, monkeypatch, morning):
    monkeypatch.setenv("API_KEY", "secret-key")
    blocked = client.get("/api/available-slots?date=2026-12-02")
    assert blocked.status_code == 401

    allowed = client.get(
        "/api/available-slots?date=2026-12-02",
        headers={"X-API-Key": "secret-key"},
    )
    assert allowed.status_code == 200


def test_missing_table_returns_503(monkeypatch):
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_REGION", "ap-south-1")
    monkeypatch.setenv("DYNAMODB_TABLE_NAME", "Missing")
    monkeypatch.setenv("API_KEY", "")
    db.reset_table_cache()
    from moto import mock_aws
    from app import create_app

    with mock_aws():
        client = create_app().test_client()
        response = client.get("/api/health")
    db.reset_table_cache()
    assert response.status_code == 503
    assert response.get_json()["error"] == "table_not_found"


def test_missing_region_is_a_configuration_error(monkeypatch):
    monkeypatch.delenv("AWS_REGION", raising=False)
    monkeypatch.delenv("AWS_DEFAULT_REGION", raising=False)
    db.reset_table_cache()
    with pytest.raises(db.DatabaseError) as caught:
        db.get_table()
    assert caught.value.error_code == "configuration_error"


def test_access_denied_message_hides_aws_details():
    exc = ClientError(
        {"Error": {"Code": "AccessDeniedException", "Message": "arn:aws:iam::123:user/secret"}},
        "PutItem",
    )
    error = db.translate_client_error(exc)
    assert error.error_code == "access_denied"
    assert "arn:aws" not in error.message


def test_only_one_simultaneous_booking_is_saved(aws_app, morning):
    from concurrent.futures import ThreadPoolExecutor

    def attempt(phone):
        try:
            db.save_booking("Rahul", phone, "2026-12-02", "16:00", "2026-12-01T09:00:00+05:30")
            return "saved"
        except db.SlotAlreadyBooked:
            return "rejected"

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(attempt, [f"98765000{i:02d}" for i in range(8)]))

    assert results.count("saved") == 1
    assert results.count("rejected") == 7
    stored = table().get_item(Key={"date": "2026-12-02", "time": "16:00"})["Item"]
    assert stored["status"] == "booked"
