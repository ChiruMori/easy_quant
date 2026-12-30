import sys
from collections import defaultdict
from datetime import date, datetime, timedelta
from itertools import groupby
from uuid import uuid4
from zoneinfo import ZoneInfo

from easy_quant.domain.market_data.strength import (
    SOURCES,
    composite,
    dividend_yield,
    financial_metrics,
    stock_symbol,
)
from easy_quant.domain.market_data.watch import defaults, parse, patterns, rank


def configs(store):
    data = defaults()
    for row in store.list_records("watch-config"):
        original = data.get(row["id"])
        if original and original["rule"] == row.get("rule") and not row.get("custom_example"):
            previous = row.get("example", "")
            key, condition = original["rule"].split("return ")[1].split(", ")
            old_desc = original["description"].split("，按申万行业")[0].removesuffix("。")
            if previous in (
                f"result = context.factor('technical.{key.lower()}', symbol=code)\n# {condition}",
                f"# {old_desc}\n# {condition}",
            ):
                row = {**row, "example": original["example"]}
        data[row["id"]] = row
    return {k: v for k, v in data.items() if not v.get("deleted")}


def put(store, kind, key, uid, now, **fields):
    store.upsert_records(
        "watch-" + kind, [dict(record_key=key, symbol=uid, available_at=now.isoformat(), **fields)]
    )


def prepare(store, now, dynamic):
    from easy_quant.application.services.watch_rules import evaluate_batch

    batch = {}
    outputs = {uid: {} for uid in dynamic}

    def flush():
        for uid, rule in dynamic.items():
            if batch:
                outputs[uid].update(evaluate_batch(rule, now, batch, boards, store))
        batch.clear()

    boards = {
        r["symbol"]: r
        for r in store.list_records("board-members", as_of=now)
        if stock_symbol(r["symbol"]) and r.get("day") and "1" in r["metrics"]
    }
    if not boards:
        raise ValueError("请先同步板块行情")
    day = max(r["day"] for r in boards.values())
    end = date.fromisoformat(day)
    rows = {
        s: {k: float(v) for k, v in r["metrics"].items()}
        for s, r in boards.items()
        if r["day"] == day
    }
    industries = {}
    for item in sorted(
        store.list_records("sw-industry-memberships", as_of=now), key=lambda r: r["available_at"]
    ):
        industries[item["symbol"]] = item.get("industry_code")
    rank(rows, industries)
    for dataset in sorted({d for d, _ in SOURCES.values()}):
        reports = defaultdict(list)
        for row in store.watch_reports(dataset, now):
            if row["symbol"] in rows:
                reports[row["symbol"]].append(
                    {
                        k: row.get(k)
                        for k in (
                            "available_at",
                            "report_period",
                            "roe",
                            "market_cap",
                            "pe_ratio",
                            "pb_ratio",
                            "profit_growth",
                            "holder_change_ratio",
                            "total_assets",
                            "total_liabilities",
                        )
                    }
                )
        for symbol, items in reports.items():
            rows[symbol].update(financial_metrics(dataset, items))
        reports.clear()
    for metrics in rows.values():
        metrics.update(composite(metrics))
    plans = defaultdict(list)
    for item in store.watch_reports("dividend-plans", now):
        if item.get("ex_dividend_date"):
            plans[item["symbol"]].append(
                {
                    k: item.get(k)
                    for k in (
                        "available_at",
                        "ex_dividend_date",
                        "record_date",
                        "cash_per_ten_shares",
                    )
                }
            )
    bars = store.iter_snapshot_bars(end - timedelta(days=400), end)
    for symbol, group in groupby(bars, key=lambda b: b["symbol"]):
        if symbol not in rows:
            continue
        history = []
        raw = []
        for b in group:
            stamp = datetime.fromisoformat(b["available_at"])
            if (stamp if stamp.tzinfo else stamp.replace(tzinfo=now.tzinfo)) > now:
                continue
            if (
                all(b.get(k) and float(b[k]) > 0 for k in ("close", "high", "low"))
                and b.get("volume") is not None
            ):
                if dynamic:
                    raw.append(b)
                history.append(
                    (
                        b["trading_day"],
                        tuple(float(b[k]) for k in ("close", "high", "low", "volume")),
                    )
                )
        if dynamic:
            batch[symbol] = raw[-250:]
            if len(batch) >= 120:
                flush()
        if history and history[-1][0] == day:
            rows[symbol].update(patterns([p for _, p in history]))
            dy = dividend_yield(plans[symbol], end, history[-1][1][0], 365)
            if dy is not None:
                rows[symbol]["DY_TTM"] = dy
    flush()
    store.upsert_records(
        "watch-input",
        [
            dict(record_key=s, symbol=s, available_at=now.isoformat(), metrics=r, day=day)
            for s, r in rows.items()
        ],
    )
    return day, rows, outputs


