import csv
from datetime import UTC, datetime, timedelta
from io import StringIO

import pytest
from sqlalchemy import func, select

from backend.auth.repository import SqlAlchemyUserRepository
from backend.auth.service import create_account
from backend.core.enums import UserRole
from backend.reviews.models import Review

from .test_auth import bearer_headers, login

PASSWORD = "feedback-test-password"
CSV_HEADERS = ("user_id", "review_text", "module_type", "timestamp")


def csv_upload(rows, headers=CSV_HEADERS):
    stream = StringIO(newline="")
    csv.writer(stream).writerows([headers, *rows])
    return {
        "headers": {"Content-Type": "text/csv; charset=utf-8"},
        "content": stream.getvalue().encode("utf-8-sig"),
    }


async def import_call(client, action, auth, upload):
    return await client.post(
        f"/admin/imports/{action}",
        headers=auth | upload["headers"],
        content=upload["content"],
    )


@pytest.fixture
async def identities(api_database, client):
    actors = (
        ("admin", UserRole.ADMIN),
        ("owner", UserRole.USER),
        ("other", UserRole.USER),
    )
    async with api_database.begin() as session:
        for name, role in actors:
            await create_account(
                SqlAlchemyUserRepository(session), name, f"{name}@example.com", PASSWORD, role
            )
    signed_in = {}
    for name, _ in actors:
        tokens = (await login(client, f"{name}@example.com", PASSWORD)).json()["data"]
        signed_in[name] = (tokens["user"]["id"], bearer_headers(tokens))
    return signed_in


async def test_review_submission_and_ownership(client, api_database, identities):
    owner_id, owner = identities["owner"]
    _, other = identities["other"]
    _, admin = identities["admin"]
    review = {"review_text": "Feedback, with a comma", "module_type": "M10"}
    assert (await client.post("/reviews", json=review)).status_code == 401
    for change in (
        {"user_id": identities["other"][0]},
        {"review_text": " "},
        {"module_type": "All"},
    ):
        invalid = await client.post("/reviews", json=review | change, headers=owner)
        assert invalid.status_code == 422

    created = await client.post("/reviews", json=review, headers=owner)
    assert created.status_code == 201
    public = created.json()["data"]
    review_id = public["id"]
    assert public == {
        **review,
        "id": review_id,
        "user_id": owner_id,
        "username": "owner",
        "timestamp": public["timestamp"],
        "sentiment": None,
        "topic": None,
    }
    assert datetime.fromisoformat(public["timestamp"]).utcoffset() == timedelta(0)
    assert (await client.get("/reviews/me", headers=owner)).json()["data"] == [public]
    assert (await client.get("/reviews/me", headers=other)).json()["data"] == []
    assert (await client.get("/admin/reviews", headers=other)).status_code == 403
    assert (await client.get("/admin/reviews?module_type=M10", headers=admin)).json()["data"] == [
        public
    ]
    assert (await client.get("/admin/reviews?module_type=General", headers=admin)).json()[
        "data"
    ] == []
    assert (await client.get("/admin/reviews?module_type=All", headers=admin)).status_code == 422

    path = f"/reviews/{review_id}"
    denied = await client.delete(path, headers=other)
    assert denied.status_code == 404
    assert (
        denied.json() == (await client.delete("/reviews/9223372036854775808", headers=other)).json()
    )
    assert (await client.delete(path, headers=admin)).status_code == 404
    assert (
        await client.patch(path, json={"review_text": "Edited"}, headers=owner)
    ).status_code == 405
    async with api_database.begin() as session:
        stored = await session.get(Review, review_id)
        stored.created_at = datetime.now(UTC) - timedelta(days=2)
    removed = await client.delete(path, headers=owner)
    assert removed.status_code == 204 and removed.content == b""
    assert (await client.delete(path, headers=owner)).status_code == 404
    assert (await client.get("/reviews/me", headers=owner)).json()["data"] == []
    assert (await client.get("/admin/reviews", headers=admin)).json()["data"] == []
    async with api_database() as session:
        assert (await session.get(Review, review_id)).is_deleted


