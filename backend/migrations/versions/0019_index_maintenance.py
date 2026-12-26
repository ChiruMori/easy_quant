"""仅启用 0014 原始占位计划，保留自定义配置和已执行过的计划。"""

import json

import sqlalchemy as sa
from alembic import op

revision = "0019_index_maintenance"
down_revision = "0018_report_period_index"
branch_labels = None
depends_on = None


def upgrade():
    original = {
        "id": "schedule-index-daily-update",
        "task_type": "index-daily-update",
        "schedule_kind": "cron",
        "schedule_expression": "0 22 * * 1-5",
        "timezone": "Asia/Shanghai",
        "configuration": {},
        "enabled": False,
        "next_run_at": "1970-01-01T00:00:00+00:00",
    }
    op.get_bind().execute(
        sa.text("""UPDATE runtime_documents
    SET payload_json=:active WHERE namespace='schedules' AND `key`=:key
    AND payload_json=:original"""),
        {
            "key": original["id"],
            "original": json.dumps(original),
            "active": json.dumps({**original, "enabled": True}),
        },
    )


def downgrade():
    # 不覆盖升级后管理员调整的计划。
    pass
