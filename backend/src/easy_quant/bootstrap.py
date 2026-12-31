from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any, cast

from sqlalchemy.orm import Session

from easy_quant.application.services.acquisition import AcquisitionService, ExponentialRetry
from easy_quant.application.services.authentication import AuthenticationService
from easy_quant.application.services.market_data_sync import (
    MarketDataSyncService,
    validate_daily_response,
    validate_live_quote_response,
    validate_securities_response,
)
from easy_quant.config import BACKEND_ROOT, Settings, get_settings
from easy_quant.domain.market_data.indices import is_index
from easy_quant.infrastructure.core import SystemClock, SystemSleeper, UuidGenerator
from easy_quant.infrastructure.data_sources.akshare.adapters import AkShareSource
from easy_quant.infrastructure.data_sources.akshare.daily import (
    AkShareDailySource,
    decode_sina_index,
)
from easy_quant.infrastructure.data_sources.eastmoney.adapters import EastMoneySource
from easy_quant.infrastructure.data_sources.eastmoney.client import EastMoneyClient
from easy_quant.infrastructure.data_sources.tencent.adapters import TencentDailySource
from easy_quant.infrastructure.data_sources.tencent.quotes import TencentQuoteSource
from easy_quant.infrastructure.persistence.factor_statistics import (
    InMemoryFactorStatistics,
    SqlFactorStatistics,
)
from easy_quant.infrastructure.persistence.repositories.identity import SqlAlchemyIdentityRepository
from easy_quant.infrastructure.persistence.repositories.jobs import SqlAlchemyJobRepository
from easy_quant.infrastructure.persistence.repositories.live_actions import (
    InMemoryLiveTrackingStore,
    SqlLiveTrackingStore,
)
from easy_quant.infrastructure.persistence.repositories.raw_cache import (
    SqlAlchemyCompressedRawCache,
)
from easy_quant.infrastructure.persistence.repositories.runtime import (
    InMemoryBacktestStore,
    InMemoryMarketDataStore,
    SqlAlchemyBacktestStore,
    SqlAlchemyMarketDataStore,
)
from easy_quant.infrastructure.persistence.repositories.runtime_documents import (
    SqlCollectionCheckpoints,
    SqlJsonDict,
    SqlJsonList,
)
from easy_quant.infrastructure.persistence.repositories.strategies import (
    InMemoryStrategyRepository,
    SqlAlchemyStrategyRepository,
)
from easy_quant.infrastructure.persistence.session import (
    create_database_engine,
    create_scoped_session,
    create_session_factory,
)
from easy_quant.infrastructure.security import SecretBox

_DAILY_BARS_DESCRIPTION = "保存不复权原价；研究复权须核验公司行为，指数不复权"
_TENCENT_DAILY_SOURCE = {"key": "tencent", "name": "腾讯行情", "enabled": True}
_TRADING_STATUS_DESCRIPTION = "盘后自动确认停牌及真实成交复牌；不以行情缺失或预计复牌日推断状态"


def _refresh_dataset_description(datasets: Any) -> None:
    for index, dataset in enumerate(list(datasets)):
        if dataset.get("key") == "daily-bars" and dataset.get("description") in {
            "前复权日线开高低收与成交量",
            "日线行情；公开接口提供前复权，通达信全量导入为不复权",
            "股票沿用已有复权口径；指数固定不复权",
        }:
            dataset["description"] = _DAILY_BARS_DESCRIPTION
            datasets[index] = dataset
        if dataset.get("key") == "trading-status" and (
            dataset.get("name") != "停复牌状态"
            or dataset.get("description") != _TRADING_STATUS_DESCRIPTION
        ):
            dataset.update(name="停复牌状态", description=_TRADING_STATUS_DESCRIPTION)
            datasets[index] = dataset


