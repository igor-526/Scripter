from pydantic import Field

from .base import Entity, SoftDeleteMixin, TimeStampMixin


class Script(Entity, TimeStampMixin, SoftDeleteMixin):
    script_file_name: str = Field(...)
    script_name: str | None = Field(...)
    script_description: str | None = Field(...)
    version: str = Field(...)
    content_hash: str = Field(...)
