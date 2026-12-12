from datetime import UTC, datetime

from sqlalchemy import select

from backend.auth.models import User
from backend.core.db import create_session_factory
from backend.reviews.models import AnalysisSource, Review, ReviewAnalysis
from backend.seed_demo import MEMBERS, read_split, seed_reviews


def test_padded_split_preserves_commas_and_quotes(tmp_path):
    split = tmp_path / "test.csv"
    split.write_text(
        "id   , source , origin , text_raw , sentiment , topic , sentiment_label , topic_label\n"
        'test_01, source , origin , "One, two, ""three"""  , 2 , 3 , positive , others\n',
        encoding="utf-8",
    )
    assert list(read_split(split, padded=True)) == [
        ("test_01", 'One, two, "three"', "positive", "others")
    ]


async def test_seed_rerun_preserves_review_and_member_accounts(postgres_engine):
    factory = create_session_factory(postgres_engine)
    row = {
        "seed_source_id": "test_01",
        "content": "One, two",
        "module_type": "M10",
        "created_at": datetime(2026, 9, 15, 1, 30, tzinfo=UTC),
        "sentiment": "positive",
        "topic": "others",
    }
    email = "owner@example.com"
    username = "owner"
    async with factory.begin() as session:
        owner = User(username=username, email=email, password_hash="unused-by-test")
        session.add(owner)
        await session.flush()
        owner_id = owner.id
        assert await seed_reviews(session, [row], email, username, "demo-password") == (5, 1)
        review = await session.scalar(select(Review))
        review_id = review.id
        member_ids = dict((await session.execute(select(User.email, User.id))).all())
        expected_members = set(MEMBERS.values()) | {email}
        assert set(member_ids) == expected_members

    async with factory.begin() as session:
        assert await seed_reviews(session, [row], email, username, None) == (0, 0)
        review = (await session.scalars(select(Review))).one()
        assert review.id == review_id
        assert review.user_id == owner_id
        analysis = (await session.scalars(select(ReviewAnalysis))).one()
        assert analysis.review_id == review_id
        assert analysis.run_id is None
        assert analysis.source == AnalysisSource.LEGACY
        for field, value in row.items():
            entity = analysis if field in {"topic", "sentiment"} else review
            assert getattr(entity, field) == value
        assert dict((await session.execute(select(User.email, User.id))).all()) == member_ids
