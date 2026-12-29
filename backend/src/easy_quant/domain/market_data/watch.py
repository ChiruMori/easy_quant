"""收盘截面。规则仅解析为固定字段与比较条件，不执行用户代码。"""

import operator
import re
from collections import defaultdict
from statistics import fmean

OPS = {">": operator.gt, "<": operator.lt, ">=": operator.ge, "<=": operator.le, "==": operator.eq}
SIGNALS = {
    "VCP": (15, "三段五日振幅收窄且末段缩量"),
    "C3": (3, "三日最高与最低之差不超过最低价的3%"),
    "SPRING": (21, "盘中下破前20日低点后收复"),
    "MVP": (30, "15日至少12涨，均量增25%，价格涨20%"),
    "MVP_LOOSE": (30, "15日至少10涨，均量增15%，价格涨15%"),
    "NR4": (4, "四日最小日内价差"),
    "NR7": (7, "七日最小日内价差"),
    "IB": (2, "今日高低区间包含于昨日"),
    "IBS": (1, "收盘价在日内区间的位置，0至1"),
    "VOL": (21, "成交量相对前20日均量的倍数"),
    "VOLUME_UP": (21, "放量上涨，量比至少1.5"),
    "BREAKOUT": (21, "收盘突破前20日最高价"),
    "VOLUME_BREAK": (21, "放量突破前20日高点，量比至少1.5"),
    "NEAR_BREAK": (21, "收盘距离前20日高点不足3%且未突破"),
    "CONTRACT": (21, "接近前20日高点且呈VCP形态"),
    "CROSS50": (51, "收盘由下向上穿过50日均线"),
    "CROSS20": (21, "收盘上穿20日指数均线，以首日收盘初始化"),
    "BULL": (200, "50、150、200日均线依次多头排列"),
    "MINERVINI": (250, "多头排列且200日均线上行，距年低至少30%，距年高至多25%，不含相对排名"),
    "LOW20": (20, "收盘创20日新低"),
    "HIGH60": (60, "收盘创60日新高"),
    "HIGH120": (120, "收盘创120日新高"),
    "HIGH250": (250, "收盘创250日新高"),
    "LOW250": (250, "收盘创250日新低"),
    "CS": (5, "收盘相对5日均价偏离百分比"),
    "CS_CROSS": (6, "五日均价偏离率上穿零轴"),
    "CS_ACCEL": (7, "五日均价偏离率上升且增幅扩大"),
    "DIVERGE": (21, "收盘创20日新高且成交量低于前20日均量"),
    "H1": (3, "前日高点下降后今日高点抬升"),
}
FIELDS = [
    "RPS",
    "SCTR",
    "CS",
    "RSI",
    "MFI",
    "ROE_TTM",
    "DY_TTM",
    "VCP",
    "C3",
    "MVP",
    "SPRING",
    "NR4",
    "NR7",
    "IB",
    "IBS",
    "VOL",
    "UP",
    "MA50",
    "MA150",
    "MA200",
    "HIGH60",
    "HIGH120",
    "HIGH250",
    "LOW250",
    "RPS_RANK",
    "CS_RANK",
    "SCTR_RANK",
]


FIELDS = sorted(set(FIELDS) | SIGNALS.keys())


def parse(rule):
    match = re.fullmatch(r"\s*def observe\(code\):\s*return (\w+),\s*(.+?)\s*", rule)
    if not match or match[1] not in FIELDS:
        raise ValueError("请按模板返回指标和筛选条件")
    tests = []
    for clause in match[2].split(" and "):
        c = re.fullmatch(r"(\w+)\s*(>=|<=|==|>|<)\s*(-?\d+(?:\.\d+)?)", clause)
        if not c or c[1] not in FIELDS:
            raise ValueError("不支持的条件 " + clause)
        tests.append((c[1], OPS[c[2]], float(c[3])))

    def evaluate(row):
        return row[match[1]], all(op(row[key], limit) for key, op, limit in tests)

    return evaluate


def defaults():
    rows = {}
    for key, name, desc, condition, tag in [
        ("RPS", "行业RPS前三", "全市场20日涨幅百分位", "RPS_RANK <= 3", "强势股"),
        (
            "SCTR",
            "行业SCTR前三",
            "5、20、30日涨幅按20%、30%、50%加权后的市场百分位",
            "SCTR_RANK <= 3",
            "强势股",
        ),
        ("CS", "行业CS前三", "收盘相对5日均价偏离百分比", "CS_RANK <= 3", "强势股"),
        ("VCP", "VCP形态", "连续三段各5日振幅递减，末段均量低于前段", "VCP == 1", "趋势识别"),
        ("C3", "3C形态", "最近3日高低区间不超过3%，用于观察盘整", "C3 == 1", "趋势识别"),
        (
            "MVP",
            "MVP严格",
            "15日至少12涨，均量较前15日增加至少25%，涨幅至少20%",
            "MVP == 1",
            "趋势识别",
        ),
        (
            "SPRING",
            "Wyckoff弹簧形态",
            "盘中跌破此前20日低点后收复，观察假跌破",
            "SPRING == 1",
            "趋势识别",
        ),
        ("ROE_TTM", "高 ROE", "近四季净资产收益率超过15%", "ROE_TTM > 15", "价值发现"),
        (
            "DY_TTM",
            "高股息",
            "近365日除息的税前每股分红合计占收盘价超过3%，ROE超过5%",
            "DY_TTM > 3 and ROE_TTM > 5",
            "价值发现",
        ),
        ("RSI", "超买", "14日上涨额占总波动超过80%", "RSI > 80", "风险提示"),
        ("RSI", "超卖", "14日上涨额占总波动低于25%", "RSI < 25", "底部关注"),
    ]:
        uid = key.lower() if name != "超卖" else "oversold"
        rows[uid] = dict(
            id=uid,
            name=name,
            description=desc
            + ("，按申万行业降序取前三，同分按代码排序。" if tag == "强势股" else "。"),
            tags=tag,
            show=key not in {"VCP", "C3", "MVP", "SPRING"},
            days=1,
            enabled=True,
            rule=f"def observe(code):\n    return {key}, {condition}",
            example=(
                f"result = context.factor('technical.{key.lower()}', symbol=code)\n# {condition}"
                if key in SIGNALS or key in {"RPS", "RSI"}
                else f"# {desc}\n# {condition}"
            ),
        )
    return rows


