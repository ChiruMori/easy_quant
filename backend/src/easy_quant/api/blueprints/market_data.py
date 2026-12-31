from datetime import date, datetime
from uuid import uuid4

from flask import Blueprint, g, request

from easy_quant.api.dependencies import get_container
from easy_quant.api.middleware.auth import require_admin, require_user
from easy_quant.api.resource_lifecycle import resource_mutation
from easy_quant.api.responses import success
from easy_quant.domain.market_data.fundamentals import FIELD_METADATA, FINANCIAL_DATASETS
from easy_quant.domain.market_data.indices import ETF_CATALOG, INDEX_CATALOG
from easy_quant.domain.market_data.watch import FIELDS, parse
from easy_quant.domain.scheduling.entities import Job
from easy_quant.domain.shared.errors import ValidationError
from easy_quant.watch import configs, put, remove

blueprint = Blueprint("market_data", __name__, url_prefix="/api/v1/market-data")


def instrument_response(symbol: str):
    normalized = symbol.strip().lower().zfill(6)
    instrument = get_container().market_data.get_instrument(normalized)
    if instrument is None and normalized in (INDEX_CATALOG | ETF_CATALOG):
        instrument = {
            "symbol": normalized,
            "name": (INDEX_CATALOG | ETF_CATALOG)[normalized],
            "exchange": "上海证券交易所"
            if normalized.startswith(("sh", "5"))
            else "北京证券交易所"
            if normalized.startswith("bj")
            else "深圳证券交易所",
        }
    if normalized in ETF_CATALOG and instrument:
        from easy_quant.domain.market_data.research_actions import TDX_PRICE_DATASET

        publications = get_container().market_data.list_records(TDX_PRICE_DATASET, normalized)
        publication = max(
            publications, key=lambda row: str(row.get("available_at", "")), default={}
        )
        instrument = {
            **instrument,
            "price_coverage": {
                "start": publication.get("start_day"),
                "end": publication.get("end_day"),
                "issues": len(publication.get("issues", [])),
                "events": len(publication.get("events", [])),
            }
            if publication
            else None,
        }
    return success(instrument, status=200 if instrument is not None else 404)


def daily_bars_response(symbol: str):
    normalized = symbol.strip().lower().zfill(6)
    start_day = request.args.get("start_day", type=date.fromisoformat)
    end_day = request.args.get("end_day", type=date.fromisoformat)
    if request.args.get("history") == "decade" and start_day is None and end_day is None:
        from zoneinfo import ZoneInfo

        end_day = (
            get_container().authentication.clock.now().astimezone(ZoneInfo("Asia/Shanghai")).date()
        )
        try:
            start_day = end_day.replace(year=end_day.year - 10)
        except ValueError:
            start_day = end_day.replace(year=end_day.year - 10, day=28)
    rows = get_container().market_data.list_bars(start_day, end_day, normalized)
    mode = request.args.get("adjustment", "raw")
    if mode not in {"raw", "qfq", "hfq"}:
        raise ValidationError("复权方式必须为 raw、qfq 或 hfq")
    if mode != "raw" or request.args.get("as_of"):
        from easy_quant.application.services.corporate_actions import runtime_snapshot
        from easy_quant.domain.market_data.corporate_actions import CorporateActionBook

        container = get_container()
        try:
            as_of = (
                datetime.fromisoformat(request.args["as_of"])
                if request.args.get("as_of")
                else container.authentication.clock.now()
            )
            records = runtime_snapshot(container.market_data, [normalized])["corporate_actions"]
            if not request.args.get("as_of"):
                from easy_quant.application.services.price_reviews import chart_records

                records = chart_records(container.market_data, normalized, records)
            book = CorporateActionBook(records)
            if not request.args.get("as_of"):
                book = book.for_chart(normalized, rows, as_of)
            rows = book.adjust(
                rows,
                normalized,
                as_of,
                mode=mode,
                anchor=max(date.fromisoformat(str(row["trading_day"])) for row in rows)
                if rows and not request.args.get("as_of")
                else None,
            )
        except ValueError as error:
            raise ValidationError(str(error)) from error
    if request.args.get("history") in ("all", "decade"):
        return success(rows)
    return success(rows[-180:] if start_day is None and end_day is None else rows[-1000:])


@blueprint.get("/instruments/<symbol>")
@require_user
def get_instrument(symbol: str):
    return instrument_response(symbol)


@blueprint.get("/instruments/<symbol>/daily-bars")
@require_user
def get_daily_bars(symbol: str):
    return daily_bars_response(symbol)