def run(store, now, ids=None):
    selected = [
        c for uid, c in configs(store).items() if c["enabled"] and (ids is None or uid in ids)
    ]
    if not selected:
        return
    dynamic = {c["id"]: c["rule"] for c in selected if "context." in c["rule"]}
    day, rows, outputs = prepare(store, now, dynamic)
    for cfg in selected:
        uid = cfg["id"]
        evaluate = None if uid in dynamic else parse(cfg["rule"])
        hits = {}
        for s, r in rows.items():
            try:
                value, ok = evaluate(r) if evaluate else outputs[uid][s]
            except KeyError:
                continue
            if ok:
                hits[s] = value
        key = uuid4().hex
        pairs = list(hits.items())
        for i in range(0, len(hits), 300):
            put(
                store,
                "hits",
                key + "-" + str(i),
                uid,
                now,
                batch=key,
                values=dict(pairs[i : i + 300]),
            )
        put(
            store,
            "runs",
            key,
            uid,
            now,
            day=day,
            count=len(hits),
            revision=cfg.get("revision", cfg.get("available_at")),
        )
        cutoff = (date.fromisoformat(day) - timedelta(days=cfg["days"] - 1)).isoformat()
        expired = {
            r["record_key"] for r in store.list_records("watch-runs", uid) if r["day"] < cutoff
        }
        remove(store, uid, expired)


def remove(store, uid, batches):
    if batches:
        store.remove_watch_records(
            "watch-hits",
            [
                r["record_key"]
                for r in store.list_records("watch-hits", uid)
                if r["batch"] in batches
            ],
        )
        store.remove_watch_records("watch-runs", list(batches))


def main():
    from easy_quant.bootstrap import build_container

    app = build_container()
    now = app.authentication.clock.now().astimezone(ZoneInfo("Asia/Shanghai"))
    run(app.market_data, now, sys.argv[1:] or None)
    if app.database_session is not None:
        app.database_session.commit()


if __name__ == "__main__":
    main()


def ensure_watch_schedule(schedules, now):
    from datetime import timedelta
    from zoneinfo import ZoneInfo

    key = "schedule-indicator-watch"
    if key not in schedules:
        at = now.astimezone(ZoneInfo("Asia/Shanghai")).replace(
            hour=23, minute=35, second=0, microsecond=0
        )
        if at <= now:
            at += timedelta(days=1)
        schedules[key] = dict(
            id=key,
            task_type="indicator-watch",
            schedule_kind="cron",
            schedule_expression="35 23 * * *",
            timezone="Asia/Shanghai",
            configuration={},
            enabled=True,
            next_run_at=at.isoformat(),
        )


def register_watch(registry, container):
    def execute(job):
        ids = job.payload.get("ids")
        if ids is not None and (
            not isinstance(ids, list) or not all(isinstance(i, str) for i in ids)
        ):
            raise ValueError("观测编号必须为列表")
        run(
            container.market_data,
            container.authentication.clock.now().astimezone(ZoneInfo("Asia/Shanghai")),
            ids,
        )
        if container.database_session is not None:
            container.database_session.commit()
        return {"completed": True}

    registry.register("indicator-watch", execute)
