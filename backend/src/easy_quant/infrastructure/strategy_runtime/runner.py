from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError
from contextlib import suppress
from datetime import date
from decimal import Decimal
from pathlib import Path
from time import monotonic
from typing import Any

from easy_quant.domain.strategies.entities import (
    Signal,
    StrategyRun,
    StrategyRunStatus,
    StrategyVersion,
)


class SubprocessStrategyRunner:
    def __init__(
        self,
        timeout_seconds: float = 5,
        output_limit: int = 65536,
        result_limit: int = 8 * 1024 * 1024,
    ) -> None:
        self.timeout_seconds = timeout_seconds
        self.output_limit = output_limit
        self.result_limit = result_limit

    def run(
        self,
        version: StrategyVersion,
        parameters: dict[str, object],
        context_data: dict[str, object] | None = None,
        *,
        phase: str = "before_market",
    ) -> StrategyRun:
        return self.run_many(version, parameters, [(context_data or {}, phase)])[0]

    def run_many(
        self,
        version: StrategyVersion,
        parameters: dict[str, object],
        calls: list[tuple[dict[str, object], str]],
    ) -> list[StrategyRun]:
        runs = [
            StrategyRun(
                f"run-{version.id}-{index}", version.id, StrategyRunStatus.RUNNING, parameters
            )
            for index in range(len(calls))
        ]
        child = Path(__file__).with_name("child.py")
        environment = {
            key: value
            for key, value in os.environ.items()
            if not any(token in key.upper() for token in ("SECRET", "TOKEN", "PASSWORD", "KEY"))
        }
        try:
            completed = subprocess.run(
                [sys.executable, "-I", str(child)],
                input=json.dumps(
                    {
                        "source_code": version.source_code,
                        "parameters": parameters,
                        "calls": [
                            {"context": context_data, "phase": phase}
                            for context_data, phase in calls
                        ],
                    },
                    default=str,
                )
                + "\n",
                text=True,
                capture_output=True,
                timeout=self.timeout_seconds,
                env=environment,
                check=False,
            )
        except subprocess.TimeoutExpired:
            for run in runs:
                run.status, run.error = (
                    StrategyRunStatus.TIMED_OUT,
                    f"策略单阶段运行超过 {self.timeout_seconds:g} 秒",
                )
            return runs
        if len(completed.stdout.encode("utf-8")) > self.result_limit:
            for run in runs:
                run.status, run.error = StrategyRunStatus.FAILED, "策略结果超过传输限制"
            return runs
        try:
            payload = json.loads(completed.stdout)
        except json.JSONDecodeError:
            for run in runs:
                run.status, run.error = StrategyRunStatus.FAILED, "策略子进程返回无效结果"
            return runs
        results = payload.get("results", [])
        if not payload.get("ok") or not isinstance(results, list) or len(results) != len(runs):
            for run in runs:
                run.status = StrategyRunStatus.FAILED
                run.error = str(payload.get("error") or "策略子进程返回无效结果")
            return runs
        for run, result in zip(runs, results, strict=True):
            self._apply_result(run, result)
        return runs

    def run_live(
        self,
        version: StrategyVersion,
        parameters: dict[str, object],
        context_data: dict[str, object],
        *,
        phase: str,
        quotes: Callable[[list[str]], dict[str, object]],
    ) -> StrategyRun:
        """父进程代理报价；动态策略自身无网络、凭据或数据库权限。"""
        run = StrategyRun(f"run-{version.id}", version.id, StrategyRunStatus.RUNNING, parameters)
        environment = {
            key: value
            for key, value in os.environ.items()
            if not any(token in key.upper() for token in ("SECRET", "TOKEN", "PASSWORD", "KEY"))
        }
        process = subprocess.Popen(
            [sys.executable, "-I", str(Path(__file__).with_name("child.py"))],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            env=environment,
        )
        reader = ThreadPoolExecutor(max_workers=1)
        deadline = monotonic() + self.timeout_seconds
        try:
            assert process.stdin is not None and process.stdout is not None

            def write_request(payload: object) -> None:
                assert process.stdin is not None
                process.stdin.write(json.dumps(payload, default=str, ensure_ascii=True) + "\n")
                process.stdin.flush()

            reader.submit(
                write_request,
                {
                    "source_code": version.source_code,
                    "parameters": parameters,
                    "calls": [{"context": {**context_data, "runtime": "live"}, "phase": phase}],
                },
            ).result(timeout=max(0, deadline - monotonic()))
            for _ in range(1001):
                line = reader.submit(process.stdout.readline, self.result_limit + 1).result(
                    timeout=max(0, deadline - monotonic())
                )
                if not line or len(line.encode()) > self.result_limit:
                    raise RuntimeError("策略返回无效或过大结果")
                payload = json.loads(line)
                if "quote_request" not in payload:
                    self._apply_result(run, payload["results"][0])
                    break
                symbols = payload["quote_request"]
                if phase != "on_market" or not isinstance(symbols, list) or len(symbols) > 10000:
                    raise ValueError("非法报价请求")
                response = {"quotes": quotes([str(item) for item in symbols])}
                reader.submit(write_request, response).result(
                    timeout=max(0, deadline - monotonic())
                )
            else:
                raise ValueError("报价请求次数超过限制")
        except (FutureTimeoutError, ValueError, RuntimeError, KeyError, OSError) as error:
            run.status, run.error = StrategyRunStatus.FAILED, str(error) or "策略运行超时"
        finally:
            if process.poll() is None:
                process.kill()
            process.wait()
            if process.stdin:
                with suppress(OSError):
                    process.stdin.close()
            if process.stdout:
                process.stdout.close()
            reader.shutdown(wait=False, cancel_futures=True)
        return run

    def _apply_result(self, run: StrategyRun, payload: object) -> None:
        if not isinstance(payload, dict):
            run.status, run.error = StrategyRunStatus.FAILED, "策略子进程返回无效结果"
            return
        run.factor_metrics = dict(payload.get("factor_metrics", {}))
        run.factor_event_id = str(payload.get("factor_event_id", ""))
        raw_stdout = str(payload.get("stdout", ""))
        if len(raw_stdout.encode("utf-8")) > self.output_limit:
            run.status, run.error = StrategyRunStatus.FAILED, "策略输出超过限制"
            run.stdout = raw_stdout.encode("utf-8")[: self.output_limit].decode(
                "utf-8", errors="ignore"
            )
            return
        run.stdout = raw_stdout
        run.error = str(payload["error"]) if payload.get("error") else None
        if not payload.get("ok"):
            run.status = StrategyRunStatus.FAILED
            return
        try:
            run.signals = [
                Signal(
                    str(item["symbol"]),
                    str(item["action"]),
                    Decimal(str(item["quantity"])),
                    str(item.get("reason", "")),
                    Decimal(str(item["trigger_price"]))
                    if item.get("trigger_price") is not None
                    else None,
                    str(item["trigger_operator"]) if item.get("trigger_operator") else None,
                    Decimal(str(item["ratio"])) if item.get("ratio") is not None else None,
                    Decimal(str(item["ratio_basis"]))
                    if item.get("ratio_basis") is not None
                    else None,
                    Decimal(str(item["reference_price"]))
                    if item.get("reference_price") is not None
                    else None,
                )
                for item in payload["signals"]
            ]
        except (KeyError, TypeError, ValueError, ArithmeticError):
            run.status, run.error = StrategyRunStatus.FAILED, "策略信号格式无效"
            return
        if any(
            signal.action not in {"buy", "sell"}
            or not signal.quantity.is_finite()
            or signal.quantity < 0
            or signal.trigger_operator not in {None, "lte", "gte"}
            or (
                signal.ratio is not None
                and (not signal.ratio.is_finite() or not 0 < signal.ratio <= 1)
            )
            or (
                signal.ratio_basis is not None
                and (not signal.ratio_basis.is_finite() or signal.ratio_basis < 0)
            )
            or (
                signal.trigger_price is not None
                and (not signal.trigger_price.is_finite() or signal.trigger_price <= 0)
            )
            or (
                signal.reference_price is not None
                and (not signal.reference_price.is_finite() or signal.reference_price <= 0)
            )
            for signal in run.signals
        ):
            run.status, run.error = StrategyRunStatus.FAILED, "策略信号数值或触发条件无效"
            return
        state = payload.get("state", {})
        if (
            not isinstance(state, dict)
            or len(json.dumps(state, ensure_ascii=True).encode()) > 256 * 1024
        ):
            run.status, run.error = StrategyRunStatus.FAILED, "策略状态格式或大小无效"
            return
        run.state = state
        run.mock_usage = list(payload.get("mock_usage", []))
        run.status = StrategyRunStatus.SUCCEEDED


