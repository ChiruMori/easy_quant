import sys
from datetime import date, datetime, timedelta
from itertools import groupby
from uuid import uuid4
from zoneinfo import ZoneInfo

from easy_quant.domain.market_data.watch import defaults, parse, patterns, rank


def configs(store):
    data = defaults()
    for row in store.list_records("watch-config"):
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
                outputs[uid].update(evaluate_batch(rule, now, batch, boards))
        batch.clear()

    boards = {
        r["symbol"]: r
        for r in store.list_records("board-members", as_of=now)
        if r.get("day") and "1" in r["metrics"]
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
    start = (end - timedelta(days=365)).isoformat()
    cash = {}
    for item in sorted(
        store.list_records("dividend-plans", as_of=now), key=lambda r: r["available_at"]
    ):
        ex = item.get("ex_dividend_date") or ""
        if (
            start < ex <= day
            and item.get("record_date")
            and item.get("cash_per_ten_shares") is not None
        ):
            cash.setdefault(item["symbol"], {})[ex] = float(item["cash_per_ten_shares"])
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
            if symbol in cash:
                rows[symbol]["DY_TTM"] = sum(cash[symbol].values()) * 10 / history[-1][1][0]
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
        for i in range(0, len(hits), 300):
            put(
                store,
                "hits",
                key + "-" + str(i),
                uid,
                now,
                batch=key,
                values=dict(list(hits.items())[i : i + 300]),
            )
        put(
            store, "runs", key, uid, now, day=day, count=len(hits), revision=cfg.get("available_at")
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
