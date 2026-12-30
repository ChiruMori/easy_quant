from collections import defaultdict
from datetime import datetime
from statistics import fmean

from easy_quant.domain.market_data.strength import sctr_scores, stock_symbol


def metrics(bars, now):
    series = defaultdict(dict)
    days = set()
    for b in bars:
        stamp = datetime.fromisoformat(b["available_at"])
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=now.tzinfo)
        if stamp > now or float(b["close"]) <= 0:
            continue
        day = b["trading_day"]
        days.add(day)
        series[b["symbol"]][day] = (
            float(b["close"]),
            float(b["volume"]) if b.get("volume") is not None else None,
            (float(b["high"]) + float(b["low"]) + float(b["close"])) / 3
            if b.get("high") and b.get("low")
            else None,
        )
    dates = sorted(days)[-61:]
    result = {}
    for symbol, values in series.items():
        if dates[-1] not in values:
            continue
        row = {}
        result[symbol] = row
        price = values[dates[-1]][0]
        for n in (1, 5, 10, 20, 30):
            if len(dates) > n and dates[-1 - n] in values:
                row[str(n)] = (price / values[dates[-1 - n]][0] - 1) * 100
        for i, prefix in enumerate(("", "V")):
            data = [values.get(d, (None, None))[i] for d in dates]
            means = {
                n: fmean(data[-n:]) for n in (5, 20, 60) if len(data) >= n and None not in data[-n:]
            }
            for key, x, y in (
                ("CS", data[-1], means.get(5)),
                ("SM", means.get(5), means.get(20)),
                ("ML", means.get(20), means.get(60)),
            ):
                if x is not None and y:
                    row[prefix + key] = (x / y - 1) * 100
            if not i and means.get(20):
                row["bias"] = (price / means[20] - 1) * 100
        p = [values[d][0] for d in dates[-15:] if d in values]
        if len(p) == 15:
            typical = [values[d][2] for d in dates[-15:]]
            if all(typical) and all(values[d][1] is not None for d in dates[-14:]):
                flows = [
                    (y - x, y * values[d][1])
                    for x, y, d in zip(typical[:-1], typical[1:], dates[-14:], strict=True)
                ]
                total_flow = sum(v for delta, v in flows if delta)
                if total_flow:
                    row["MFI"] = 100 * sum(v for delta, v in flows if delta > 0) / total_flow
            changes = [y - x for x, y in zip(p, p[1:], strict=False)]
            total = sum(map(abs, changes))
            if total:
                row["RSI"] = 100 * sum(max(x, 0) for x in changes) / total
    ranked = sorted(r["20"] for s, r in result.items() if "20" in r and stock_symbol(s))
    ranks = {v: 100 * (i + 1) / len(ranked) for i, v in enumerate(ranked)}
    for s, r in result.items():
        if s == "sh000001":
            continue
        if "20" in r:
            if stock_symbol(s):
                r["RPS"] = ranks[r["20"]]
            if "20" in result.get("sh000001", {}):
                r["RS"] = r["20"] - result["sh000001"]["20"]

    for symbol, score in sctr_scores(
        {s: r for s, r in result.items() if stock_symbol(s) and "1" in r}
    ).items():
        result[symbol]["SCTR"] = score
    return dates[-1] if dates else None, result
