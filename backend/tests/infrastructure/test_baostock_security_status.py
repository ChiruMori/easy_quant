import json
import socket
import zlib
from datetime import date
from types import SimpleNamespace

import baostock
import pytest
from baostock.common import contants as constants
from baostock.common import context
from baostock.data.messageheader import to_message_header
from baostock.util import socketutil

from easy_quant.infrastructure.data_sources.baostock_security_status import (
    HISTORY_PAGE_SIZE,
    BaoStockSecurityStatusSource,
)


class Result:
    error_code = "0"
    error_msg = "success"

    def __init__(self, rows):
        self.rows = iter(rows)

    def next(self):
        self.current = next(self.rows, None)
        return self.current is not None

    def get_row_data(self):
        return self.current


class FakeBaoStock:
    def __init__(self, rows):
        self.rows = rows
        self.calls = []

    def login(self):
        return ResultCode()

    def query_history_k_data_plus(self, code, fields, **kwargs):
        self.calls.append((code, fields, kwargs))
        return Result(self.rows)


class ResultCode:
    error_code = "0"
    error_msg = "success"


def test_status_history_emits_only_state_transitions_with_effective_day_visibility():
    api = FakeBaoStock(
        [
            ["2025-01-02", "sh.600519", "1", "0"],
            ["2025-01-03", "sh.600519", "1", "0"],
            ["2025-04-01", "sh.600519", "1", "1"],
            ["2025-05-01", "sh.600519", "1", "1"],
            ["2025-06-01", "sh.600519", "0", "1"],
            ["2025-06-02", "sh.600519", "1", "1"],
        ]
    )
    source = BaoStockSecurityStatusSource(api)
    instruments = {
        "600519": {
            "name": "贵州茅台",
            "exchange": "上海证券交易所",
            "listed_on": "2001-08-27",
        }
    }

    rows, failures = source.page(
        ["600519"],
        instruments,
        date(2025, 1, 1),
        date(2025, 12, 31),
    )

    assert failures == []
    assert [(row["is_st"], row["status"]) for row in rows] == [
        (False, "active"),
        (True, "active"),
        (True, "suspended"),
        (True, "active"),
    ]
    assert rows[1]["available_at"] == "2025-04-01T08:55:00+08:00"
    assert rows[1]["availability_basis"] == "effective_date_reconstruction"
    assert len(api.calls) == 1


def test_source_increases_baostock_page_size_for_full_history_queries(monkeypatch):
    constants = SimpleNamespace(BAOSTOCK_PER_PAGE_COUNT=2000)
    monkeypatch.setitem(FakeBaoStock.query_history_k_data_plus.__globals__, "cons", constants)

    BaoStockSecurityStatusSource(FakeBaoStock([]))

    assert constants.BAOSTOCK_PER_PAGE_COUNT == HISTORY_PAGE_SIZE


class ScriptedSocket:
    def __init__(self, *chunks):
        self.chunks = list(chunks)
        self.timeouts = []
        self.closed = False
        self.sent = 0

    def settimeout(self, timeout):
        self.timeouts.append(timeout)

    def connect(self, address):
        assert self.timeouts

    def sendall(self, data):
        self.sent += 1

    def recv(self, size):
        if not self.chunks:
            pytest.fail("SDK 在 EOF 或请求截止后继续读")
        return self.chunks.pop(0)

    def close(self):
        self.closed = True


def sdk_source(monkeypatch, *connections):
    sockets = iter(connections)
    fake = SimpleNamespace(
        socket=lambda *_: next(sockets), AF_INET=socket.AF_INET, SOCK_STREAM=socket.SOCK_STREAM
    )
    monkeypatch.setattr(socketutil, "socket", fake)
    monkeypatch.setattr(context, "default_socket", None, raising=False)
    monkeypatch.setattr(context, "user_id", None, raising=False)
    monkeypatch.setattr(constants, "BAOSTOCK_PER_PAGE_COUNT", HISTORY_PAGE_SIZE)
    source = BaoStockSecurityStatusSource(baostock)
    source.transport.clock = lambda: 0.0
    return source


def sdk_response(*, login=False):
    if login:
        kind = constants.MESSAGE_TYPE_LOGIN_RESPONSE
        body = constants.MESSAGE_SPLIT.join(["0", "ok", "login", "test", ""]).encode()
    else:
        kind = constants.MESSAGE_TYPE_GETKDATAPLUS_RESPONSE
        data = json.dumps({"record": [["2025-01-02", "sh.600519", "1", "0"]]})
        body = zlib.compress(
            constants.MESSAGE_SPLIT.join(
                [
                    "0",
                    "ok",
                    "query",
                    "test",
                    "1",
                    "1",
                    data,
                    "sh.600519",
                    "date,code,tradestatus,isST",
                    "2025-01-01",
                    "2025-01-03",
                    "d",
                    "3",
                    "",
                ]
            ).encode()
        )
    return to_message_header(kind, len(body)).encode() + body + b"<![CDATA[]]>\n"


def fetch(source):
    return source.page(["600519"], {}, date(2025, 1, 1), date(2025, 1, 3))


@pytest.mark.parametrize("phase", ["login", "query", "pagination"])
def test_real_sdk_eof_aborts_whole_page_and_next_call_reconnects(monkeypatch, phase, capsys):
    login, data = sdk_response(login=True), sdk_response()
    prefix = {"login": [], "query": [login], "pagination": [login, data]}[phase]
    broken = ScriptedSocket(*prefix, b"partial", b"")
    healthy = ScriptedSocket(login, data)
    source = sdk_source(monkeypatch, broken, healthy)
    original = socketutil.socket
    # 让真实 SDK 在一条记录后调用 next() 请求第二页。
    if phase == "pagination":
        monkeypatch.setattr(constants, "BAOSTOCK_PER_PAGE_COUNT", 1)

    with pytest.raises(ConnectionError, match="BaoStock 连接中断"):
        fetch(source)

    assert broken.closed and broken.sent == len(prefix) + 1
    assert not source.logged_in and context.default_socket is None
    assert socketutil.socket is original
    assert capsys.readouterr().out == ""
    monkeypatch.setattr(constants, "BAOSTOCK_PER_PAGE_COUNT", HISTORY_PAGE_SIZE)
    rows, failures = fetch(source)
    assert not failures and len(rows) == 1
    assert rows[0]["effective_day"] == "2025-01-02"
    assert healthy.sent == 2


def test_incomplete_response_obeys_one_deadline_across_reads(monkeypatch):
    connection = ScriptedSocket(b"part", b"more")
    source = sdk_source(monkeypatch, connection)
    # 登录开始、连接、发送、两次读取、第 3 次读取前已经超时。
    source.transport.clock = iter([0.0, 0.0, 1.0, 2.0, 29.0, 30.0]).__next__
    with pytest.raises(TimeoutError, match="BaoStock 请求超时"):
        fetch(source)
    assert connection.closed and connection.timeouts == [30, 29, 28, 1]


def test_invalid_or_repeated_day_does_not_leak_partial_symbol():
    row = ["2025-01-02", "sh.600519", "1", "0"]
    rows, failures = fetch(BaoStockSecurityStatusSource(FakeBaoStock([row, row])))
    assert not rows
    assert failures == [{"symbol": "600519", "message": "BaoStock 历史状态记录无效"}]
