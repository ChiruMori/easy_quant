"""内置筛选及可粘贴到策略钩子内的示例。"""

from easy_quant.domain.market_data.strength import SOURCES

EXTRA = {
    "NEW3C": (61, "50日均线上行，三日前收盘创20日新高，随后三日振幅不超过3%且缩量"),
    "LPS": (26, "近五日出现放量突破，今天缩量回踩突破位，收盘守住支撑"),
    "JOC": (21, "前20日高低差不超过15%，今日收盘放量突破区间上沿"),
    "W_BOTTOM": (41, "前40日分两段寻找相近双底，间隔至少五日，收盘放量突破颈线"),
    "H1_STRONG": (11, "高1且十日涨幅超过3%，回调日振幅收缩"),
    "H1_MID": (11, "高1且十日涨幅为正，未达到强势标准"),
    "H1_WEAK": (11, "高1且十日涨幅非正"),
    "SOS": (21, "突破前20日高点，量比至少1.5，日涨幅至少3%且收在日内区间上四分之一"),
    "SOS_H1": (26, "前五日出现强势突破信号，今日出现高1"),
    "TREND": (51, "收盘在20日均线上，20日均线高于50日均线且两者均上行"),
    "RESONANCE": (60, "收盘价、5日、20日、60日均价依次降低"),
    "ABOVE50": (50, "收盘价高于50日均线"),
    "ABOVE150": (150, "收盘价高于150日均线"),
    "ABOVE200": (200, "收盘价高于200日均线"),
    "DUAL_HIGH": (60, "收盘同时达到20日和60日最高价"),
    "HOT": (21, "五日涨幅超过15%且收盘高于20日均价10%以上"),
    "LOW_VOL": (21, "收盘低于五日前但高于20日均线，近五日高低价差不超过5%"),
    "OVERSOLD_DROP": (21, "20日跌幅至少20%，14日上涨额占总波动不足30%"),
}


def extra_patterns(p, h, low, v, r):
    from statistics import fmean

    n = len(p)
    for window in (50, 150, 200):
        if n >= window:
            r[f"ABOVE{window}"] = int(p[-1] > r[f"MA{window}"])
    if n >= 11:
        strong = p[-1] > 1.03 * p[-11] and h[-2] - low[-2] < h[-3] - low[-3]
        r["H1_STRONG"] = int(r["H1"] and strong)
        r["H1_MID"] = int(r["H1"] and not strong and p[-1] > p[-11])
        r["H1_WEAK"] = int(r["H1"] and p[-1] <= p[-11])
    if n < 21:
        return
    avg = fmean(p[-20:])

    def sos(i):
        return (
            p[i] > max(h[i - 20 : i])
            and p[i] >= 1.03 * p[i - 1]
            and v[i] >= 1.5 * fmean(v[i - 20 : i]) > 0
            and p[i] >= low[i] + 0.75 * (h[i] - low[i])
        )

    r["SOS"] = int(sos(-1))
    r["JOC"] = int(r.get("VOLUME_BREAK", 0) and max(h[-21:-1]) <= 1.15 * min(low[-21:-1]))
    r["HOT"] = int(p[-1] > 1.15 * p[-6] and p[-1] > 1.1 * avg)
    r["LOW_VOL"] = int(p[-6] > p[-1] > avg and max(h[-5:]) <= 1.05 * min(low[-5:]))
    moves = [p[i] - p[i - 1] for i in range(-14, 0)]
    r["OVERSOLD_DROP"] = int(
        p[-1] <= 0.8 * p[-21] and sum(max(x, 0) for x in moves) < 0.3 * sum(map(abs, moves))
    )
    if n >= 26:
        recent = [i for i in range(-6, -1) if sos(i)]
        r["SOS_H1"] = int(bool(recent) and r["H1"])
        r["LPS"] = int(
            any(
                v[-1] < v[i]
                and low[-1] <= 1.03 * max(h[i - 20 : i])
                and p[-1] >= max(h[i - 20 : i])
                and p[-1] < p[i]
                for i in recent
            )
        )
    if n >= 41:
        a = min(range(-41, -21), key=low.__getitem__)
        b = min(range(-21, -1), key=low.__getitem__)
        neck = max(h[a : b + 1])
        r["W_BOTTOM"] = int(
            b - a >= 5
            and 0.95 <= low[b] / low[a] <= 1.05
            and p[-2] <= neck < p[-1]
            and r.get("VOL", 0) >= 1.5
        )
    if n >= 51:
        r["TREND"] = int(p[-1] > avg > r["MA50"] and p[-1] > max(p[-21], p[-51]))
    if n >= 60:
        r["RESONANCE"] = int(p[-1] > fmean(p[-5:]) > avg > fmean(p[-60:]))
        r["DUAL_HIGH"] = r["HIGH60"]
    if n >= 61:
        r["NEW3C"] = int(
            p[-1] > p[-51] and r["C3"] and p[-4] >= max(p[-23:-3]) and fmean(v[-3:]) < v[-4]
        )


