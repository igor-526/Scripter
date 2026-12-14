from datetime import UTC, datetime
from uuid import UUID, uuid4

from pydantic import BaseModel, Field


class Entity(BaseModel):
    id: UUID = Field(default_factory=uuid4)


class SoftDeleteMixin(BaseModel):
    """Миксин для soft delete (is_deleted + deleted_at)."""

    is_deleted: bool = Field(default=False)
    deleted_at: datetime | None = Field(default=None)


class TimeStampMixin(BaseModel):
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime | None = None
