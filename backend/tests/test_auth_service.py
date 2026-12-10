import pytest

from backend.auth.repository import UserRepository
from backend.auth.service import UserConflict, authenticate_user, register_user
from backend.core.repository import DuplicateRecordError


class FakeUserRepository(UserRepository):
    def __init__(self):
        self.records = {}

    async def save(self, entity):
        if await self.find_by_email(entity.email) or await self.find_by_username(entity.username):
            raise DuplicateRecordError()
        entity.id = len(self.records) + 1
        self.records[entity.id] = entity
        return entity

    async def get_by_id(self, entity_id):
        return self.records.get(entity_id)

    async def list(self, *, limit=100, offset=0):
        return list(self.records.values())[offset : offset + limit]

    async def delete_by_id(self, entity_id):
        return self.records.pop(entity_id, None) is not None

    async def find_by_email(self, email):
        return next((u for u in self.records.values() if u.email == email), None)

    async def find_by_username(self, username):
        return next((u for u in self.records.values() if u.username == username), None)

    async def update_password_hash(self, user_id, password_hash):
        user = await self.get_by_id(user_id)
        if user is None:
            return False
        user.password_hash = password_hash
        return True


async def test_auth_service_without_database():
    users = FakeUserRepository()
    public = await register_user(users, "alice", "alice@example.com", "example password")
    assert public.role == "user"
    assert "password_hash" not in public.model_dump()
    assert await authenticate_user(users, "alice@EXAMPLE.COM", "example password") == public
    assert await authenticate_user(users, "missing@example.com", "example password") is None
    with pytest.raises(UserConflict):
        await register_user(users, "alice", "other@example.com", "example password")