def _ensure_independent_daily_source(datasets: Any) -> None:
    for index, dataset in enumerate(list(datasets)):
        if dataset.get("key") != "daily-bars":
            continue
        sources = list(dataset.get("sources", []))
        if any(source.get("key") == "tencent" for source in sources):
            continue
        dataset["sources"] = [*sources, dict(_TENCENT_DAILY_SOURCE)]
        datasets[index] = dataset


def ensure_dataset_catalog(datasets: Any) -> list[dict[str, Any]]:
    unique: dict[str, dict[str, Any]] = {}
    for row in datasets:
        # 来源编辑也读取同 key 的第一条；目录去重不能覆盖用户已保存的配置。
        unique.setdefault(row["key"], row)
    rows = list(unique.values())
    keys = {row["key"] for row in rows}
    for dataset in _default_datasets():
        if dataset["key"] not in keys:
            datasets.append(dataset)
            rows.append(dataset)
        elif dataset["key"] in {
            "financial-indicators",
            "pledge-ratios",
            "securities",
            "security-status",
            "market-values",
        }:
            current = next(row for row in rows if row["key"] == dataset["key"])
            original_sources = current["sources"]
            legacy_enabled = any(source.get("enabled", True) for source in original_sources)
            current["sources"] = [
                source
                for source in original_sources
                if source["key"]
                not in (
                    {"eastmoney", "akshare"}
                    if dataset["key"] in {"securities", "security-status", "market-values"}
                    else {"akshare"}
                )
            ]
            present = {row["key"] for row in current["sources"]}
            additions = [
                {**source, "enabled": legacy_enabled}
                for source in dataset["sources"]
                if source["key"] not in present
            ]
            if additions or len(current["sources"]) != len(original_sources):
                current["sources"] = [*current["sources"], *additions]
                index = next(
                    index for index, row in enumerate(datasets) if row["key"] == current["key"]
                )
                datasets[index] = current
    return rows


def _default_datasets() -> list[dict[str, Any]]:
    from easy_quant.domain.market_data.fundamentals import FINANCIAL_DATASETS

    return [
        {
            "key": "market-overview",
            "name": "市场概览",
            "description": "指数与股票涨跌分布，收盘后缓存到下次盘前",
            "sources": [{"key": "tencent", "name": "腾讯行情", "enabled": True}],
        },
        {
            "key": "trading-status",
            "name": "停复牌状态",
            "description": _TRADING_STATUS_DESCRIPTION,
            "sources": [{"key": "eastmoney", "name": "东方财富", "enabled": True}],
        },
        {
            "key": "sw-industry-memberships",
            "name": "申万一至三级行业成分",
            "description": "当前分类快照，按实际采集时点可见，不伪造历史行业归属",
            "sources": [{"key": "akshare", "name": "AKShare", "enabled": True}],
        },
        {
            "key": "security-status",
            "name": "证券风险状态",
            "description": "随证券清单同步的 ST、上市日期及交易状态快照",
            "sources": [{"key": "sina", "name": "新浪财经（直连）", "enabled": True}],
        },
        {
            "key": "securities",
            "name": "证券列表",
            "description": "沪深股票代码、名称与交易所",
            "sources": [{"key": "sina", "name": "新浪财经（直连）", "enabled": True}],
        },
        {
            "key": "daily-bars",
            "name": "日线 K 线",
            "description": _DAILY_BARS_DESCRIPTION,
            "sources": [
                {"key": "akshare", "name": "AKShare", "enabled": True},
                {"key": "eastmoney", "name": "东方财富", "enabled": True},
                dict(_TENCENT_DAILY_SOURCE),
            ],
        },
        {
            "key": "trading-calendar",
            "name": "交易日历",
            "description": "交易日判断、上一交易日和盘后更新范围",
            "sources": [{"key": "akshare", "name": "AKShare", "enabled": True}],
        },
        {
            "key": "market-values",
            "name": "估值与市值",
            "description": "市盈率、市净率、总市值与流通市值",
            "sources": [{"key": "sina", "name": "新浪财经（直连）", "enabled": True}],
        },
        {
            "key": "pledge-ratios",
            "name": "股票质押率",
            "description": "股票质押比例与质押数量",
            "sources": [{"key": "eastmoney", "name": "东方财富", "enabled": True}],
        },
        {
            "key": "financial-indicators",
            "name": "财务指标",
            "description": "按报告期保存的历史财务分析指标",
            "sources": [
                {"key": "eastmoney", "name": "东方财富（直连）", "enabled": True},
                {"key": "sina", "name": "新浪财经（直连）", "enabled": True},
            ],
        },
        *[
            {
                "key": key,
                "name": name,
                "description": "按报告期/事件保存来源与可获知时间；不按天复制财报",
                "sources": [
                    {"key": "eastmoney", "name": "东方财富（直连）", "enabled": True},
                    *(
                        [{"key": "sina", "name": "新浪财经（直连）", "enabled": True}]
                        if key in {"balance-sheets", "income-statements", "cash-flow-statements"}
                        else []
                    ),
                ],
            }
            for key, name in FINANCIAL_DATASETS.items()
            if key != "financial-indicators"
        ],
    ]


