"""将管理员核验与原始发布分开保存，仅在当前行情展示中应用。"""

import re
from collections import defaultdict
from datetime import date
from decimal import Decimal

from easy_quant.application.services.corporate_actions import identity
from easy_quant.domain.market_data.research_actions import TDX_PRICE_DATASET
from easy_quant.domain.shared.errors import StateConflictError, ValidationError

REVIEWS = "tdx-price-reviews"


def queue(store, symbol=None, publications=None):
    chart = publications is not None
    if publications is None:
        publications = store.list_records(TDX_PRICE_DATASET, symbol)
    pubs = {
        p["symbol"]: p
        for p in publications
        if p.get("record_kind") == "tdx_price_publication" and p.get("issues")
    }
    if not pubs:
        return []
    history = defaultdict(list)
    for row in store.list_records(REVIEWS, symbol):
        history[row["symbol"], row["ex_date"]].append(row)
    if chart and not history:
        return []
    contexts = store.price_event_contexts(
        {s: [date.fromisoformat(i["ex_date"]) for i in p["issues"]] for s, p in pubs.items()},
        {s: date.fromisoformat(p["start_day"]) for s, p in pubs.items()},
        max(date.fromisoformat(p["end_day"]) for p in pubs.values()),
    )
    names = {} if symbol else {i["symbol"]: i.get("name", "") for i in store.list_instruments()}
    items = []
    for s, p in pubs.items():
        for issue in p["issues"]:
            day = issue["ex_date"]
            prev = max(
                (r for r in contexts.get(s, []) if str(r["trading_day"]) < day),
                key=lambda r: str(r["trading_day"]),
                default={},
            )
            close = (
                str(prev["close"])
                if prev.get("adjustment") == "none" and Decimal(str(prev["close"])) > 0
                else None
            )
            base = dict(
                symbol=s,
                issue=issue,
                conversion_input=p.get("conversion_input"),
                previous_day=str(prev.get("trading_day", "")),
                previous_close=close,
            )
            fingerprint = identity(base)
            logs = sorted(history[s, day], key=lambda r: r["sequence"], reverse=True)
            last = logs[0] if logs else {}
            status = "pending"
            if last and last["method"] != "reopen":
                status = "verified" if close and last["fingerprint"] == fingerprint else "stale"
            items.append(
                dict(
                    **base,
                    name=names.get(s, ""),
                    status=status,
                    history=logs,
                    fingerprint=fingerprint,
                    revision=identity(dict(source=fingerprint, last=last.get("record_key"))),
                )
            )
    return sorted(items, key=lambda i: i["issue"]["ex_date"], reverse=True)


def save_review(store, payload, actor, now):
    if not isinstance(payload, dict) or not re.fullmatch(
        r"[0-9]{6}", str(payload.get("symbol", ""))
    ):
        raise ValidationError("请选择有效股票")
    item = next(
        (
            i
            for i in queue(store, str(payload["symbol"]))
            if i["issue"]["ex_date"] == payload.get("ex_date")
            and i["revision"] == payload.get("revision")
        ),
        None,
    )
    if not item:
        raise StateConflictError("事件或核验记录已更新，请刷新后重试")
    method = payload.get("method")
    evidence = payload.get("evidence")
    if not isinstance(evidence, str) or not 4 <= len(evidence.strip()) <= 300:
        raise ValidationError("请填写公告标题、编号或撤销理由（4 至 300 字）")
    reference = notice = None
    if method == "reopen":
        if item["status"] == "pending":
            raise ValidationError("事件尚未核验")
    elif method in ("unchanged", "reference"):
        try:
            notice = date.fromisoformat(str(payload.get("notice_date")))
        except ValueError as error:
            raise ValidationError("请输入公告日期") from error
        if (
            notice > now.date()
            or date.fromisoformat(payload["ex_date"]) > now.date()
            or not item["previous_close"]
        ):
            raise ValidationError("需有原始前收盘价，且公告和事件均已发生")
        reference = (
            item["previous_close"] if method == "unchanged" else str(payload.get("reference_price"))
        )
        if not re.fullmatch(r"[0-9]{1,8}(?:\.[0-9]{1,10})?", reference) or Decimal(reference) <= 0:
            raise ValidationError("请输入正数参考价，最多 8 位整数、10 位小数")
    else:
        raise ValidationError("请选择核验结论")
    record = dict(
        symbol=item["symbol"],
        ex_date=payload["ex_date"],
        method=method,
        evidence=evidence.strip(),
        notice_date=notice.isoformat() if notice else None,
        reference_price=reference,
        previous_close=item["previous_close"],
        previous_day=item["previous_day"],
        available_at=now.isoformat(),
        actor_id=actor,
        sequence=len(item["history"]) + 1,
        fingerprint=item["fingerprint"],
    )
    store.upsert_records(REVIEWS, [{**record, "record_key": identity(record)}])


def chart_records(store, symbol, records: list[dict]) -> list[dict]:
    items = queue(store, symbol, records)
    verified = {i["issue"]["ex_date"]: i["history"][0] for i in items if i["status"] == "verified"}
    if not verified:
        return records
    result = []
    for p in records:
        if p.get("record_kind") != "tdx_price_publication" or p["symbol"] != symbol:
            result.append(p)
            continue
        events = list(p["events"])
        for day, r in verified.items():
            if r["method"] == "reference" and not any(e["ex_date"] == day for e in events):
                events.append(
                    dict(
                        symbol=symbol,
                        ex_date=day,
                        event_id=f"{symbol}:{day}",
                        record_key=r["record_key"],
                        previous_close=r["previous_close"],
                        reference_price=r["reference_price"],
                        price_ratio=str(
                            Decimal(r["reference_price"]) / Decimal(r["previous_close"])
                        ),
                        share_multiplier="1",
                        cash_per_share="0",
                        rights_ratio="0",
                        rights_price="0",
                    )
                )
        result.append(
            {
                **p,
                "events": sorted(events, key=lambda e: e["ex_date"]),
                "issues": [i for i in p["issues"] if i["ex_date"] not in verified],
            }
        )
    return result
