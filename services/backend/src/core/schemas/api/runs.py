from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ScheduleIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    days_of_month: Annotated[list[Annotated[int, Field(strict=True, ge=1, le=31)]], Field(min_length=1)] | None = None
    days_of_week: Annotated[list[Annotated[int, Field(strict=True, ge=1, le=7)]], Field(min_length=1)] | None = None
    hours: Annotated[list[Annotated[int, Field(strict=True, ge=0, le=23)]], Field(min_length=1)] | None = None
    minutes: Annotated[list[Annotated[int, Field(strict=True, ge=0, le=59)]], Field(min_length=1)] | None = None
    cooldown_minutes: Annotated[int, Field(strict=True, ge=0, le=2147483647)] = 0

    @field_validator("days_of_month", "days_of_week", "hours", "minutes")
    @classmethod
    def unique_values(cls, values: list[int] | None) -> list[int] | None:
        if values is not None and len(set(values)) != len(values):
            raise ValueError("Значения должны быть уникальными")
        return values

    def matches(self, slot: datetime) -> bool:
        return all(
            values is None or actual in values
            for actual, values in (
                (slot.day, self.days_of_month),
                (slot.isoweekday(), self.days_of_week),
                (slot.hour, self.hours),
                (slot.minute, self.minutes),
            )
        )


class ScheduleOut(ScheduleIn):
    id: UUID
    script_id: UUID


class RunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    task_id: UUID
    script_id: UUID
    script_name: str
    trigger: Literal["manual", "scheduled"]
    status: Literal["queued", "running", "success", "error", "skipped"]
    created_at: datetime
    scheduled_for: datetime | None
    started_at: datetime | None
    finished_at: datetime | None
    result: dict[str, Any]
