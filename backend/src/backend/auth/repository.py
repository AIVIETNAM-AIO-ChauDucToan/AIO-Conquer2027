from abc import abstractmethod

from sqlalchemy import select, update

from backend.auth.models import User
from backend.core.repository import BaseRepository, SqlAlchemyRepository


class UserRepository(BaseRepository[User, int]):
    @abstractmethod
    async def find_by_email(self, email: str) -> User | None: ...

    @abstractmethod
    async def find_by_username(self, username: str) -> User | None: ...

    @abstractmethod
    async def update_password_hash(self, user_id: int, password_hash: str) -> bool: ...


class SqlAlchemyUserRepository(SqlAlchemyRepository[User, int], UserRepository):
    model = User

    async def find_by_email(self, email: str) -> User | None:
        return await self.session.scalar(select(User).where(User.email == email))

    async def find_by_username(self, username: str) -> User | None:
        return await self.session.scalar(select(User).where(User.username == username))

    async def update_password_hash(self, user_id: int, password_hash: str) -> bool:
        stmt = update(User).where(User.id == user_id).values(password_hash=password_hash)
        return (await self.session.execute(stmt)).rowcount == 1
