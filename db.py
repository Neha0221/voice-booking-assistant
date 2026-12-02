"""The only file that talks to Amazon DynamoDB.

Table: Appointments
  Partition key: date (text, YYYY-MM-DD)
  Sort key:      time (text, HH:MM)

One date plus one time can exist only once. That is the first protection
against two customers taking the same slot.

save_booking also uses a conditional write. DynamoDB accepts the save only
when that slot is missing, or the existing row has status "cancelled".
The check and the save happen together. If two calls arrive at the same
time, one succeeds and the other gets ConditionalCheckFailedException.

A cancelled row stays in the table until a new customer books that slot.
The new save replaces the cancelled row. Deleting the row in the AWS
console also makes the slot free, because the condition allows a missing row.

Credentials come from the environment, or from an IAM role when this app
runs on AWS. This file never contains access keys.
"""

import logging
import os
import uuid

import boto3
from botocore.exceptions import (
    BotoCoreError,
    ClientError,
    EndpointConnectionError,
    NoCredentialsError,
    PartialCredentialsError,
)

logger = logging.getLogger(__name__)

_table = None


class DatabaseError(Exception):
    """DynamoDB could not be reached, or AWS refused the request."""

    def __init__(self, error_code, message):
        super().__init__(message)
        self.error_code = error_code
        self.message = message


class SlotAlreadyBooked(Exception):
    """Another booking already holds this date and time."""

    error_code = "slot_already_booked"
    message = "That time is already booked. Please choose a different slot."


def reset_table_cache():
    """Used by tests so a new mocked table is not hidden by an old connection."""
    global _table
    _table = None


def get_table():
    """Open the Appointments table. The connection is reused after the first call."""
    global _table
    if _table is not None:
        return _table

    region = os.getenv("AWS_REGION", "").strip()
    table_name = os.getenv("DYNAMODB_TABLE_NAME", "Appointments").strip() or "Appointments"
    if not region:
        raise DatabaseError(
            "configuration_error",
            "AWS_REGION is not set. In .env, set it to the same region as your table, for example ap-south-1.",
        )

    kwargs = {"region_name": region}
    endpoint = os.getenv("DYNAMODB_ENDPOINT_URL", "").strip()
    # Set only for DynamoDB Local. Leave it blank for real AWS.
    if endpoint:
        kwargs["endpoint_url"] = endpoint

    resource = boto3.resource("dynamodb", **kwargs)
    _table = resource.Table(table_name)
    return _table


def translate_client_error(exc):
    """Turn an AWS error into a short message that does not include secrets or account details."""
    code = exc.response.get("Error", {}).get("Code", "Unknown")
    logger.error("DynamoDB request failed with %s", code)

    if code == "ResourceNotFoundException":
        return DatabaseError(
            "table_not_found",
            "The Appointments table was not found. Check the table name and that AWS_REGION is the same region you selected in the console.",
        )
    if code == "AccessDeniedException":
        return DatabaseError(
            "access_denied",
            "AWS refused this request. Attach the AppointmentsTableAccess policy to the IAM user, and check that the account ID and region in that policy match your table.",
        )
    if code in {
        "UnrecognizedClientException",
        "InvalidClientTokenId",
        "SignatureDoesNotMatch",
        "IncompleteSignature",
        "ExpiredTokenException",
        "InvalidSignatureException",
    }:
        return DatabaseError(
            "invalid_credentials",
            "AWS did not accept the access key. Check AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY in the .env file.",
        )
    if code in {
        "ProvisionedThroughputExceededException",
        "RequestLimitExceeded",
        "ThrottlingException",
    }:
        return DatabaseError(
            "database_busy",
            "DynamoDB is busy right now. Please try again in a few seconds.",
        )
    return DatabaseError(
        "database_error",
        "The database request failed. Please try again.",
    )


def _run(operation):
    try:
        return operation()
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "")
        if code == "ConditionalCheckFailedException":
            raise SlotAlreadyBooked() from exc
        raise translate_client_error(exc) from exc
    except (NoCredentialsError, PartialCredentialsError) as exc:
        raise DatabaseError(
            "missing_credentials",
            "AWS credentials were not found. Put the access key and secret key in the .env file.",
        ) from exc
    except EndpointConnectionError as exc:
        raise DatabaseError(
            "database_unreachable",
            "Could not reach DynamoDB. Check your internet connection, AWS_REGION, and DYNAMODB_ENDPOINT_URL.",
        ) from exc
    except BotoCoreError as exc:
        logger.exception("Could not connect to DynamoDB")
        raise DatabaseError(
            "database_unreachable",
            "Could not connect to DynamoDB. Please try again.",
        ) from exc


def check_connection():
    """Confirm the table exists. This does not read or write appointment rows."""
    table = get_table()
    description = _run(lambda: table.meta.client.describe_table(TableName=table.name))
    status = description["Table"]["TableStatus"]
    region = os.getenv("AWS_REGION", "").strip()
    return {"table": table.name, "status": status, "region": region}


def list_appointments_for_date(date_value):
    """Read every row for one date. A day has few slots, but follow extra pages if DynamoDB sends them."""
    table = get_table()
    items = []
    start_key = None

    while True:
        kwargs = {
            # "#d" is an alias. It keeps the query working even if a name is a reserved word.
            "KeyConditionExpression": "#d = :date",
            "ExpressionAttributeNames": {"#d": "date"},
            "ExpressionAttributeValues": {":date": date_value},
            # Strongly consistent read: a booking saved a moment ago is visible immediately.
            "ConsistentRead": True,
        }
        if start_key:
            kwargs["ExclusiveStartKey"] = start_key

        response = _run(lambda kwargs=kwargs: table.query(**kwargs))
        items.extend(response.get("Items", []))
        start_key = response.get("LastEvaluatedKey")
        if not start_key:
            return items


def save_booking(customer_name, phone_number, date_value, time_value, created_at):
    """Insert one booking. Fails if a non-cancelled booking already uses this date and time."""
    table = get_table()
    booking_id = "APT-" + uuid.uuid4().hex[:8].upper()
    item = {
        "date": date_value,
        "time": time_value,
        "customer_name": customer_name,
        "phone_number": phone_number,
        "status": "booked",
        "booking_id": booking_id,
        "created_at": created_at,
    }

    _run(
        lambda: table.put_item(
            Item=item,
            # Missing slot, or a cancelled slot, may be written.
            # A booked slot makes this condition false and DynamoDB rejects the write.
            ConditionExpression="attribute_not_exists(#time) OR #status = :cancelled",
            ExpressionAttributeNames={"#time": "time", "#status": "status"},
            ExpressionAttributeValues={":cancelled": "cancelled"},
        )
    )
    return item
