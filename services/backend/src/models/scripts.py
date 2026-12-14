from sqlalchemy import CheckConstraint, Column, SmallInteger, String, Table, Text

from utils.basemodel import metadata, soft_delete_columns, timestamp_columns, uuid_pk

scripts = Table(
    "scripts",
    metadata,
    uuid_pk(),
    *timestamp_columns(),
    *soft_delete_columns(),
    Column("script_file_name", Text, nullable=False, unique=True),
    Column("script_name", Text),
    Column("script_description", Text),
    Column("version", Text, nullable=False),
    Column("content_hash", String(64), nullable=False),
    CheckConstraint("version ~ '^[1-9][0-9]*$'", name="ck_scripts_version"),
)

script_catalog_state = Table(
    "script_catalog_state",
    metadata,
    Column("id", SmallInteger, primary_key=True),
    Column("snapshot_hash", String(64)),
    CheckConstraint("id = 1", name="ck_script_catalog_singleton"),
)
