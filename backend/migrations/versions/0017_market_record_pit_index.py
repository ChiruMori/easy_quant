"""为按数据集和决策时点的PIT预检增加覆盖索引。"""

from alembic import op

revision = "0017_market_record_pit_index"
down_revision = "0016_factor_statistics"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(
        "ALTER TABLE market_records ADD INDEX ix_market_records_dataset_at "
        "(dataset_key, available_at), ALGORITHM=INPLACE, LOCK=NONE"
    )


def downgrade():
    op.execute(
        "ALTER TABLE market_records DROP INDEX ix_market_records_dataset_at, "
        "ALGORITHM=INPLACE, LOCK=NONE"
    )
