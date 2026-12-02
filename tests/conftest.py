"""Shared test setup. moto pretends to be DynamoDB, so tests do not call AWS and do not cost money."""

import boto3
import pytest
from moto import mock_aws

from db import reset_table_cache


@pytest.fixture
def aws_app(monkeypatch):
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_REGION", "ap-south-1")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "ap-south-1")
    monkeypatch.setenv("DYNAMODB_TABLE_NAME", "Appointments")
    monkeypatch.setenv("API_KEY", "")
    monkeypatch.delenv("DYNAMODB_ENDPOINT_URL", raising=False)
    reset_table_cache()

    with mock_aws():
        resource = boto3.resource("dynamodb", region_name="ap-south-1")
        resource.create_table(
            TableName="Appointments",
            KeySchema=[
                {"AttributeName": "date", "KeyType": "HASH"},
                {"AttributeName": "time", "KeyType": "RANGE"},
            ],
            AttributeDefinitions=[
                {"AttributeName": "date", "AttributeType": "S"},
                {"AttributeName": "time", "AttributeType": "S"},
            ],
            BillingMode="PROVISIONED",
            ProvisionedThroughput={"ReadCapacityUnits": 1, "WriteCapacityUnits": 1},
        )
        from app import create_app

        app = create_app()
        app.config["TESTING"] = True
        yield app

    reset_table_cache()


@pytest.fixture
def client(aws_app):
    return aws_app.test_client()
