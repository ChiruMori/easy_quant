"""首次按计入日重建；此后只在观察到变更时追加，避免追溯改写。"""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo


def industry_changes(events, existing, fetched_at):
    sh = ZoneInfo("Asia/Shanghai")
    now = fetched_at.astimezone(sh)
    existing_latest = {}
    initialized = set()
    for r in sorted(existing, key=lambda x: datetime.fromisoformat(x["available_at"])):
        symbol = r["symbol"]
        existing_latest[symbol] = r
        if r.get("effective_date"):
            initialized.add(symbol)
    latest = {}
    result = []
    for e in sorted(events, key=lambda x: x["effective_date"]):
        symbol = e["symbol"]
        effective = datetime.fromisoformat(e["effective_date"]).replace(tzinfo=sh)
        visible = effective + timedelta(days=1)
        if visible > now:
            continue
        if symbol not in initialized and (not initialized or symbol in existing_latest):
            result.append(
                {
                    **e,
                    "record_key": f"sw:{symbol}:{e['effective_date']}",
                    "available_at": visible.isoformat(),
                    "availability_basis": "effective_date_reconstruction",
                    "source": "swsresearch",
                }
            )
        latest[symbol] = e
    for symbol, e in latest.items():
        prior = existing_latest.get(symbol)
        if (prior is None and not initialized) or (
            prior and all(prior.get(k) == v for k, v in e.items())
        ):
            continue
        if prior and prior.get("effective_date", "") > e["effective_date"]:
            raise ValueError("申万文件缺少已采集的最新变更")
        result.append(
            {
                **e,
                "record_key": f"sw:{symbol}:{now.isoformat()}",
                "available_at": now.isoformat(),
                "availability_basis": "observed",
                "source": "swsresearch",
            }
        )
    return result
