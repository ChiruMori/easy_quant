"""只补齐通达信缺少的实际权益日期/金额；单次请求在有时限的独立进程中运行。"""

import json
import os
import subprocess
import sys

from easy_quant.application.ports.market_data import TransientEquityError
from easy_quant.domain.market_data.indices import ETF_CATALOG
from easy_quant.infrastructure.data_sources.request_budget import before_data_request

PROGRAM = """
import akshare as ak
import requests
import sys

# 仅在本次隔离进程内检查原始结果。AKShare 在空表上访问公告列会抛 KeyError。
post = requests.post
def checked_post(*args, **kwargs):
    response = post(*args, **kwargs)
    response.raise_for_status()
    data = response.json()
    if (data.get("resultcode") in (200, "200") and data.get("records") == []
            and str(data.get("total")) == "0" and str(data.get("count")) == "0"):
        print("[]")
        raise SystemExit(0)
    return response

requests.post = checked_post
frame = ak.stock_dividend_cninfo(sys.argv[1])
print(frame.to_json(orient='records',date_format='iso',force_ascii=True))
"""


class CninfoEquitySource:
    def fetch(self, symbol: str) -> list[dict]:
        if len(symbol) != 6 or not symbol.isdigit():
            raise ValueError("权益资料只接受六位证券代码")
        # 部署前已排队的 ETF 也不占用个股接口预算。
        if symbol in ETF_CATALOG:
            return []
        before_data_request()
        environment = {
            key: value
            for key, value in os.environ.items()
            if key.upper()
            in {
                "SYSTEMROOT",
                "WINDIR",
                "PATH",
                "TEMP",
                "TMP",
                "USERPROFILE",
                "APPDATA",
                "LOCALAPPDATA",
            }
        }
        try:
            result = subprocess.run(
                [sys.executable, "-I", "-c", PROGRAM, symbol],
                capture_output=True,
                timeout=25,
                env=environment,
                check=False,
            )
        except subprocess.TimeoutExpired:
            raise TransientEquityError("巨潮权益资料请求超时，子进程已终止") from None
        if result.returncode:
            for marker, reason in (
                (b"NameResolutionError", "域名解析失败"),
                (b"socket.gaierror", "域名解析失败"),
                (b"ConnectTimeout", "连接超时"),
                (b"ReadTimeout", "读取超时"),
                (b"ConnectionError", "连接失败"),
            ):
                if marker in result.stderr:
                    raise TransientEquityError(f"巨潮权益资料{reason}")
            if b"JSONDecodeError" in result.stderr:
                raise RuntimeError("巨潮权益资料来源返回无效 JSON")
            if b"HTTPError" in result.stderr:
                raise RuntimeError("巨潮权益资料 HTTP 请求失败")
            raise RuntimeError("巨潮权益资料请求子进程异常退出")
        if len(result.stdout) > 2 * 1024 * 1024:
            raise RuntimeError("巨潮权益资料响应过大")
        rows = json.loads(result.stdout)
        if (
            not isinstance(rows, list)
            or len(rows) > 2000
            or not all(isinstance(row, dict) for row in rows)
        ):
            raise ValueError("巨潮权益资料格式无效")
        return rows
