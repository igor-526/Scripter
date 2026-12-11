from datetime import datetime

from pydantic import Field

from core.schemas.baseschema import BaseSchema


class ScriptOutDto(BaseSchema):
    """DTO для вывода скрипта."""

    file_name: str = Field(..., description="Название файла скрипта")
    script_name: str | None = Field(None, description="Название скрипта")
    description: str | None = Field(None, description="Описание скрипта")
    is_active: bool = Field(..., description="Активен ли скрипт")
    created_at: datetime | None = Field(None, description="Дата обнаружения скрипта")
