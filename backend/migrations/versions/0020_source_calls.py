"""按数据集和来源记录累计调用，保留最近一次完成时间。"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.mysql import DATETIME

revision = "0020_source_calls"
down_revision = "0019_index_maintenance"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "market_source_calls",
        sa.Column("dataset", sa.String(96), primary_key=True),
        sa.Column("source", sa.String(96), primary_key=True),
        sa.Column("calls", sa.BigInteger, nullable=False),
        sa.Column("successes", sa.BigInteger, nullable=False),
        sa.Column("last_success", sa.Boolean, nullable=False),
        sa.Column("finished_at", DATETIME(fsp=6), nullable=False),
    )


def downgrade():
    op.drop_table("market_source_calls")