GROUPS = {
    "买入机会": (
        "MVP_LOOSE MVP宽松 NEW3C New3C LPS LPS JOC JOC W_BOTTOM "
        "W底 BREAKOUT 突破箱体 H1 高1 H1_STRONG 高1-强势 H1_MID 高1-中等 "
        "H1_WEAK 高1-弱势 IB IB NR7 NR7 NR4 NR4 VOLUME_UP 放量上涨 "
        "VOLUME_BREAK 放量突破 CROSS20 突破EMA20 CROSS50 上穿MA50 "
        "CS_CROSS CS穿零轴 SOS SOS SOS_H1 SOS-H1 NEAR_BREAK 即将突破 "
        "CONTRACT 收缩待突破"
    ),
    "趋势跟踪": (
        "TREND 趋势向上 BULL 均线多头 MINERVINI Minervini模板 ABOVE200 "
        "站上MA200 ABOVE150 站上MA150 ABOVE50 站上MA50 CS_ACCEL CS加速 "
        "RESONANCE 三级共振 HIGH250 52周新高 HIGH120 120日新高 HIGH60 "
        "60日新高 DUAL_HIGH 20日+60日新高"
    ),
    "风险提示": "HOT 短期过热 DIVERGE 量价背离",
    "底部关注": "LOW_VOL 回调低波 LOW250 52周新低 LOW20 短期新低 OVERSOLD_DROP 超跌候选",
}
FILTERS = [
    ("ibs", "IBS强势", "买入机会", "IBS", ">= 0.8", "收盘位于当日高低区间顶部20%"),
    ("strong_rps", "RPS强势", "趋势跟踪", "RPS", ">= 80", "20日涨幅百分位至少80"),
    ("top_rps", "RPS极强", "趋势跟踪", "RPS", ">= 95", "20日涨幅百分位至少95"),
    ("strong_sctr", "SCTR强势", "趋势跟踪", "SCTR", ">= 90", "加权动量百分位至少90"),
    ("small", "小市值", "风险提示", "CAP", "< 50", "总市值低于50亿元"),
    ("large", "大盘股", "价值发现", "CAP", ">= 500", "总市值至少500亿元"),
    ("decline", "业绩下滑", "风险提示", "GROWTH", "< 0", "归母净利润同比下滑"),
    ("growth", "业绩高增长", "价值发现", "GROWTH", ">= 30", "归母净利润同比增长至少30%"),
    (
        "disperse",
        "筹码分散",
        "风险提示",
        "HOLDERS",
        ">= 10",
        "股东户数增加至少10%，仅作分散程度参考",
    ),
    (
        "concentrate",
        "筹码集中",
        "价值发现",
        "HOLDERS",
        "<= -10",
        "股东户数减少至少10%，仅作集中程度参考",
    ),
    ("dry", "缩量", "风险提示", "VOL", "< 0.5", "成交量低于此前20日均量一半"),
    (
        "roe_min",
        "ROE持续优秀",
        "价值发现",
        "ROE_MIN",
        ">= 15",
        "最近三个连续年报披露的ROE均不低于15%",
    ),
    ("pe", "PE低位", "价值发现", "PE", "> 0 and PE < 15", "市盈率为正且低于15倍"),
    ("pb", "PB低位", "价值发现", "PB", "> 0 and PB < 1.5", "市净率为正且低于1.5倍"),
    ("pr", "低市赚率", "价值发现", "PR", "> 0 and PR < 1", "正市盈率除以正ROE_TTM百分数小于1"),
    ("safe", "财务安全", "价值发现", "RISK", "<= 2", "财务筛查分不超过2，不代表无风险"),
    ("attention", "财务关注", "价值发现", "RISK", "> 2 and RISK < 6", "财务筛查分3至5"),
    ("warning", "财务预警", "风险提示", "RISK", ">= 6 and RISK < 8", "财务筛查分6至7"),
    ("danger", "财务危险", "风险提示", "RISK", ">= 8", "财务筛查分至少8"),
]


def example(key, condition):
    if "_RANK" in condition:
        return f"""# 在策略钩子内替换板块编号。也可用 context.securities(申万行业代码)
members = context.board_members("BK1130")
scores = []
for code in members:
    result = context.factor("technical.{key.lower()}", symbol=code)
    if result.get("available"):
        scores.append((-result["value"], code))
selected = [code for score, code in sorted(scores)[:3]]"""
    keys = list(dict.fromkeys(c.split()[0] for c in condition.split(" and ")))
    lines = ["selected = []", "for code in context.universe():"]
    for k in keys:
        factor = {"DY_TTM": "financial.dy", "ROE_TTM": "roe_ttm"}.get(
            k, ("financial." if k in SOURCES or k in ("PR", "RISK") else "technical.") + k.lower()
        )
        args = ", days=365" if k == "DY_TTM" else ""
        scale = " * 100" if k == "ROE_TTM" else ""
        lines.extend(
            [
                f'    result = context.factor("{factor}", symbol=code{args})',
                '    if not result.get("available"):',
                "        continue",
                f'    {k} = result["value"]{scale}',
            ]
        )
    return "\n".join([*lines, f"    if {condition}:", "        selected.append(code)"])


def extend(rows, signals):
    def add(uid, name, tag, key, expr, desc, show):
        condition = key + " " + expr
        rows[uid] = dict(
            id=uid,
            name=name,
            tags=tag,
            description=desc + "。",
            days=1,
            show=show,
            enabled=True,
            rule=f"def observe(code):\n    return {key}, {condition}",
            example=example(key, condition),
        )

    for tag, pairs in GROUPS.items():
        items = iter(pairs.split())
        for key, name in zip(items, items, strict=True):
            add(key.lower(), name, tag, key, "== 1", signals[key][1], False)
    for uid, name, tag, key, expr, desc in FILTERS:
        if key == "RISK":
            desc += (
                "。负债率达60%/80%计2/4分，净利润同比为负/下降至少30%计1/3分，"
                "ROE低于5%/负值计1/3分。行业杠杆差异可能影响结果"
            )
        add(uid, name, tag, key, expr, desc, True)
    return rows