class StreamingStrategyRunner:
    """单个回测任务复用受限子进程，逐日发送新增行情而非全量历史。"""

    def __init__(
        self,
        version: StrategyVersion,
        parameters: dict[str, object],
        *,
        timeout_seconds: float = 30,
        output_limit: int = 65536,
        result_limit: int = 8 * 1024 * 1024,
    ) -> None:
        self.version = version
        self.parameters = parameters
        self.timeout_seconds = timeout_seconds
        self.result_limit = result_limit
        self._decoder = SubprocessStrategyRunner(timeout_seconds, output_limit, result_limit)
        self._corporate_snapshot: list[dict[str, Any]] | None = None
        child = Path(__file__).with_name("child.py")
        environment = {
            key: value
            for key, value in os.environ.items()
            if not any(token in key.upper() for token in ("SECRET", "TOKEN", "PASSWORD", "KEY"))
        }
        self._process = subprocess.Popen(
            [sys.executable, "-I", str(child), "--stream"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            bufsize=1,
            env=environment,
        )
        self._reader = ThreadPoolExecutor(max_workers=1, thread_name_prefix="strategy-stream")
        try:
            ready = self._exchange({"source_code": version.source_code, "parameters": parameters})
            if not ready.get("ok") or not ready.get("ready"):
                raise RuntimeError(str(ready.get("error") or "策略子进程初始化失败"))
        except Exception:
            self.close()
            raise

    def __enter__(self) -> StreamingStrategyRunner:
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()

    def close(self) -> None:
        process = self._process
        if process.poll() is None:
            try:
                assert process.stdin is not None
                process.stdin.write('{"stop":true}\n')
                process.stdin.flush()
                process.wait(timeout=1)
            except (BrokenPipeError, OSError, subprocess.TimeoutExpired):
                process.kill()
                process.wait()
        for pipe in (process.stdin, process.stdout):
            if pipe is not None:
                # 子进程已退出时close可能再次flush失败，不覆盖原始执行结果。
                with suppress(OSError):
                    pipe.close()
        self._reader.shutdown(wait=False, cancel_futures=True)

    def _exchange(self, request: dict[str, object]) -> dict[str, Any]:
        assert self._process.stdin is not None and self._process.stdout is not None

        # Windows 子进程默认控制台编码未必是 UTF-8；行协议保持纯 ASCII。
        stdin, stdout = self._process.stdin, self._process.stdout

        def exchange_line():
            stdin.write(json.dumps(request, ensure_ascii=True, default=str) + "\n")
            stdin.flush()
            return stdout.readline(self.result_limit + 1)

        future = self._reader.submit(exchange_line)
        try:
            line = future.result(timeout=self.timeout_seconds)
        except FutureTimeoutError:
            self._process.kill()
            self._process.wait()
            raise
        except OSError as error:
            raise RuntimeError(f"策略子进程通信失败（exit_code={self._process.poll()}）") from error
        if not line:
            code = self._process.poll()
            raise RuntimeError(f"策略子进程已退出（exit_code={code}）")
        if len(line.encode("utf-8")) > self.result_limit:
            raise RuntimeError("策略结果超过传输限制")
        payload = json.loads(line)
        if not isinstance(payload, dict):
            raise RuntimeError("策略子进程返回无效结果")
        return payload

    def run_day(
        self,
        trading_day: date,
        *,
        expire_before: date,
        prior_before: list[dict[str, object]],
        prior_after: list[dict[str, object]],
        today_after: list[dict[str, object]],
        today_symbols: list[str],
        current_prices: dict[str, Any],
        records: dict[str, object] | None = None,
    ) -> list[StrategyRun]:
        request = _day_request(
            trading_day,
            expire_before,
            prior_before,
            prior_after,
            today_after,
            today_symbols,
            current_prices,
            records,
        )
        return self._run_request(
            trading_day, ("before_market", "on_market", "after_market"), request
        )

    def run_phase(
        self,
        trading_day: date,
        *,
        phase: str,
        expire_before: date,
        prior_before: list[dict[str, object]],
        prior_after: list[dict[str, object]],
        today_after: list[dict[str, object]],
        today_symbols: list[str],
        current_prices: dict[str, Any],
        positions: dict[str, str],
        cash: str,
        records: dict[str, object] | None = None,
        costs: dict[str, str] | None = None,
        runtime: str = "backtest",
        allow_mock: bool = False,
        decision_at: str | None = None,
        fee_rate: str = "0.0003",
        slippage_rate: str = "0",
        prior_intraday: list[dict[str, object]] | None = None,
        price_policy: str | None = None,
        corporate_actions: list[dict[str, Any]] | None = None,
        receivable_cash: str = "0",
        locked_shares: dict[str, str] | None = None,
        records_delta: bool = False,
    ) -> StrategyRun:
        request = _day_request(
            trading_day,
            expire_before,
            prior_before,
            prior_after,
            today_after,
            today_symbols,
            current_prices,
            records,
        )
        request.update({"phase": phase, "positions": dict(positions), "cash": cash})
        request.update(
            price_policy=price_policy,
            corporate_actions=corporate_actions or [],
            receivable_cash=receivable_cash,
            locked_shares=locked_shares or {},
        )
        if corporate_actions is self._corporate_snapshot:
            request.pop("corporate_actions", None)
        else:
            self._corporate_snapshot = corporate_actions
        request["prior_intraday"] = prior_intraday or []
        request.update(
            {
                "costs": costs or {},
                "runtime": runtime,
                "allow_mock": allow_mock,
                "fee_rate": fee_rate,
                "slippage_rate": slippage_rate,
                "records_delta": records_delta,
            }
        )
        if decision_at:
            request["decision_at"] = decision_at
        return self._run_request(trading_day, (phase,), request)[0]

    def _run_request(
        self, trading_day: date, phases: tuple[str, ...], request: dict[str, object]
    ) -> list[StrategyRun]:
        runs = [
            StrategyRun(
                f"run-{self.version.id}-{trading_day.isoformat()}-{phase}",
                self.version.id,
                StrategyRunStatus.RUNNING,
                self.parameters,
            )
            for phase in phases
        ]
        try:
            payload = self._exchange(request)
        except FutureTimeoutError:
            for run in runs:
                run.status, run.error = (
                    StrategyRunStatus.TIMED_OUT,
                    f"策略单阶段运行超过 {self.timeout_seconds:g} 秒",
                )
            return runs
        except (OSError, RuntimeError, json.JSONDecodeError) as error:
            for run in runs:
                run.status, run.error = StrategyRunStatus.FAILED, str(error)
            return runs
        results = payload.get("results", [])
        if not payload.get("ok") or not isinstance(results, list) or len(results) != len(runs):
            for run in runs:
                run.status = StrategyRunStatus.FAILED
                run.error = str(payload.get("error") or "策略子进程返回无效结果")
            return runs
        for run, result in zip(runs, results, strict=True):
            self._decoder._apply_result(run, result)
        return runs


def _day_request(
    trading_day: date,
    expire_before: date,
    prior_before: list[dict[str, object]],
    prior_after: list[dict[str, object]],
    today_after: list[dict[str, object]],
    today_symbols: list[str],
    current_prices: dict[str, Any],
    records: dict[str, object] | None,
) -> dict[str, object]:
    def price_rows(rows: list[dict[str, object]]) -> list[dict[str, object]]:
        return [
            {
                name: row[name]
                for name in (
                    "symbol",
                    "trading_day",
                    "available_at",
                    "open",
                    "high",
                    "low",
                    "close",
                    "volume",
                    "amount",
                    "source",
                    "adjustment",
                    "archive_sha256",
                )
                if name in row
            }
            for row in rows
        ]

    return {
        "trading_day": trading_day.isoformat(),
        "expire_before": expire_before.isoformat(),
        "prior_before": price_rows(prior_before),
        "prior_after": price_rows(prior_after),
        "today_after": price_rows(today_after),
        "today_symbols": today_symbols,
        "current_prices": current_prices,
        "records": records or {},
    }