@dataclass(slots=True)
class PlatformState:
    strategies: Any = field(default_factory=InMemoryStrategyRepository)
    datasets: Any = field(default_factory=_default_datasets)
    acquisitions: Any = field(default_factory=dict)
    backtests: dict[str, dict[str, Any]] = field(default_factory=dict)
    daily_bars: dict[tuple[str, str], dict[str, Any]] = field(default_factory=dict)
    instruments: dict[str, dict[str, Any]] = field(default_factory=dict)
    import_previews: Any = field(default_factory=dict)
    trading_days: set[str] = field(default_factory=set)
    market_records: dict[tuple[str, str], dict[str, Any]] = field(default_factory=dict)
    subscriptions: Any = field(default_factory=list)
    deliveries: Any = field(default_factory=list)
    live_instances: Any = field(default_factory=dict)
    recommendations: Any = field(default_factory=dict)
    operations: Any = field(default_factory=dict)
    portfolio_ledger: Any = field(default_factory=list)
    schedules: Any = field(default_factory=dict)
    jobs: Any = field(default_factory=list)
    audit_events: Any = field(default_factory=list)


@dataclass(slots=True)
class Container:
    factor_statistics: Any = field(default_factory=InMemoryFactorStatistics, init=False)
    settings: Settings
    authentication: AuthenticationService
    state: PlatformState = field(default_factory=PlatformState)
    market_data: Any = None
    backtests: Any = None
    database_session: Any = None
    source_calls: Any = None
    market_overview: Any = None
    data_sync: MarketDataSyncService | None = None
    financial_bulk: Any = None
    collection_checkpoints: Any = field(default_factory=dict)
    tdx_daily: Any = None
    equity_source: Any = None
    security_status_source: Any = None
    jobs: Any = None
    secret_box: SecretBox | None = None
    notification_channels: dict[str, Any] = field(default_factory=dict)
    live_tracking: Any = None
    resource_lifecycle: Any = None

    def __post_init__(self) -> None:
        from easy_quant.infrastructure.persistence.repositories.resource_lifecycle import (
            InMemoryResourceLifecycleStore,
        )

        if self.resource_lifecycle is None:
            self.resource_lifecycle = InMemoryResourceLifecycleStore(self)
        if self.live_tracking is None:
            self.live_tracking = InMemoryLiveTrackingStore(self.state)
        if self.secret_box is None:
            secret = (
                self.settings.credential_encryption_key.get_secret_value()
                if self.settings.credential_encryption_key is not None
                else self.settings.secret_key.get_secret_value()
            )
            self.secret_box = SecretBox(secret)
        if self.market_data is None:
            self.market_data = InMemoryMarketDataStore(
                self.state.daily_bars,
                self.state.instruments,
                self.state.trading_days,
                self.state.market_records,
            )
        if self.backtests is None:
            self.backtests = InMemoryBacktestStore(self.state.backtests)


