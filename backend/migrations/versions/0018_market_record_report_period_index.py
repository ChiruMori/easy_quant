"""为财报版本去重增加可索引的报告期列，无外键。"""

from alembic import op

revision = "0018_report_period_index"
down_revision = "0017_market_record_pit_index"
branch_labels = None
depends_on = None


def upgrade():
    connection = op.get_bind()
    column = connection.exec_driver_sql(
        "SELECT generation_expression FROM information_schema.columns "
        "WHERE table_schema = DATABASE() AND table_name = 'market_records' "
        "AND column_name = 'report_period'"
    ).first()
    index_exists = connection.exec_driver_sql(
        "SELECT 1 FROM information_schema.statistics "
        "WHERE table_schema = DATABASE() AND table_name = 'market_records' "
        "AND index_name = 'ix_market_records_dataset_period_symbol' LIMIT 1"
    ).first()
    if column and "JSON_VALID" not in str(column[0]).upper():
        if index_exists:
            op.execute(
                "ALTER TABLE market_records DROP INDEX ix_market_records_dataset_period_symbol, "
                "ALGORITHM=INPLACE, LOCK=NONE"
            )
        op.execute("ALTER TABLE market_records DROP COLUMN report_period, ALGORITHM=INSTANT")
        column = None
        index_exists = None
    if not column:
        op.execute(
            "ALTER TABLE market_records ADD COLUMN report_period VARCHAR(10) "
            "GENERATED ALWAYS AS "
            "(NULLIF(JSON_UNQUOTE(JSON_EXTRACT("
            "IF(JSON_VALID(payload_json), payload_json, '{}'), '$.report_period')), 'null')) "
            "VIRTUAL, ALGORITHM=INSTANT"
        )
    if column and index_exists is None:
        index_exists = connection.exec_driver_sql(
            "SELECT 1 FROM information_schema.statistics "
            "WHERE table_schema = DATABASE() AND table_name = 'market_records' "
            "AND index_name = 'ix_market_records_dataset_period_symbol' LIMIT 1"
        ).first()
    if not index_exists:
        op.execute(
            "ALTER TABLE market_records ADD INDEX ix_market_records_dataset_period_symbol "
            "(dataset_key, report_period, symbol), ALGORITHM=INPLACE, LOCK=NONE"
        )


def downgrade():
    op.execute(
        "ALTER TABLE market_records DROP INDEX ix_market_records_dataset_period_symbol, "
        "ALGORITHM=INPLACE, LOCK=NONE"
    )
    op.execute("ALTER TABLE market_records DROP COLUMN report_period, ALGORITHM=INSTANT")
