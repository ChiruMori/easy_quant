"""指数与股票使用独立代码空间；指数仅用于分析，不能交易。"""

from .tdx_catalog import EXTRA

ETF_CATALOG = {
    "510300": "沪深300ETF",
    "510050": "上证50ETF",
    "510500": "中证500ETF",
    "512100": "中证1000ETF",
    "588000": "科创50ETF",
    "159915": "创业板ETF",
    "159919": "沪深300ETF（深）",
    "512880": "证券ETF",
    "512660": "军工ETF",
    "515790": "光伏ETF",
    "512480": "半导体ETF",
    "510880": "红利ETF",
}

INDEX_CATALOG = {
    "sh000688": "科创50",
    "sh000680": "科创综指",
    "sh000010": "上证180",
    "sh000015": "红利指数",
    "sh000906": "中证800",
    "sz399005": "中小100",
    "sz399673": "创业板50",
    "sh000001": "上证指数",
    "sh000016": "上证50",
    "sh000300": "沪深300",
    "sh000905": "中证500",
    "sh000852": "中证1000",
    "sz399001": "深证成指",
    "sz399006": "创业板指",
}


PRIMARY_INDICES = tuple(INDEX_CATALOG)
INDEX_CATALOG.update({s: name for s, name in EXTRA.items() if len(s) == 8})
ETF_CATALOG.update({s: name for s, name in EXTRA.items() if len(s) == 6})


def is_index(symbol: str) -> bool:
    return len(symbol) == 8 and symbol[:2].lower() in {"sh", "sz", "bj"} and symbol[2:].isdigit()


def benchmark_symbol(symbol: str) -> str:
    value = symbol.strip().lower()
    if value in {"000300", "000016", "000905", "000852"}:
        return f"sh{value}"
    if value in {"399001", "399006"}:
        return f"sz{value}"
    return value


def index_instruments() -> list[dict[str, object]]:
    return [
        {
            "symbol": symbol,
            "name": name,
            "exchange": "上海证券交易所"
            if symbol.startswith("sh")
            else "北京证券交易所"
            if symbol.startswith("bj")
            else "深圳证券交易所",
            "status": "active",
        }
        for symbol, name in INDEX_CATALOG.items()
    ]