def patterns(bars):
    p, h, lows, v = map(list, zip(*bars, strict=True))
    r = {}
    spans = [a - b for a, b in zip(h, lows, strict=True)]
    for n in (4, 7):
        if len(p) >= n:
            r[f"NR{n}"] = int(spans[-1] == min(spans[-n:]))
    for n in (50, 150, 200):
        if len(p) >= n:
            r[f"MA{n}"] = fmean(p[-n:])
    for n in (60, 120, 250):
        if len(p) >= n:
            r[f"HIGH{n}"] = int(p[-1] >= max(p[-n:]))
    if len(p) >= 250:
        r["LOW250"] = int(p[-1] <= min(p[-250:]))
    if spans[-1]:
        r["IBS"] = (p[-1] - lows[-1]) / spans[-1]
    if len(p) >= 2:
        r.update(IB=int(h[-1] <= h[-2] and lows[-1] >= lows[-2]), UP=int(p[-1] > p[-2]))
    if len(p) >= 3:
        r["C3"] = int(max(h[-3:]) <= min(lows[-3:]) * 1.03)
    if len(p) >= 15:
        a, b, c = [max(h[i : i + 5 or None]) / min(lows[i : i + 5 or None]) for i in (-15, -10, -5)]
        r["VCP"] = int(a > b > c and sum(v[-5:]) < sum(v[-10:-5]))
    if len(p) >= 3:
        r["H1"] = int(h[-3] > h[-2] < h[-1])
    if len(p) >= 5:
        cs = [
            (p[i - 1] / fmean(p[i - 5 : i]) - 1) * 100
            for i in range(max(5, len(p) - 2), len(p) + 1)
        ]
        r["CS"] = cs[-1]
        if len(cs) >= 2:
            r["CS_CROSS"] = int(cs[-2] <= 0 < cs[-1])
        if len(cs) >= 3:
            r["CS_ACCEL"] = int(cs[-1] - cs[-2] > cs[-2] - cs[-3] > 0)
    if len(p) >= 20:
        r["LOW20"] = int(p[-1] <= min(p[-20:]))
    if len(p) >= 51:
        r["CROSS50"] = int(p[-2] <= fmean(p[-51:-1]) and p[-1] > r["MA50"])
    if len(p) >= 200:
        r["BULL"] = int(r["MA50"] > r["MA150"] > r["MA200"])
    if len(p) >= 250:
        r["MINERVINI"] = int(
            r["BULL"]
            and p[-1] > r["MA50"]
            and r["MA200"] > fmean(p[-220:-20])
            and p[-1] >= 1.3 * min(lows[-250:])
            and p[-1] >= 0.75 * max(h[-250:])
        )
    if len(p) >= 21:
        ceiling = max(h[-21:-1])
        r["BREAKOUT"] = int(p[-1] > ceiling)
        r["NEAR_BREAK"] = int(0.97 * ceiling < p[-1] <= ceiling)
        r["CONTRACT"] = int(r["NEAR_BREAK"] and r["VCP"])
        ema = p[-21]
        for price in p[-20:-1]:
            ema += (price - ema) * 2 / 21
        r["CROSS20"] = int(p[-2] <= ema < p[-1])
        r["SPRING"] = int(lows[-1] < min(lows[-21:-1]) < p[-1])
        if sum(v[-21:-1]):
            r["VOL"] = v[-1] / fmean(v[-21:-1])
            r["VOLUME_UP"] = int(r["VOL"] >= 1.5 and r["UP"])
            r["VOLUME_BREAK"] = int(r["VOL"] >= 1.5 and r["BREAKOUT"])
            r["DIVERGE"] = int(p[-1] >= max(p[-20:]) and r["VOL"] < 1)
    if len(p) >= 30 and sum(v[-30:-15]):
        r["MVP_LOOSE"] = int(
            sum(p[i] > p[i - 1] for i in range(-15, 0)) >= 10
            and sum(v[-15:]) >= 1.15 * sum(v[-30:-15])
            and p[-1] >= 1.15 * p[-16]
        )
        r["MVP"] = int(
            sum(p[i] > p[i - 1] for i in range(-15, 0)) >= 12
            and sum(v[-15:]) >= 1.25 * sum(v[-30:-15])
            and p[-1] >= 1.2 * p[-16]
        )
    return r


def rank(rows, industries):
    scores = {
        s: sum(r[k] * w for k, w in zip(("5", "20", "30"), (2, 3, 5), strict=True))
        for s, r in rows.items()
        if all(k in r for k in ("5", "20", "30"))
    }
    ranks = {v: 100 * i / len(scores) for i, v in enumerate(sorted(scores.values()), 1)}
    groups = defaultdict(list)
    for s, r in rows.items():
        if s in scores:
            r["SCTR"] = ranks[scores[s]]
        if industries.get(s):
            groups[industries[s]].append(s)
    for group in groups.values():
        for k in ("RPS", "SCTR", "CS"):
            for i, s in enumerate(
                sorted((s for s in group if k in rows[s]), key=lambda s: (-rows[s][k], s)), 1
            ):
                rows[s][k + "_RANK"] = i
