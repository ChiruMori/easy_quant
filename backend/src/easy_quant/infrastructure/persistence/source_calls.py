"""独立短事务，避免采集失败或重试回滚统计。"""

import logging

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError


class SourceCalls:
    def __init__(self, factory):
        self.factory = factory

    def record(self, dataset: str, source: str, success: bool):
        try:
            with self.factory.begin() as session:
                session.execute(
                    text("""
                    INSERT INTO market_source_calls
                        (dataset,source,calls,successes,last_success,finished_at)
                    VALUES (:dataset,:source,1,:ok,:ok,UTC_TIMESTAMP(6))
                    ON DUPLICATE KEY UPDATE calls=calls+1, successes=successes+:ok,
                    last_success=IF(finished_at<=VALUES(finished_at),:ok,last_success),
                    finished_at=GREATEST(finished_at,VALUES(finished_at))
                """),
                    dict(dataset=dataset, source=source, ok=int(success)),
                )
        except SQLAlchemyError:
            logging.getLogger(__name__).warning("来源统计写入失败")

    def snapshot(self):
        with self.factory() as session:
            return [
                dict(row)
                for row in session.execute(
                    text("""
                SELECT dataset,source,calls,successes,last_success FROM market_source_calls
                ORDER BY finished_at DESC,source
            """)
                ).mappings()
            ]