async def test_invalid_csv_leaves_zero_reviews(client, api_database, identities):
    owner_id, owner = identities["owner"]
    _, admin = identities["admin"]
    good = (owner_id, 'One, two, "three"\nNext line', "General", "2026-07-30T10:10:00Z")
    upload = csv_upload(
        [
            good,
            ("", "A review", "", ""),
            (2**63 - 1, "Unknown author", "", ""),
            (owner_id, " ", "", ""),
            (owner_id, "Invalid metadata", "All", "31/02/2026"),
            (owner_id, "Out-of-range timestamp", "M02", "0001-01-01T01:00:00+03:00"),
        ]
    )
    for action in ("preview", "confirm"):
        assert (await import_call(client, action, {}, upload)).status_code == 401
        assert (await import_call(client, action, owner, upload)).status_code == 403
        response = await import_call(client, action, admin, upload)
        assert response.status_code == 422
        errors = response.json()["errors"]
        assert {error["field"] for error in errors} == {
            "row.4.user_id",
            "row.5.user_id",
            "row.6.review_text",
            "row.7.module_type",
            "row.7.timestamp",
            "row.8.timestamp",
        }
        assert "upload the file again" in response.json()["message"]
        missing = await import_call(
            client, action, admin, csv_upload([(owner_id, "review")], ("user_id", "review_text"))
        )
        assert missing.status_code == 422
        assert {error["field"] for error in missing.json()["errors"]} == {
            "header.module_type",
            "header.timestamp",
        }

    wrong_media = {"headers": {"Content-Type": "application/json"}, "content": b"[]"}
    assert (await import_call(client, "confirm", admin, wrong_media)).status_code == 415
    async with api_database() as session:
        assert await session.scalar(select(func.count()).select_from(Review)) == 0


async def test_valid_csv_preview_and_confirmation(client, api_database, identities):
    owner_id, owner = identities["owner"]
    other_id, other = identities["other"]
    _, admin = identities["admin"]
    text = 'One, two, "three"\nNext line'
    rows = [
        (owner_id, text, "M01", "2026-07-30T10:10:00+07:00"),
        (other_id, "Defaults", "", ""),
    ] + [(owner_id, f"review {i}", "M02", "2026-11-01") for i in range(52)]
    upload = csv_upload(rows)
    preview = await import_call(client, "preview", admin, upload)
    assert preview.status_code == 200
    sample = preview.json()["data"]
    assert sample["count"] == 54 and len(sample["rows"]) == 50
    assert sample["rows"][0] == {
        "user_id": owner_id,
        "review_text": text,
        "module_type": "M01",
        "timestamp": "2026-07-30T03:10:00Z",
    }
    assert sample["rows"][1]["module_type"] == "General"
    assert (await client.get("/admin/reviews", headers=admin)).json()["data"] == []

    # Confirmation validates all uploaded rows again, even beyond the preview sample.
    mixed = csv_upload(rows + [(owner_id, "", "", "")])
    assert (await import_call(client, "confirm", admin, mixed)).status_code == 422
    assert (await client.get("/admin/reviews", headers=admin)).json()["data"] == []

    before = datetime.now(UTC)
    confirmed = await import_call(client, "confirm", admin, upload)
    assert confirmed.status_code == 200
    assert confirmed.json()["data"] == {"count": 54}
    after = datetime.now(UTC)
    new_admin = (await login(client, "admin@example.com", PASSWORD)).json()["data"]
    results = (await client.get("/admin/reviews", headers=bearer_headers(new_admin))).json()["data"]
    assert len(results) == 54
    assert all(row["topic"] is None and row["sentiment"] is None for row in results)
    learner_result = (await client.get("/reviews/me", headers=other)).json()["data"]
    assert len(learner_result) == 1 and learner_result[0]["module_type"] == "General"
    assert before <= datetime.fromisoformat(learner_result[0]["timestamp"]) <= after
    owner_result = (await client.get("/reviews/me", headers=owner)).json()["data"]
    assert len(owner_result) == 53
    found = next(row for row in owner_result if row["module_type"] == "M01")
    assert found["review_text"] == text and found["timestamp"] == "2026-07-30T03:10:00Z"


async def test_confirm_rechecks_account_existence(client, api_database, identities):
    owner_id, _ = identities["owner"]
    _, admin = identities["admin"]
    upload = csv_upload([(owner_id, "Review", "General", "")])
    assert (await import_call(client, "preview", admin, upload)).status_code == 200
    async with api_database.begin() as session:
        assert await SqlAlchemyUserRepository(session).delete_by_id(owner_id)
    confirmed = await import_call(client, "confirm", admin, upload)
    assert confirmed.status_code == 422
    assert confirmed.json()["errors"][0]["field"] == "row.2.user_id"
    async with api_database() as session:
        assert await session.scalar(select(func.count()).select_from(Review)) == 0
