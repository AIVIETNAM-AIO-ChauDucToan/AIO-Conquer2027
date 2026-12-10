from dataclasses import FrozenInstanceError

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.core.db import get_session
from backend.core.exceptions import register_exception_handlers
from backend.core.status_codes import ALL_STATUS_CODES
from backend.main import app


def test_status_constants_are_unique_and_frozen():
    assert len({status.code for status in ALL_STATUS_CODES}) == len(ALL_STATUS_CODES)
    for status in ALL_STATUS_CODES:
        with pytest.raises(FrozenInstanceError):
            status.message = "changed"


def test_health_contract():
    response = TestClient(app).get("/health")
    assert response.status_code == 200
    assert response.json() == {
        "code": "HEALTH_200_OK",
        "message": "Service is healthy",
        "data": {"status": "ok"},
    }


def test_extra_registration_field(monkeypatch):
    monkeypatch.setitem(app.dependency_overrides, get_session, lambda: object())
    response = TestClient(app).post(
        "/auth/register",
        json={
            "username": "Lan",
            "email": "lan@example.com",
            "password": "sample-only",
            "role": "admin",
        },
    )
    assert response.status_code == 422
    assert response.json() == {
        "code": "SYS_422_VALIDATION_ERROR",
        "message": "Request validation failed",
        "errors": [
            {
                "field": "body.role",
                "type": "extra_forbidden",
                "message": "Extra inputs are not permitted",
            }
        ],
    }


def test_routing_errors():
    client = TestClient(app)
    missing = client.get("/does-not-exist")
    assert missing.status_code == 404
    assert missing.json() == {
        "code": "SYS_404_NOT_FOUND",
        "message": "Resource not found",
        "errors": [],
    }
    wrong_method = client.post("/health")
    assert wrong_method.status_code == 405
    assert wrong_method.json()["code"] == "SYS_405_METHOD_NOT_ALLOWED"
    assert "GET" in wrong_method.headers["allow"]


def test_internal_error_hides_exception_message():
    test_app = FastAPI()
    register_exception_handlers(test_app)

    @test_app.get("/")
    def broken():
        raise RuntimeError("private diagnostic")

    response = TestClient(test_app, raise_server_exceptions=False).get("/")
    assert response.status_code == 500
    assert response.json() == {
        "code": "SYS_500_INTERNAL_ERROR",
        "message": "Internal server error",
        "errors": [],
    }
