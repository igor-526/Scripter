from collections.abc import Mapping
from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import Field

from core.schemas.baseschema import BaseSchema


class ScriptOutDto(BaseSchema):
    """DTO для вывода скрипта."""

    id: UUID
    file_name: str = Field(..., description="Название файла скрипта")
    script_name: str | None = Field(None, description="Название скрипта")
    description: str | None = Field(None, description="Описание скрипта")
    is_active: bool = Field(..., description="Активен ли скрипт")
    created_at: datetime = Field(..., description="Дата первого обнаружения скрипта")
    version: str


class ScriptRunOutDto(BaseSchema):
    task_id: str
    script_name: str
    started_at: datetime | None = None
    finished_at: datetime | None = None
    result: Mapping[str, Any] = Field(default_factory=dict)