DETAIL_DATASETS = {
    **FINANCIAL_DATASETS,
    "market-values": "估值与市值",
    "valuation-indicators": "估值指标",
    "pledge-ratios": "股票质押率",
    "sw-industry-memberships": "申万行业归属",
    "security-status": "证券状态与风险",
    "daily-bar-availability": "行情可用性",
    "corporate-actions": "公司行为与核验覆盖",
    "tdx-price-adjustments": "通达信价格复权发布",
    "tdx-equity-checks": "实际权益补齐检查",
}


@blueprint.get("/instruments/<symbol>/reports/<dataset>")
@require_user
def get_report_series(symbol: str, dataset: str):
    from easy_quant.platform_library.financials import visible_versions

    if dataset not in FINANCIAL_DATASETS or dataset == "company-profiles":
        raise ValidationError("不支持的报表数据集")
    container = get_container()
    normalized = symbol.strip().lower().zfill(6)
    if container.market_data.get_instrument(normalized) is None:
        return success(None, status=404)
    now = container.authentication.clock.now()
    rows = container.market_data.record_series(dataset, normalized, now)
    if len(rows) > 5000:
        raise ValidationError("该股票报告版本过多，请使用记录分页查看")
    sources = sorted({row.get("source", "") for row in rows})
    source = request.args.get("source") or (
        "eastmoney" if "eastmoney" in sources else next(iter(sources), "")
    )
    # 同一来源、逻辑记录仅使用当前可见版本；不混加来源和修订版本。
    items = visible_versions([row for row in rows if row.get("source", "") == source])
    return success(
        {
            "items": [
                {
                    key: value
                    for key, value in row.items()
                    if key not in {"raw_fields", "field_labels"}
                }
                for row in items
            ],
            "source": source,
            "sources": sources,
            "as_of": now.isoformat(),
        }
    )


@blueprint.get("/instruments/<symbol>/fundamentals")
@require_user
def get_fundamentals(symbol: str):
    container = get_container()
    normalized = symbol.strip().lower().zfill(6)
    if container.market_data.get_instrument(normalized) is None:
        return success(None, status=404)
    now = container.authentication.clock.now()
    counts = container.market_data.record_counts(normalized, now)
    return success(
        {
            "symbol": normalized,
            "as_of": now.isoformat(),
            "fields": {
                key: {"label": label, "unit": unit} for key, (label, unit) in FIELD_METADATA.items()
            },
            "datasets": [
                {"key": key, "name": name, "count": counts.get(key, 0)}
                for key, name in DETAIL_DATASETS.items()
            ],
        }
    )


@blueprint.get("/instruments/<symbol>/fundamentals/<dataset>")
@require_user
def get_fundamental_records(symbol: str, dataset: str):
    if dataset not in DETAIL_DATASETS:
        raise ValidationError("不支持的股票数据集")
    try:
        page = int(request.args.get("page", "1"))
        size = int(request.args.get("page_size", "10"))
    except ValueError as error:
        raise ValidationError("分页参数必须为整数") from error
    if not 1 <= page <= 100000 or not 1 <= size <= 50:
        raise ValidationError("页码或每页数量超出范围")
    container = get_container()
    normalized = symbol.strip().lower().zfill(6)
    if container.market_data.get_instrument(normalized) is None:
        return success(None, status=404)
    now = container.authentication.clock.now()
    return success(
        {
            "items": container.market_data.record_page(dataset, normalized, now, page, size),
            "total": container.market_data.record_counts(normalized, now).get(dataset, 0),
            "page": page,
            "page_size": size,
        }
    )


@blueprint.get("/coverage")
@require_user
def coverage():
    from .admin_market_data import coverage_response

    return coverage_response(with_prices=True)


@blueprint.get("/indices")
@require_user
def indices():
    return catalog_response(INDEX_CATALOG)


@blueprint.get("/etfs")
@require_user
def etfs():
    return catalog_response(ETF_CATALOG)


def quote_fields(values):
    return {
        "last_close": values[0] if values else None,
        "previous_close": values[1] if len(values) > 1 else None,
    }


def catalog_response(catalog):
    store = get_container().market_data
    search = request.args.get("search", "").strip().casefold()
    matches = [s for s, name in catalog.items() if search in (s + name).casefold()]
    keys = matches[:20]
    coverage = store.bar_coverage(keys) if keys else {}
    prices = store.recent_closes(list(coverage))
    return success(
        {
            "items": [
                {
                    "symbol": symbol,
                    "name": name,
                    "first_trading_day": str(row.get("first_day") or ""),
                    "last_trading_day": str(row.get("last_day") or ""),
                    "record_count": row.get("count", 0),
                    **quote_fields(prices.get(symbol, [])),
                }
                for symbol in keys
                for name in [catalog[symbol]]
                for row in [coverage.get(symbol, {})]
            ],
        }
    )


