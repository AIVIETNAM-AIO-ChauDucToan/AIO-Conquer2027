import asyncio
import csv
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from io import StringIO
from uuid import uuid4

import pytest
from sqlalchemy import func, select, text

from backend.auth.repository import SqlAlchemyUserRepository
from backend.auth.service import create_account
from backend.core.enums import UserRole
from backend.reviews.models import ImportReceipt, Review
from backend.reviews.repository import SqlAlchemyReviewRepository

from .review_helpers import save_prediction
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


async def import_call(client, action, auth, upload, *, key=None, default_timestamp=None):
    headers = auth | upload["headers"]
    if key is not None:
        headers["Idempotency-Key"] = str(key)
    if default_timestamp is not None:
        headers["Import-Default-Timestamp"] = default_timestamp
    return await client.post(
        f"/admin/imports/{action}",
        headers=headers,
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
    assert sample["rows"][1]["timestamp"] is None
    assert (await client.get("/admin/reviews", headers=admin)).json()["data"] == []

    # Confirmation validates all uploaded rows again, even beyond the preview sample.
    mixed = csv_upload(rows + [(owner_id, "", "", "")])
    assert (await import_call(client, "confirm", admin, mixed)).status_code == 422
    assert (await client.get("/admin/reviews", headers=admin)).json()["data"] == []

    before = datetime.now(UTC)
    confirmed = await import_call(client, "confirm", admin, upload)
    assert confirmed.status_code == 200
    assert confirmed.json()["data"] == {
        "count": 54,
        "module_counts": {"M01": 1, "General": 1, "M02": 52},
        "unanalyzed_count": 54,
    }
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

    repeated = await import_call(client, "confirm", admin, upload)
    assert repeated.status_code == 200 and repeated.json() == confirmed.json()
    async with api_database() as session:
        assert await session.scalar(select(func.count()).select_from(Review)) == 108
        assert await session.scalar(select(func.count()).select_from(ImportReceipt)) == 0


@pytest.mark.parametrize("keyed", [False, True], ids=["unkeyed", "keyed"])
async def test_confirmation_saves_preview_timestamp_for_blank_rows(client, identities, keyed):
    owner_id, owner = identities["owner"]
    _, admin = identities["admin"]
    upload = csv_upload(
        [
            (owner_id, "Blank", "M01", ""),
            (owner_id, "Explicit", "M02", "2026-07-30T10:10:00+07:00"),
        ]
    )

    before = datetime.now(UTC)
    preview = await import_call(client, "preview", admin, upload)
    assert preview.status_code == 200
    sample = preview.json()["data"]
    default = sample.get("default_timestamp")
    assert default is not None
    parsed = datetime.fromisoformat(default)
    assert parsed.utcoffset() == timedelta(0)
    assert before <= parsed <= datetime.now(UTC)
    assert [row["timestamp"] for row in sample["rows"]] == [None, "2026-07-30T03:10:00Z"]

    confirmed = await import_call(
        client, "confirm", admin, upload, key=uuid4() if keyed else None, default_timestamp=default
    )
    assert confirmed.status_code == 200
    reviews = (await client.get("/reviews/me", headers=owner)).json()["data"]
    assert {row["review_text"]: row["timestamp"] for row in reviews} == {
        "Blank": default,
        "Explicit": "2026-07-30T03:10:00Z",
    }


async def test_keyed_confirmation_binds_timestamp_to_original_csv(client, identities):
    owner_id, owner = identities["owner"]
    _, admin = identities["admin"]
    upload = csv_upload([(owner_id, "Review", "M01", "")])
    key = uuid4()
    default = "2026-12-08T10:30:00.123456Z"

    first = await import_call(client, "confirm", admin, upload, key=key, default_timestamp=default)
    assert first.status_code == 200
    for timestamp in (
        default,
        "2026-12-08T17:30:00.123456+07:00",
        "2026-12-08T06:30:00.123456-04:00",
    ):
        retry = await import_call(
            client, "confirm", admin, upload, key=key, default_timestamp=timestamp
        )
        assert retry.status_code == 200 and retry.json() == first.json()

    for timestamp in (
        "2026-12-08T10:30:00.1234561Z",
        "2026-12-08T10:30:00.1234569Z",
        "2026-12-08T18:30:00.123456+07:60",
    ):
        rejected = await import_call(
            client, "confirm", admin, upload, key=key, default_timestamp=timestamp
        )
        assert rejected.status_code == 422

    for timestamp in (None, "2026-12-08T10:30:00.123457Z"):
        conflict = await import_call(
            client, "confirm", admin, upload, key=key, default_timestamp=timestamp
        )
        assert conflict.status_code == 409
    changed = {**upload, "content": upload["content"].removeprefix(b"\xef\xbb\xbf")}
    conflict = await import_call(
        client, "confirm", admin, changed, key=key, default_timestamp=default
    )
    assert conflict.status_code == 409
    reviews = (await client.get("/reviews/me", headers=owner)).json()["data"]
    assert [row["timestamp"] for row in reviews] == [default]


async def test_confirmation_rejects_invalid_default_timestamp_before_saving(client, identities):
    owner_id, owner = identities["owner"]
    _, admin = identities["admin"]
    upload = csv_upload([(owner_id, "Review", "M01", "")])
    key = uuid4()

    for timestamp in ("", "invalid", "1700000000", "2026-12-08T10:30:00", "0001-01-01T01:00+03:00"):
        rejected = await import_call(
            client, "confirm", admin, upload, key=key, default_timestamp=timestamp
        )
        assert rejected.status_code == 422
        assert rejected.json()["errors"][0]["field"] == "header.Import-Default-Timestamp"
    assert (await client.get("/reviews/me", headers=owner)).json()["data"] == []

    confirmed = await import_call(client, "confirm", admin, upload, key=key)
    assert confirmed.status_code == 200


@pytest.mark.parametrize(
    "timestamp",
    [
        "2026-12-08T10:30:00+07:60",
        "2026-12-08T10:30:00.1234561Z",
        "2026-12-08T10:30:00.1234569Z",
    ],
    ids=["offset-minute", "fraction-ending-in-1", "fraction-ending-in-9"],
)
async def test_lossy_import_default_timestamp_leaves_key_available(
    client, api_database, identities, timestamp
):
    owner_id, _ = identities["owner"]
    _, admin = identities["admin"]
    upload = csv_upload([(owner_id, "Review", "M01", "")])
    key = uuid4()

    rejected = await import_call(
        client, "confirm", admin, upload, key=key, default_timestamp=timestamp
    )
    assert rejected.status_code == 422
    assert rejected.json()["errors"][0]["field"] == "header.Import-Default-Timestamp"
    async with api_database() as session:
        assert await session.scalar(select(func.count()).select_from(Review)) == 0
        assert await session.scalar(select(func.count()).select_from(ImportReceipt)) == 0

    valid = "2026-12-08T10:30:00.123456Z"
    confirmed = await import_call(
        client, "confirm", admin, upload, key=key, default_timestamp=valid
    )
    assert confirmed.status_code == 200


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


async def test_keyed_confirmation_replays_exact_result_per_admin(client, api_database, identities):
    owner_id, owner = identities["owner"]
    admin_id, admin = identities["admin"]
    key = uuid4()
    upload = csv_upload([(owner_id, "Review", "", ""), (owner_id, "Second", "M01", "")])
    first = await import_call(client, "confirm", admin, upload, key=key)
    assert first.status_code == 200
    assert first.json()["data"] == {
        "count": 2,
        "module_counts": {"General": 1, "M01": 1},
        "unanalyzed_count": 2,
    }
    original_reviews = (await client.get("/reviews/me", headers=owner)).json()["data"]
    assert len(original_reviews) == 2
    assert len({review["timestamp"] for review in original_reviews}) == 1

    renewed_admin = (await login(client, "admin@example.com", PASSWORD)).json()["data"]
    retry = await import_call(client, "confirm", bearer_headers(renewed_admin), upload, key=key)
    assert retry.status_code == 200 and retry.json() == first.json()
    assert (await client.get("/reviews/me", headers=owner)).json()["data"] == original_reviews

    changed = {**upload, "content": upload["content"].removeprefix(b"\xef\xbb\xbf")}
    changed_preview = await import_call(client, "preview", admin, changed)
    original_preview = await import_call(client, "preview", admin, upload)
    assert changed_preview.status_code == original_preview.status_code == 200
    assert changed_preview.json()["data"]["rows"] == original_preview.json()["data"]["rows"]
    conflict = await import_call(client, "confirm", admin, changed, key=key)
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "SYS_409_CONFLICT"
    conflict = await import_call(
        client, "confirm", admin, upload, key=key, default_timestamp="2026-12-08T10:30:00Z"
    )
    assert conflict.status_code == 409
    malformed = await import_call(client, "confirm", admin, upload, key="not-a-uuid")
    assert malformed.status_code == 422

    async with api_database.begin() as session:
        receipt = await session.get(ImportReceipt, (admin_id, key))
        assert receipt.content_digest == sha256(upload["content"]).hexdigest()
        assert receipt.result == first.json()["data"]
        await create_account(
            SqlAlchemyUserRepository(session),
            "other-admin",
            "second@example.com",
            PASSWORD,
            UserRole.ADMIN,
        )
    another_admin = (await login(client, "second@example.com", PASSWORD)).json()["data"]
    separate = await import_call(client, "confirm", bearer_headers(another_admin), changed, key=key)
    assert separate.status_code == 200
    assert separate.json() == first.json()
    assert len((await client.get("/reviews/me", headers=owner)).json()["data"]) == 4


async def test_keyed_confirmation_rolls_back_receipt_and_rows(
    client, api_database, identities, monkeypatch
):
    owner_id, _ = identities["owner"]
    _, admin = identities["admin"]
    key = uuid4()
    bad = csv_upload([(owner_id, " ", "", "")])
    assert (await import_call(client, "confirm", admin, bad, key=key)).status_code == 422

    good = csv_upload([(owner_id, "Review", "", "")])
    insert = SqlAlchemyReviewRepository.insert_bulk

    async def fail_after_insert(self, rows):
        await insert(self, rows)
        raise RuntimeError("test failure before confirmation commits")

    with monkeypatch.context() as patch:
        patch.setattr(SqlAlchemyReviewRepository, "insert_bulk", fail_after_insert)
        with pytest.raises(RuntimeError, match="test failure before confirmation commits"):
            await import_call(client, "confirm", admin, good, key=key)
    async with api_database() as session:
        for model in (Review, ImportReceipt):
            assert await session.scalar(select(func.count()).select_from(model)) == 0

    retry = await import_call(client, "confirm", admin, good, key=key)
    assert retry.status_code == 200 and retry.json()["data"]["count"] == 1


@pytest.mark.parametrize("engine", ["postgres"], indirect=True)
@pytest.mark.parametrize("same_bytes", [True, False])
async def test_concurrent_keyed_confirmation(
    client, api_database, identities, monkeypatch, same_bytes
):
    owner_id, _ = identities["owner"]
    _, admin = identities["admin"]
    key = uuid4()
    upload = csv_upload([(owner_id, "First confirmation", "M03", "")])
    concurrent_upload = (
        upload if same_bytes else csv_upload([(owner_id, "Different confirmation", "M06", "")])
    )
    claimed = asyncio.Event()
    release = asyncio.Event()
    insert = SqlAlchemyReviewRepository.insert_bulk

    async def hold_claim(self, rows):
        claimed.set()
        await release.wait()
        await insert(self, rows)

    monkeypatch.setattr(SqlAlchemyReviewRepository, "insert_bulk", hold_claim)
    first = asyncio.create_task(import_call(client, "confirm", admin, upload, key=key))
    second = None
    try:
        async with asyncio.timeout(5):
            await claimed.wait()
            second = asyncio.create_task(
                import_call(client, "confirm", admin, concurrent_upload, key=key)
            )
            while True:
                async with api_database() as session:
                    blocked = await session.scalar(
                        text(
                            "SELECT EXISTS (SELECT FROM pg_stat_activity "
                            "WHERE datname = current_database() AND wait_event_type = 'Lock' "
                            "AND query LIKE 'INSERT INTO review_import_receipts%')"
                        )
                    )
                if blocked:
                    break
                await asyncio.sleep(0.01)
    finally:
        release.set()
        responses = await asyncio.gather(*(task for task in (first, second) if task is not None))

    initial, concurrent = responses
    assert initial.status_code == 200
    if same_bytes:
        assert concurrent.status_code == 200 and concurrent.json() == initial.json()
    else:
        assert concurrent.status_code == 409
    async with api_database() as session:
        stored = (await session.scalars(select(Review))).one()
        assert stored.content == "First confirmation"
        assert await session.scalar(select(func.count()).select_from(ImportReceipt)) == 1


async def test_manual_labels_win_in_own_and_admin_lists(client, api_database, identities):
    _, owner = identities["owner"]
    _, admin = identities["admin"]
    created = await client.post(
        "/reviews", headers=owner, json={"review_text": "Project feedback", "module_type": "M01"}
    )
    review_id = created.json()["data"]["id"]
    detail_url = f"/admin/reviews/{review_id}/analysis"
    empty = (await client.get(detail_url, headers=admin)).json()["data"]
    assert empty == {
        "review_id": review_id,
        "sentiment": None,
        "topic": None,
        "sentiment_score": None,
        "topic_score": None,
        "model_name": None,
        "model_version": None,
        "keywords": [],
    }

    async with api_database.begin() as session:
        await save_prediction(
            SqlAlchemyReviewRepository(session),
            review_id,
            "lecturer",
            "negative",
            -0.9,
            "v1",
            [("old term", 0.8)],
        )
    patched = await client.patch(
        f"/admin/reviews/{review_id}",
        headers=admin,
        json={"sentiment": "positive", "topic": "curriculum"},
    )
    assert patched.status_code == 200
    assert (await client.get("/reviews/me", headers=owner)).json()["data"] == [
        patched.json()["data"]
    ]
    assert (await client.get("/admin/reviews", headers=admin)).json()["data"] == [
        patched.json()["data"]
    ]
    assert (await client.get("/admin/reviews/urgent", headers=admin)).json()["data"] == []
    assert (await client.get("/admin/keywords/top", headers=admin)).json()["data"] == []
