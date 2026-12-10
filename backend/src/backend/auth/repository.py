from abc import abstractmethod
from datetime import datetime

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from backend.auth.models import AuthSession, User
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


class AuthSessionRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    def add(self, auth_session: AuthSession) -> None:
        self.session.add(auth_session)

    async def user_for_access(self, digest: str, now: datetime) -> User | None:
        stmt = (
            select(User)
            .join(AuthSession)
            .where(
                AuthSession.access_digest == digest,
                AuthSession.access_expires_at > now,
                AuthSession.refresh_expires_at > now,
            )
        )
        return await self.session.scalar(stmt)

    async def rotate(
        self,
        old_refresh_digest: str,
        access_digest: str,
        refresh_digest: str,
        access_expires_at: datetime,
        now: datetime,
    ) -> tuple[User, datetime] | None:
        # Replacing the refresh digest and selecting its owner happen in one transaction.
        stmt = (
            update(AuthSession)
            .where(
                AuthSession.refresh_digest == old_refresh_digest,
                AuthSession.refresh_expires_at > now,
            )
            .values(
                access_digest=access_digest,
                refresh_digest=refresh_digest,
                access_expires_at=access_expires_at,
            )
            .returning(AuthSession.user_id, AuthSession.refresh_expires_at)
        )
        updated = (await self.session.execute(stmt)).one_or_none()
        if updated is None:
            return None
        user = await self.session.get(User, updated.user_id)
        return (user, updated.refresh_expires_at) if user else None

    async def revoke(self, digest: str, now: datetime) -> bool:
        stmt = delete(AuthSession).where(
            AuthSession.refresh_digest == digest, AuthSession.refresh_expires_at > now
        )
        return (await self.session.execute(stmt)).rowcount == 1
