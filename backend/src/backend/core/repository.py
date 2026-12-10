from abc import ABC, abstractmethod
from contextlib import asynccontextmanager
from typing import TypeVar

from sqlalchemy import delete, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

T = TypeVar("T")
ID = TypeVar("ID")


class DuplicateRecordError(Exception):
    """A repository write violated a uniqueness constraint."""


@asynccontextmanager
async def savepoint(session: AsyncSession):
    try:
        async with session.begin_nested():
            yield
    except IntegrityError as exc:
        error = exc.orig
        if (
            getattr(error, "sqlstate", None) == "23505"
            or error.args[:1] == (1062,)
            or str(error).startswith("UNIQUE constraint failed:")
        ):
            raise DuplicateRecordError("Duplicate record") from exc
        raise


class BaseRepository[T, ID](ABC):
    @abstractmethod
    async def get_by_id(self, entity_id: ID) -> T | None: ...

    @abstractmethod
    async def list(self, *, limit: int = 100, offset: int = 0) -> list[T]: ...

    @abstractmethod
    async def save(self, entity: T) -> T: ...

    @abstractmethod
    async def delete_by_id(self, entity_id: ID) -> bool: ...


class SqlAlchemyRepository(BaseRepository[T, ID]):
    model: type[T]

    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_by_id(self, entity_id: ID) -> T | None:
        (pk,) = inspect(self.model).primary_key
        return await self.session.scalar(select(self.model).where(pk == entity_id))

    async def list(self, *, limit: int = 100, offset: int = 0) -> list[T]:
        stmt = (
            select(self.model)
            .order_by(*inspect(self.model).primary_key)
            .limit(limit)
            .offset(offset)
        )
        return list(await self.session.scalars(stmt))

    async def save(self, entity: T) -> T:
        # begin_nested() flushes tracked changes before opening its savepoint.
        # Attach this write inside it, including edits to an already loaded row.
        if entity in self.session:
            self.session.expunge(entity)
        async with savepoint(self.session):
            self.session.add(entity)
            await self.session.flush()
            await self.session.refresh(entity)
        return entity

    async def delete_by_id(self, entity_id: ID) -> bool:
        (pk,) = inspect(self.model).primary_key
        result = await self.session.execute(delete(self.model).where(pk == entity_id))
        return result.rowcount == 1