def build_container(settings: Settings | None = None) -> Container:
    """装配真实运行时；所有环境都使用配置的数据库，不提供易失回退。"""

    settings = settings or get_settings()
    engine = create_database_engine(settings.database_url.get_secret_value())
    scoped = create_scoped_session(create_session_factory(engine))
    session = cast(Session, scoped)
    identity = SqlAlchemyIdentityRepository(session)
    strategies = SqlAlchemyStrategyRepository(session)
    datasets = SqlJsonList(session, "datasets")
    if not datasets:
        for dataset in _default_datasets():
            datasets.append(dataset)
    _refresh_dataset_description(datasets)
    _ensure_independent_daily_source(datasets)
    ensure_dataset_catalog(datasets)
    existing_keys = {item["key"] for item in datasets}
    for dataset in _default_datasets():
        if dataset["key"] not in existing_keys:
            datasets.append(dataset)
    state = PlatformState(
        strategies=strategies,
        datasets=datasets,
        acquisitions=SqlJsonDict(session, "acquisitions"),
        import_previews=SqlJsonDict(session, "import_previews"),
        subscriptions=SqlJsonList(session, "subscriptions"),
        deliveries=SqlJsonList(session, "deliveries"),
        live_instances=SqlJsonDict(session, "live_instances"),
        recommendations=SqlJsonDict(session, "recommendations"),
        operations=SqlJsonDict(session, "operations"),
        portfolio_ledger=SqlJsonList(session, "portfolio_ledger"),
        schedules=SqlJsonDict(session, "schedules"),
        jobs=SqlJsonList(session, "jobs"),
        audit_events=SqlJsonList(session, "audit_events"),
    )
    container = Container(
        settings=settings,
        authentication=AuthenticationService(identity, SystemClock(), UuidGenerator()),
        state=state,
        market_data=SqlAlchemyMarketDataStore(session),
        backtests=SqlAlchemyBacktestStore(session, create_session_factory(engine)),
        database_session=scoped,
        jobs=SqlAlchemyJobRepository(session, create_session_factory(engine)),
        live_tracking=SqlLiveTrackingStore(create_session_factory(engine)),
    )
    from easy_quant.infrastructure.persistence.repositories.resource_lifecycle import (
        SqlResourceLifecycleStore,
    )

    container.factor_statistics = SqlFactorStatistics(create_session_factory(engine))
    container.resource_lifecycle = SqlResourceLifecycleStore(create_session_factory(engine))
    raw_cache = SqlAlchemyCompressedRawCache(session, create_session_factory(engine))
    from easy_quant.infrastructure.persistence.source_calls import SourceCalls

    container.source_calls = SourceCalls(create_session_factory(engine))
    container.data_sync = _build_market_data_sync(container, raw_cache)
    import httpx

    from easy_quant.infrastructure.data_sources.tencent.overview import Overview

    container.market_overview = Overview(
        httpx.Client(timeout=3, trust_env=False), container.source_calls.record
    )
    from easy_quant.application.services.corporate_actions import sync_tdx_candidates
    from easy_quant.application.services.tdx_incremental import TdxDailyUpdateService
    from easy_quant.infrastructure.data_sources.cninfo_actions import CninfoEquitySource
    from easy_quant.infrastructure.imports.tdx_daily import OfficialDailyFeed
    from easy_quant.infrastructure.persistence.repositories.tdx_daily import SqlDailyStore

    container.equity_source = CninfoEquitySource()
    import baostock

    from easy_quant.infrastructure.data_sources.baostock_security_status import (
        BaoStockSecurityStatusSource,
    )

    container.security_status_source = BaoStockSecurityStatusSource(
        baostock, sleeper=SystemSleeper().sleep
    )
    catalog_checked_at = None
    daily_store = SqlDailyStore(create_session_factory(engine), SystemClock().now)

    def receive_corporate_archive(_payload):
        nonlocal catalog_checked_at
        catalog_checked_at = SystemClock().now()

    def publish_tdx_prices():
        from easy_quant.application.services.tdx_price_sync import prepare_tdx_prices

        archive = BACKEND_ROOT / ".local-data/tdx/daily/gbbq.zip"
        if archive.exists():
            session.expire_all()
            checked_at = SystemClock().now()
            payload = archive.read_bytes()
            sync_tdx_candidates(
                container.market_data, payload, checked_at, keep_alive=daily_store.keep_alive
            )
            prepare_tdx_prices(
                container.market_data,
                payload,
                checked_at,
                apply=True,
                force_rebuild=True,
                catalog_checked_at=catalog_checked_at,
                progress=lambda _item: daily_store.keep_alive(),
            )

    container.tdx_daily = TdxDailyUpdateService(
        OfficialDailyFeed(
            httpx.Client(timeout=60, follow_redirects=True, trust_env=False),
            BACKEND_ROOT / ".local-data/tdx/daily",
            corporate_archive=receive_corporate_archive,
            keep_alive=daily_store.keep_alive,
        ),
        daily_store,
        SystemClock().now,
        after_update=publish_tdx_prices,
    )
    encryption_secret = (
        settings.credential_encryption_key.get_secret_value()
        if settings.credential_encryption_key is not None
        else settings.secret_key.get_secret_value()
    )
    container.secret_box = SecretBox(encryption_secret)
    container.notification_channels = _build_notification_channels(settings)
    if not identity.has_any_user():
        container.authentication.initialize_admin(
            settings.initial_admin_username, settings.initial_admin_password.get_secret_value()
        )
    from easy_quant.application.services.data_schedules import ensure_data_schedule

    with container.resource_lifecycle.guard():
        scoped.rollback()
        from easy_quant.watch import ensure_watch_schedule

        ensure_watch_schedule(state.schedules, container.authentication.clock.now())
        ensure_data_schedule(
            state.schedules, container.authentication.clock.now(), settings.daily_data_publish_time
        )
    scoped.remove()
    return container


