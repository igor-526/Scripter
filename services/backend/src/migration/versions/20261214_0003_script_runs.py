from alembic import op

revision = "20261214_0003"
down_revision = "20261214_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE script_schedules (
            id uuid PRIMARY KEY,
            script_id uuid NOT NULL REFERENCES scripts(id),
            days_of_month integer[], days_of_week integer[], hours integer[], minutes integer[],
            cooldown_minutes integer NOT NULL,
            CONSTRAINT ck_script_schedules_cooldown CHECK (cooldown_minutes >= 0)
        )
    """)
    op.execute("CREATE INDEX ix_script_schedules_script_id ON script_schedules (script_id)")
    op.execute("""
        CREATE TABLE script_runs (
            task_id uuid PRIMARY KEY,
            script_id uuid NOT NULL REFERENCES scripts(id),
            script_name text NOT NULL,
            trigger text NOT NULL,
            status text NOT NULL,
            created_at timestamptz NOT NULL,
            scheduled_for timestamptz, started_at timestamptz, finished_at timestamptz,
            result jsonb NOT NULL DEFAULT '{}'::jsonb,
            cooldown_minutes integer, published_at timestamptz, lease_id uuid, lease_until timestamptz,
            CONSTRAINT ck_script_runs_trigger CHECK (
                (trigger = 'manual' AND scheduled_for IS NULL AND cooldown_minutes IS NULL) OR
                (trigger = 'scheduled' AND scheduled_for IS NOT NULL AND cooldown_minutes IS NOT NULL
                 AND cooldown_minutes >= 0)
            ),
            CONSTRAINT ck_script_runs_status CHECK (
                (status = 'queued' AND started_at IS NULL AND finished_at IS NULL) OR
                (status = 'running' AND started_at IS NOT NULL AND finished_at IS NULL) OR
                (status = 'success' AND started_at IS NOT NULL AND finished_at IS NOT NULL) OR
                (status = 'error' AND finished_at IS NOT NULL) OR
                (status = 'skipped' AND trigger = 'scheduled' AND started_at IS NULL AND finished_at IS NOT NULL)
            ),
            CONSTRAINT ck_script_runs_times CHECK (
                (started_at IS NULL OR started_at >= created_at) AND
                (finished_at IS NULL OR finished_at >= coalesce(started_at, created_at))
            ),
            CONSTRAINT ck_script_runs_result CHECK (
                jsonb_typeof(result) = 'object' AND (status = 'success' OR result = '{}'::jsonb)
            )
        )
    """)
    op.execute(
        "CREATE UNIQUE INDEX uq_script_runs_slot ON script_runs (script_id, scheduled_for) WHERE trigger = 'scheduled'"
    )
    op.execute("CREATE INDEX ix_script_runs_history ON script_runs (script_id, created_at DESC, task_id DESC)")
    op.execute(
        "CREATE INDEX ix_script_runs_latest_start ON script_runs (script_id, started_at DESC) "
        "WHERE started_at IS NOT NULL"
    )
    op.execute(
        "CREATE INDEX ix_script_runs_unpublished ON script_runs (created_at, task_id) "
        "WHERE trigger = 'scheduled' AND status = 'queued' AND published_at IS NULL"
    )


def downgrade() -> None:
    op.drop_table("script_runs")
    op.drop_table("script_schedules")