@blueprint.get("/industries")
@require_user
def industries():
    store = get_container().market_data
    now = get_container().authentication.clock.now()
    latest = {}
    timestamps = {}
    for row in store.list_records("sw-industry-memberships"):
        symbol = str(row.get("symbol", ""))
        stamp = str(row.get("available_at", ""))
        if (
            stamp
            and datetime.fromisoformat(stamp) <= now
            and (symbol not in timestamps or datetime.fromisoformat(stamp) >= timestamps[symbol])
        ):
            timestamps[symbol] = datetime.fromisoformat(stamp)
            latest[symbol] = {
                "name": row.get("industry_name"),
                "code": row.get("industry_code"),
                "second": row.get("industry_l2_name"),
                "secondCode": row.get("industry_l2_code"),
                "thirdCode": row.get("industry_l3_code"),
                "third": row.get("industry_l3_name"),
            }
    for item in store.list_instruments():
        key = str(item["symbol"])
        if item.get("status") == "delisted":
            latest.pop(key, None)
        elif key in latest:
            latest[key]["security"] = item.get("name", "")
    industry = request.args.get("industry")
    if industry:
        latest = {
            s: row
            for s, row in latest.items()
            if industry in (row["code"], row["secondCode"], row["thirdCode"])
        }
        for row in store.list_records("board-members", as_of=now):
            symbol = row["symbol"]
            if symbol in latest:
                latest[symbol]["tags"] = row["tags"][:10]
                latest[symbol]["extra"] = max(0, len(row["tags"]) - 10)
    return success(latest)


@blueprint.get("/overview")
@require_user
def overview():
    container = get_container()
    enabled = any(
        s["enabled"] and s["key"] == "tencent"
        for d in container.state.datasets
        if d["key"] == "market-overview"
        for s in d["sources"]
    )
    snapshot = (
        container.market_overview.read(container.market_data, container.authentication.clock.now())
        if enabled and container.market_overview
        else {}
    )
    if not snapshot:
        raise ValidationError("行情暂不可用")
    return success(snapshot)


@blueprint.get("/board-tags/<symbol>")
@require_user
def board_tags(symbol):
    app = get_container()
    rows = app.market_data.list_records(
        "board-members", symbol, as_of=app.authentication.clock.now()
    )
    return success(rows[0]["tags"] if rows else [])


@blueprint.get("/boards/<code>")
@require_user
def board_detail(code):
    app = get_container()
    members = []
    board = None
    for row in app.market_data.list_records("board-members", as_of=app.authentication.clock.now()):
        tag = next((t for t in row["tags"] if t["code"] == code), None)
        if tag:
            board = tag
            members.append(
                dict(
                    symbol=row["symbol"],
                    name=row["name"],
                    industry="、".join(t["name"] for t in row["tags"] if t["kind"] == "行业"),
                    metrics=row["metrics"],
                    day=row["day"],
                    updated=row["available_at"],
                )
            )
    if not board:
        raise ValidationError("板块暂无可用成分")
    return success(dict(**board, members=members))


@blueprint.get("/watches")
@require_user
def watches():
    store = get_container().market_data
    admin = g.current_user.role.value == "admin"
    latest = {
        r["symbol"]: r
        for r in sorted(store.list_records("watch-runs"), key=lambda r: r["available_at"])
    }
    items = []
    for uid, c in configs(store).items():
        if not admin and not c["enabled"]:
            continue
        last = latest.get(uid, {})
        item = {k: c[k] for k in ("id", "name", "description", "tags", "enabled")}
        if admin:
            item.update({k: c[k] for k in ("days", "show", "rule", "example")})
        items.append(
            dict(
                **item,
                count=last.get("count"),
                day=last.get("day"),
                pending=last.get("revision") != c.get("revision", c.get("available_at"))
                or not last,
            )
        )
    return success(dict(items=items, fields=FIELDS))