def _build_notification_channels(settings: Settings) -> dict[str, Any]:
    import httpx

    from easy_quant.infrastructure.notifications.bot_webhooks import BotWebhookChannel
    from easy_quant.infrastructure.notifications.email import EmailChannel
    from easy_quant.infrastructure.notifications.ntfy import NtfyChannel

    channels: dict[str, Any] = {
        "ntfy": NtfyChannel(httpx.Client(timeout=10.0), settings.ntfy_base_url)
    }
    bot_channel = BotWebhookChannel(httpx.Client(timeout=10.0), SystemClock())
    channels.update({key: bot_channel for key in ("dingtalk", "feishu", "wecom")})
    if settings.smtp_host and settings.smtp_sender:
        channels["email"] = EmailChannel(
            settings.smtp_host,
            settings.smtp_port,
            settings.smtp_sender,
            settings.smtp_username,
            settings.smtp_password.get_secret_value() if settings.smtp_password else None,
        )
    return channels


def _build_market_data_sync(container: Container, raw_cache: Any) -> MarketDataSyncService:
    import akshare as ak
    import httpx
    import pandas as pd

    from easy_quant.infrastructure.data_sources.financial_bulk import EastMoneyBulkFinancialSource
    from easy_quant.infrastructure.data_sources.request_budget import before_data_request

    def data_client(**kwargs):
        return httpx.Client(event_hooks={"request": [before_data_request]}, **kwargs)

    container.financial_bulk = EastMoneyBulkFinancialSource(
        data_client(timeout=20.0, trust_env=False)
    )
    container.collection_checkpoints = SqlCollectionCheckpoints(
        container.database_session, "collection_checkpoints"
    )
    clock, sleeper = SystemClock(), SystemSleeper()
    eastmoney = EastMoneySource(EastMoneyClient(data_client(timeout=20.0)))

    from easy_quant.infrastructure.data_sources.sina_market import SinaMarketSource

    sina_market = SinaMarketSource(data_client(timeout=20.0, trust_env=False))
    ak_stocks = AkShareSource(
        {
            "daily-bars": lambda **parameters: ak.stock_zh_a_hist(
                symbol=str(parameters["symbol"]),
                period="daily",
                start_date=str(parameters["start_date"]).replace("-", ""),
                end_date=str(parameters["end_date"]).replace("-", ""),
                adjust="" if parameters.get("adjustment", "qfq") == "none" else "qfq",
            )
        }
    )

    daily_ak = AkShareDailySource(data_client(timeout=20.0), ak_stocks, decode_sina_index)
    tencent_stocks = AkShareSource(
        {
            "daily-bars": lambda **parameters: ak.stock_zh_a_hist_tx(
                symbol=str(parameters["symbol"])
                if is_index(str(parameters["symbol"]))
                else (
                    "bj"
                    if str(parameters["symbol"]).startswith(("4", "8", "92"))
                    else "sh"
                    if str(parameters["symbol"]).startswith(("5", "6", "9"))
                    else "sz"
                )
                + str(parameters["symbol"]),
                start_date=str(parameters["start_date"]).replace("-", ""),
                end_date=str(parameters["end_date"]).replace("-", ""),
                adjust="" if parameters.get("adjustment", "qfq") == "none" else "qfq",
                timeout=20,
            )
        },
        key="tencent",
    )
    daily_tencent = TencentDailySource(data_client(timeout=20.0), tencent_stocks)
    calendar_ak = AkShareSource(
        {"trading-calendar": lambda **_: (before_data_request(), ak.tool_trade_date_hist_sina())[1]}
    )
    from easy_quant.infrastructure.data_sources.pledge_bulk import EastMoneyPledgeSource

    pledge_em = EastMoneyPledgeSource(data_client(timeout=20.0, trust_env=False))

    from easy_quant.infrastructure.data_sources.sw import enrich_industries

    def industry_memberships(**_parameters):

        rows = []
        before_data_request()
        catalog = ak.index_realtime_sw(symbol="一级行业")
        codes = catalog["指数代码"].astype(str).str.split(".").str[0]
        if len(codes) != 31 or codes.nunique() != 31 or not codes.str.fullmatch(r"801\d{3}").all():
            raise ValueError("申万一级行业目录不完整")
        for code, name in zip(codes, catalog["指数名称"], strict=True):
            before_data_request()
            members = ak.index_component_sw(symbol=code)
            if members.empty:
                raise ValueError(f"申万行业 {code} 成分为空")
            for _, member in members.iterrows():
                rows.append(
                    {
                        "symbol": str(member["证券代码"]).zfill(6),
                        "industry_code": code,
                        "industry_name": str(name),
                        "classification": "sw",
                        "level": 1,
                    }
                )
        if not rows:
            raise ValueError("申万行业成分为空")
        enrich_industries(rows, ak, before_data_request)
        return pd.DataFrame(rows)

    industry_ak = AkShareSource({"sw-industry-memberships": industry_memberships})

    from easy_quant.domain.market_data.fundamentals import FINANCIAL_DATASETS
    from easy_quant.infrastructure.data_sources.financial_normalization import (
        validate_financial_response,
    )
    from easy_quant.infrastructure.data_sources.financial_sources import (
        EastMoneyFinancialSource,
        SinaFinancialSource,
    )

    financial_em = EastMoneyFinancialSource(data_client(timeout=20.0, trust_env=False))
    financial_sina = SinaFinancialSource(data_client(timeout=20.0, trust_env=False))
    financial_acquisitions = {
        key: AcquisitionService(
            [financial_em, *([financial_sina] if key in financial_sina.reports else [])],
            raw_cache,
            clock,
            sleeper,
            retry=ExponentialRetry(max_attempts=2, base_seconds=0.5),
            shuffle=lambda sources: None,
            validate=validate_financial_response,
            retry_by_round=True,
        )
        for key in FINANCIAL_DATASETS
    }

    def acquisition(
        sources: list[Any], *, daily: bool = False, securities: bool = False
    ) -> AcquisitionService:
        return AcquisitionService(
            sources,
            raw_cache,
            clock,
            sleeper,
            retry=ExponentialRetry(max_attempts=2, base_seconds=0.5),
            validate=validate_daily_response
            if daily
            else validate_securities_response
            if securities
            else None,
        )

    # Only selected symbols; independent clients prevent general sync timeouts and
    # environment proxy settings from delaying the latency-sensitive quote path.
    quotes_acquisition = AcquisitionService(
        [
            TencentQuoteSource(httpx.Client(timeout=3.0, trust_env=False)),
            EastMoneySource(EastMoneyClient(httpx.Client(timeout=3.0, trust_env=False))),
        ],
        raw_cache,
        clock,
        sleeper,
        retry=ExponentialRetry(max_attempts=2, base_seconds=0.25),
        freshness=timedelta(seconds=30),
        shuffle=lambda sources: None,
        validate=validate_live_quote_response,
        retry_by_round=True,
    )

    sync = MarketDataSyncService(
        {
            "securities": acquisition([sina_market], securities=True),
            "trading-status": acquisition([eastmoney]),
            "daily-bars": acquisition([daily_ak, eastmoney, daily_tencent], daily=True),
            "trading-calendar": acquisition([calendar_ak]),
            "live-quotes": quotes_acquisition,
            "market-values": acquisition([sina_market]),
            "pledge-ratios": acquisition([pledge_em]),
            **financial_acquisitions,
            "sw-industry-memberships": acquisition([industry_ak]),
        },
        container.market_data,
    )
    if container.source_calls:
        for service in sync.acquisitions.values():
            if isinstance(service, AcquisitionService):
                service.record_call = container.source_calls.record
    return sync


