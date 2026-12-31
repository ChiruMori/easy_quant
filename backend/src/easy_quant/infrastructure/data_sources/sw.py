"""用乐咕乐股三级成分补充申万一级快照。"""


def enrich_industries(rows, source, before_request):
    before_request()
    second = source.sw_index_second_info()
    before_request()
    third = source.sw_index_third_info()
    if second.empty or third.empty:
        raise ValueError("申万二三级目录为空")
    parents = {str(r["行业名称"]).strip(): r for _, r in second.iterrows()}
    stocks = {r["symbol"]: r for r in rows}
    if len(stocks) != len(rows) or len(parents) != len(second):
        raise ValueError("申万成分或二级行业重名")
    for _, child in third.iterrows():
        total = int(child["成份个数"])
        if not total:
            continue
        parent_name = str(child["上级行业"]).strip()
        parent = parents[parent_name]
        code = str(child["行业代码"]).strip()
        before_request()
        members = source.sw_index_third_cons(symbol=code)
        if len(members) != total:
            raise ValueError(f"申万三级成分数量不符 {code}")
        column = next((k for k in ("股票代码", "证券代码", "代码") if k in members), None)
        if column is None:
            raise ValueError("缺少申万成分代码")
        for value in members[column]:
            symbol = str(value).split(".")[0].zfill(6)
            row = stocks.get(symbol)
            if row is None:
                continue
            if "industry_l3_code" in row or row["industry_name"] != str(parent["上级行业"]).strip():
                raise ValueError(f"申万行业归属冲突 {symbol}")
            row.update(
                industry_l2_code=str(parent["行业代码"]).split(".")[0],
                industry_l2_name=parent_name,
                industry_l3_code=code.split(".")[0],
                industry_l3_name=str(child["行业名称"]).split("(")[0].strip(),
            )
    if any("industry_l3_code" not in r for r in rows):
        raise ValueError("申万三级成分未覆盖一级快照")