@blueprint.get("/watches/<uid>")
@require_user
def watch_detail(uid):
    store = get_container().market_data
    c = configs(store).get(uid)
    if not c or not c["enabled"]:
        raise ValidationError("观测未发布")
    last = max(store.list_records("watch-runs", uid), key=lambda r: r["available_at"], default={})
    hits = {
        s: v
        for r in store.list_records("watch-hits", uid)
        if r["batch"] == last.get("record_key")
        for s, v in r["values"].items()
    }
    members = []
    for r in store.list_records("board-members"):
        s = r["symbol"]
        if s in hits:
            metrics = dict(r["metrics"]) if r["day"] == last["day"] else {}
            if c["show"]:
                metrics["watch"] = hits[s]
            members.append(
                dict(
                    symbol=s,
                    name=r["name"],
                    industry="、".join(t["name"] for t in r["tags"] if t["kind"] == "行业"),
                    metrics=metrics,
                    day=last["day"],
                    updated=last["available_at"],
                )
            )
    return success(
        dict(
            name=c["name"],
            kind="指标观测",
            members=members,
            description=c["description"],
            example=c["example"],
            tags=c["tags"],
            show=c["show"],
            day=last.get("day"),
        )
    )


@blueprint.post("/watches")
@require_admin
@resource_mutation
def edit_watch():
    app = get_container()
    store = app.market_data
    now = app.authentication.clock.now()
    data = request.get_json()
    if not isinstance(data, dict):
        raise ValidationError("请提交观测配置")
    uid = data.get("id") or uuid4().hex[:16]
    if not isinstance(uid, str):
        raise ValidationError("编号错误")
    cfg = configs(store).get(uid)
    action = data.get("action")
    if action in ("test", "save"):
        fields = {k: data.get(k, "") for k in ("name", "description", "tags", "rule", "example")}
        if any(not isinstance(v, str) or len(v) > 3000 for v in fields.values()):
            raise ValidationError("字段须为3000字以内文本")
        days = data.get("days", 1)
        show = data.get("show", True)
        if type(days) is not int or not 1 <= days <= 3650 or type(show) is not bool:
            raise ValidationError("请检查保留天数和展示设置")
        if action == "test" or not cfg or fields["rule"] != cfg["rule"]:
            code = data.get("code")
            if not isinstance(code, str) or len(code) != 6:
                raise ValidationError("请输入六位股票代码")
            from easy_quant.domain.market_data.strength import stock_symbol

            if not stock_symbol(code):
                raise ValidationError("请输入股票代码，不支持基金与指数")
            inputs = store.list_records("watch-input", code)
            if not inputs:
                inputs = store.list_records("board-members", code)
            if not inputs:
                raise ValidationError("缺少该股数据，请先运行盘后观测任务")
            try:
                if "context." in fields["rule"]:
                    from datetime import timedelta

                    from easy_quant.application.services.watch_rules import evaluate_batch

                    end = date.fromisoformat(inputs[-1]["day"])
                    bars = store.list_bars(end - timedelta(days=400), end, code)
                    boards = store.list_records("board-members", code, as_of=now)
                    value, selected = evaluate_batch(
                        fields["rule"],
                        now,
                        {code: sorted(bars, key=lambda b: b["trading_day"])[-250:]},
                        {code: boards[-1]} if boards else {},
                        store,
                    )[code]
                else:
                    value, selected = parse(fields["rule"])(
                        {k: float(v) for k, v in inputs[-1]["metrics"].items()}
                    )
            except (KeyError, ValueError) as e:
                raise ValidationError(f"测试失败，检查规则或缺失字段 {e}") from e
            if action == "test":
                return success(dict(value=value, selected=selected, day=inputs[-1]["day"]))
        if not fields["name"].strip() or len(fields["name"]) > 30 or (data.get("id") and not cfg):
            raise ValidationError("请检查观测名称或编号")
        prior = cfg if cfg is not None and fields["rule"] == cfg["rule"] else None
        cfg = dict(
            **fields,
            custom_example=True,
            days=days,
            show=show,
            id=uid,
            enabled=prior["enabled"] if prior else False,
            revision=prior.get("revision", prior.get("available_at")) if prior else now.isoformat(),
        )
    elif not cfg:
        raise ValidationError("观测不存在")
    elif action == "run" and cfg["enabled"]:
        key = uuid4().hex
        job = app.jobs.enqueue(Job(key, "indicator-watch", "watch:" + key, {"ids": [uid]}, now))
        return success(dict(job=job.id))
    elif action == "delete":
        runs = store.list_records("watch-runs", uid)
        remove(store, uid, {r["record_key"] for r in runs})
        cfg = dict(id=uid, deleted=True)
    elif action == "toggle":
        cfg.setdefault("revision", cfg.get("available_at"))
        cfg["enabled"] = not cfg["enabled"]
    else:
        raise ValidationError("操作不可用")
    put(
        store,
        "config",
        uid,
        uid,
        now,
        **{k: v for k, v in cfg.items() if k not in ("record_key", "available_at", "symbol")},
    )
    return success(dict(id=uid))