def build_worker():
    from datetime import UTC, datetime, time
    from zoneinfo import ZoneInfo

    from easy_quant.application.services.scheduled_tasks import next_run
    from easy_quant.domain.market_data.calendar import TradingCalendar
    from easy_quant.domain.scheduling.entities import ScheduledTask, ScheduleKind
    from easy_quant.worker.handlers.backtests import register_backtest_handlers
    from easy_quant.worker.handlers.live_tracking import register_live_handlers
    from easy_quant.worker.handlers.market_data import register_market_data_handlers
    from easy_quant.worker.handlers.notifications import register_notification_handlers
    from easy_quant.worker.handlers.strategies import register_strategy_handlers
    from easy_quant.worker.registry import JobHandlerRegistry
    from easy_quant.worker.runner import Worker

    settings = get_settings()
    container = build_container(settings)
    registry = JobHandlerRegistry()
    register_market_data_handlers(registry, container)
    from easy_quant.watch import register_watch

    register_watch(registry, container)
    register_strategy_handlers(registry, container)
    register_backtest_handlers(registry, container)
    register_live_handlers(registry, container)
    register_notification_handlers(registry, container)

    def advance_schedule(schedule_id: str, schedule: dict[str, object], now: datetime) -> None:
        raw_configuration = schedule.get("configuration", {})
        configuration = raw_configuration if isinstance(raw_configuration, dict) else {}
        task = ScheduledTask(
            schedule_id,
            str(schedule["task_type"]),
            ScheduleKind(str(schedule.get("schedule_kind", "cron"))),
            str(schedule.get("schedule_expression", "0 18 * * 1-5")),
            str(schedule.get("timezone", "Asia/Shanghai")),
            {str(key): value for key, value in configuration.items()},
            now,
        )
        schedule["next_run_at"] = next_run(task, now).isoformat()
        container.state.schedules[schedule_id] = schedule

    def pump_schedules() -> None:
        with container.resource_lifecycle.guard():
            if container.database_session is not None:
                container.database_session.rollback()
            pump_schedules_locked()

    def pump_schedules_locked() -> None:
        from easy_quant.application.services.live_schedules import reconcile_live_schedules

        reconcile_live_schedules(container)
        now = container.authentication.clock.now()
        for schedule_id, schedule in list(container.state.schedules.items()):
            if not schedule.get("enabled", True):
                continue
            job_type = str(schedule["task_type"])
            payload = dict(schedule.get("configuration", {}))
            local_now = now.astimezone(ZoneInfo("Asia/Shanghai"))
            if job_type == "live-analysis" and payload.get("phase") == "on_market":
                run_time = time.fromisoformat(container.settings.intraday_run_time)
                expression = f"{run_time.minute} {run_time.hour} * * 1-5"
                if not schedule.get("custom_expression") and (
                    schedule.get("schedule_kind") != "cron"
                    or schedule.get("schedule_expression") != expression
                ):
                    schedule["schedule_kind"] = "cron"
                    schedule["schedule_expression"] = expression
                    schedule["next_run_at"] = (
                        datetime.combine(local_now.date(), run_time, local_now.tzinfo)
                        .astimezone(UTC)
                        .isoformat()
                    )
                    container.state.schedules[schedule_id] = schedule
            if job_type == "live-analysis" and payload.get("phase") == "after_market":
                instance = container.state.live_instances.get(str(payload.get("instance_id")))
                if instance is not None and not instance.get("after_market_enabled", False):
                    schedule["enabled"] = False
                    container.state.schedules[schedule_id] = schedule
                    continue
            next_run_at = schedule.get("next_run_at")
            if not next_run_at or datetime.fromisoformat(str(next_run_at)) > now:
                continue
            calendar = TradingCalendar(container.market_data.list_trading_days() or None)
            local_now = now.astimezone(ZoneInfo("Asia/Shanghai"))
            if job_type == "live-analysis":
                phase = payload.get("phase")
                if phase == "on_market" and not schedule.get("custom_expression"):
                    run_time = time.fromisoformat(container.settings.intraday_run_time)
                    schedule["schedule_kind"] = "cron"
                    schedule["schedule_expression"] = f"{run_time.minute} {run_time.hour} * * 1-5"
                    if local_now.time() < run_time:
                        # 历史间隔计划迁移到系统统一时刻。
                        advance_schedule(schedule_id, schedule, now)
                        continue
                in_morning = time(9, 30) <= local_now.time() <= time(11, 30)
                in_afternoon = time(13, 0) <= local_now.time() <= time(15, 0)
                if not calendar.is_trading_day(local_now.date()) or (
                    phase == "on_market" and not (in_morning or in_afternoon)
                ):
                    advance_schedule(schedule_id, schedule, now)
                    continue
            if job_type == "market-data-acquisition" and payload.get("mode") == "daily-update":
                payload["end_day"] = calendar.freshness(
                    first_day=None, last_day=None, now=now
                ).recommended_end_day.isoformat()
                payload["start_day"] = payload["end_day"]
                payload["symbols"] = [
                    str(item["symbol"]) for item in container.market_data.list_instruments()
                ]
                payload["dataset_key"] = "daily-bars"
            from easy_quant.domain.scheduling.entities import Job

            if job_type == "live-analysis":
                instance = container.state.live_instances.get(str(payload.get("instance_id")), {})
                payload["live_name"] = instance.get("name") or payload.get("instance_id")
            due = str(next_run_at)
            container.jobs.enqueue(
                Job(
                    UuidGenerator().new(),
                    "market-data-collection" if job_type == "market-data-nightly" else job_type,
                    f"{schedule_id}:{due}",
                    payload,
                    now,
                )
            )
            advance_schedule(schedule_id, schedule, now)

    return Worker(
        worker_id="single-worker",
        jobs=container.jobs,
        handlers=registry,
        clock=SystemClock(),
        sleeper=SystemSleeper(),
        poll_seconds=settings.worker_poll_seconds,
        poll_hook=pump_schedules,
        session_cleanup=container.database_session.remove
        if container.database_session is not None
        else None,
        failure_hook=container.database_session.rollback
        if container.database_session is not None
        else None,
    )
