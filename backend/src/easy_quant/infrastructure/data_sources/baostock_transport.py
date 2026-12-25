"""为 BaoStock 0.9.4 的同步连接限制每次请求的总时长。"""

import io
from contextlib import redirect_stdout, suppress
from importlib import import_module
from time import monotonic
from types import SimpleNamespace
from typing import Any

REQUEST_TIMEOUT = 30.0


class BaoStockTransport:
    def __init__(self, clock=monotonic):
        self.clock = clock
        self.socket: Any = None
        self.failure: OSError | None = None
        self.deadline = 0.0

    def login(self, api):
        # SDK 在 login 内部创建连接并立刻收包。仅在单 worker 登录期间替换
        # socketutil 的模块引用，不修改标准库 socket 或其他来源的默认超时。
        sdk: Any = import_module("baostock.util.socketutil")
        original = sdk.socket

        def open_socket(*args):
            self.socket = original.socket(*args)
            return self

        sdk.socket = SimpleNamespace(
            AF_INET=original.AF_INET, SOCK_STREAM=original.SOCK_STREAM, socket=open_socket
        )
        try:
            return self.request(api.login)
        finally:
            sdk.socket = original

    def request(self, operation, *args, **kwargs):
        self.deadline = self.clock() + REQUEST_TIMEOUT
        # SDK 捕获网络异常并打印，翻页时甚至会返回正常的 False。
        try:
            with redirect_stdout(io.StringIO()):
                result = operation(*args, **kwargs)
        except Exception:
            if self.failure is not None:
                raise self.failure from None
            raise
        if self.failure is not None:
            raise self.failure
        return result

    def _io(self, operation, argument):
        if self.failure is not None:
            raise self.failure
        try:
            remaining = self.deadline - self.clock()
            if remaining <= 0:
                raise TimeoutError
            self.socket.settimeout(remaining)
            result = operation(argument)
            # 对端正常关闭时 recv 立即返回空字节，单靠 socket 超时无法退出 SDK 循环。
            if result == b"":
                raise ConnectionError
            return result
        except OSError as error:
            self.failure = (
                TimeoutError("BaoStock 请求超时")
                if isinstance(error, TimeoutError)
                else ConnectionError("BaoStock 连接中断")
            )
            raise self.failure from None

    def connect(self, address):
        self._io(self.socket.connect, address)

    def send(self, data):
        self._io(self.socket.sendall, data)
        return len(data)

    def recv(self, size):
        return self._io(self.socket.recv, size)

    def close(self):
        # 故障连接不能再发送 logout，否则其响应也可能无法结束。
        context: Any = import_module("baostock.common.context")
        if getattr(context, "default_socket", None) is self:
            context.default_socket = None
        if self.socket is not None:
            with suppress(OSError):
                self.socket.close()
        self.socket = None
        self.failure = None
