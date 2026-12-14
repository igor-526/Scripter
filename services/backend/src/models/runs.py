from sqlalchemy import CheckConstraint, Column, DateTime, ForeignKey, Index, Integer, Table, Text, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID

from utils.basemodel import metadata, uuid_pk

script_schedules = Table(
    "script_schedules",
    metadata,
    uuid_pk(),
    Column("script_id", UUID, ForeignKey("scripts.id"), nullable=False, index=True),
    Column("days_of_month", ARRAY(Integer)),
    Column("days_of_week", ARRAY(Integer)),
    Column("hours", ARRAY(Integer)),
    Column("minutes", ARRAY(Integer)),
    Column("cooldown_minutes", Integer, nullable=False),
    CheckConstraint("cooldown_minutes >= 0", name="ck_script_schedules_cooldown"),
)

script_runs = Table(
    "script_runs",
    metadata,
    Column("task_id", UUID, primary_key=True),
    Column("script_id", UUID, ForeignKey("scripts.id"), nullable=False),
    Column("script_name", Text, nullable=False),
    Column("trigger", Text, nullable=False),
    Column("status", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("scheduled_for", DateTime(timezone=True)),
    Column("started_at", DateTime(timezone=True)),
    Column("finished_at", DateTime(timezone=True)),
    Column("result", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("cooldown_minutes", Integer),
    Column("published_at", DateTime(timezone=True)),
    Column("lease_id", UUID),
    Column("lease_until", DateTime(timezone=True)),
    CheckConstraint(
        "(trigger = 'manual' AND scheduled_for IS NULL AND cooldown_minutes IS NULL) OR "
        "(trigger = 'scheduled' AND scheduled_for IS NOT NULL AND cooldown_minutes IS NOT NULL "
        "AND cooldown_minutes >= 0)",
        name="ck_script_runs_trigger",
    ),
    CheckConstraint(
        "(status = 'queued' AND started_at IS NULL AND finished_at IS NULL) OR "
        "(status = 'running' AND started_at IS NOT NULL AND finished_at IS NULL) OR "
        "(status = 'success' AND started_at IS NOT NULL AND finished_at IS NOT NULL) OR "
        "(status = 'error' AND finished_at IS NOT NULL) OR "
        "(status = 'skipped' AND trigger = 'scheduled' AND started_at IS NULL AND finished_at IS NOT NULL)",
        name="ck_script_runs_status",
    ),
    CheckConstraint(
        "(started_at IS NULL OR started_at >= created_at) AND "
        "(finished_at IS NULL OR finished_at >= coalesce(started_at, created_at))",
        name="ck_script_runs_times",
    ),
    CheckConstraint(
        "jsonb_typeof(result) = 'object' AND (status = 'success' OR result = '{}'::jsonb)",
        name="ck_script_runs_result",
    ),
)

scheduled_only = text("trigger = 'scheduled'")
pending_publication = text("trigger = 'scheduled' AND status = 'queued' AND published_at IS NULL")
Index(
    "uq_script_runs_slot",
    script_runs.c.script_id,
    script_runs.c.scheduled_for,
    unique=True,
    postgresql_where=scheduled_only,
)
Index("ix_script_runs_history", script_runs.c.script_id, script_runs.c.created_at.desc(), script_runs.c.task_id.desc())
Index(
    "ix_script_runs_latest_start",
    script_runs.c.script_id,
    script_runs.c.started_at.desc(),
    postgresql_where=script_runs.c.started_at.is_not(None),
)
Index(
    "ix_script_runs_unpublished", script_runs.c.created_at, script_runs.c.task_id, postgresql_where=pending_publication
)
