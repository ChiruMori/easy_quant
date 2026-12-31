# 平台库函数

## context.trading_day()

key — trading_day

name — 当前交易日

signature — context.trading_day()

description — 返回当前运行阶段的交易日，不读取行情；缺省时使用决策时点的上海日期。

parameters — 无

output — YYYY-MM-DD 字符串。

example — today = context.trading_day()

runtime — 快测、回测和实盘均使用注入的决策时点。

## context.history(symbol, dataset="daily-bars", *, adjustment="qfq")

key — history

name — 研究数据表

signature — context.history(symbol, dataset="daily-bars", *, adjustment="qfq")

description — 只读取决策时点可见数据，显式数值列转换为float64，日线按交易日升序；返回独立副本。

parameters — symbol：证券代码；dataset：数据集；adjustment：raw/qfq/hfq。

output — pandas.DataFrame；无记录为空表；证券代码保持字符串，缺失数值为NaN。

example — bars = context.history(symbol)
if not bars.empty:
    print(bars['close'].rolling(5).mean().iloc[-1])

runtime — 验证原价、公司行为覆盖与PIT；默认决策日锚定前复权，hfq以窗口首日为基准；成交量/额保留实际值，另提供adjusted_volume、adjusted_vwap。

## context.universe()

key — universe

name — 股票池

signature — context.universe()

description — 读取当前阶段已知行情和证券快照中的代码，包含已知的新上市股票；持仓分析应另行遍历 portfolio 的 positions。

parameters — 无

output — list[str]

example — symbols = context.universe()

runtime — 三个运行时一致。停牌和退市标的按平台规则排除。

## context.board_members(code)

key — board_members

name — 东方财富板块成分

signature — context.board_members(code)

description — 读取决策时点可见的行业或概念成分，按证券代码排序。

parameters — code 为东方财富板块代码。

output — list[str]

example — stocks = context.board_members('BK1130')

runtime — 仅保留最新快照。决策时点早于快照时没有可见成员，不使用当前成分回填历史。

## context.securities(industry=None)

key — securities

name — 申万一级行业股票池

signature — context.securities(industry=None)

description — 按申万一级行业代码筛选股票池；首次按申万计入日的次日零点（上海时间）重建，后续变动按采集时点追加。非公告级 PIT，仍可能有事后修订、缺失或延迟。用当前成分回测过去会引入未来信息。

parameters — industry：行业代码字符串；省略则返回股票池。

output — list[str]；未知归属不纳入行业股票池。

example — symbols = context.securities(industry=parameters['industry_code'])

runtime — 必须预先同步申万行业和证券状态。历史回测不得使用未来采集的分类。

## context.security_info(symbol)

key — security_info

name — 证券风险信息

signature — context.security_info(symbol)

description — 读取当前可见的证券及行业快照，包含 is_st、status、listed_on、industry_code（一级）、industry_l2_code、industry_l3_code （后二者为分类码，非指数代码）及对应名称 industry_name、industry_l2_name、industry_l3_name。旧版二三级名称可能为空。effective_date 为计入或名称切换日，name_transition 标记名称切换，availability_basis 区分历史重建和实际观察，原有快照可能缺少这些字段。首次按申万计入日的次日零点（上海时间）重建，后续变动按采集时点追加。非公告级 PIT，仍可能有事后修订、缺失或延迟。用当前成分回测过去会引入未来信息。

parameters — symbol：证券代码。

output — dict 或 None；is_st=None 表示未知，不应当作正常股票。

example — info = context.security_info(symbol)
if info and info.get('is_st') is True:
    print('发现 ST 状态')

runtime — 三个运行时一致。ST 来自证券名称标记，交易状态包含管理员核实结果。

## context.financials(symbol)

key — financials

name — 可见财务历史

signature — context.financials(symbol)

description — 读取各报告期在当前决策时点可见的最新财务指标版本，按报告期升序。标准数值为float64，roe为百分数，利润为报告币种元。

parameters — symbol：证券代码。

output — pandas.DataFrame；按报告期升序，数值列float64，缺失为NaN。

example — reports = context.financials(symbol)
print(reports[['report_period', 'adjusted_net_profit']])

runtime — 公告或来源修订时间未知时仅从采集时刻可见；不把累计利润当单季利润，不补造历史版本。完整三表及其他基本面使用 financial.* 平台库。

## context.valuation(symbol)

key — valuation

name — 估值数据

signature — context.valuation(symbol)

description — 读取最新可见 PE、PB、总市值和流通市值；遵循来源口径。

parameters — symbol：证券代码。

output — dict 或 None；标准数值字段为 float64。

example — value = context.valuation(symbol)
if value and value.get('pe_ratio') is not None:
    print(value['pe_ratio'])

runtime — 盘前读昨晚同步的数据。PE 非正值或缺失需要由策略明确处理。

## context.factor(key, **parameters)

key — factor

name — 平台因子

signature — context.factor(key, **parameters)

description — 三个运行时调用唯一的平台因子实现。技术和统计计算使用 float64。

parameters — key：因子 Key；其余参数见因子目录。

output — 因子定义的结果；不足时 available=False 或 None。

example — ma30 = context.factor('technical.ma', symbol=symbol, window=30)
if ma30['available']:
    print(ma30['value'])

runtime — 快测仅在显式开启 Mock 后可重复首个可见价格补技术窗口，并记录补值；正式回测和实盘不补造。

## context.quotes(symbols)

key — quotes

name — 批量临时报价

signature — context.quotes(symbols)

description — 只在盘中阶段取得所请求股票的报价，同阶段缓存已获取股票。

parameters — symbols：证券代码列表，最多 10000 个。

output — dict[str, Decimal]；无模拟报价的标的不返回值，实盘缺价报错。

example — prices = context.quotes(list(context.portfolio()['positions']))

runtime — 实盘由宿主访问真实接口；模拟使用 (open+close)/2，含收盘信息，仅为日线近似。

## context.current_price(symbol)

key — current_price

name — 单股临时报价

signature — context.current_price(symbol)

description — quotes 的单标的形式，适合判断价格条件。

parameters — symbol：证券代码。

output — Decimal 或 None。

example — price = context.current_price(symbol)
if price is not None and price <= float(10.50):
    print('达到买点')

runtime — 只在盘中可调用；实盘仅每天统一时刻采样一次，不监控盘中路径。

## context.portfolio() / context.position(symbol)

key — portfolio

name — 组合快照

signature — context.portfolio() / context.position(symbol)

description — 读取阶段开始时的现金、数量及平均成本，数值为 Decimal。

parameters — portfolio 无参数；position 接收证券代码。

output — 包含 cash、positions、costs、available_cash、reserved_cash、reserved_positions、pending_buy_symbols；数值为 Decimal。

example — portfolio = context.portfolio()
quantity = context.position(symbol)

runtime — 快测和回测读取已模拟成交的组合；实盘从人工实际账本重建。修改副本不改变账本。

## context.signal(symbol, action, ratio, reason, *, price=None, lot_size=100, trigger_price=None, trigger_operator=None, expected_holdings=10)

key — signal

name — 按比例建议

signature — context.signal(symbol, action, ratio, reason, *, price=None, lot_size=100, trigger_price=None, trigger_operator=None, expected_holdings=10)

description — 买入比例基于单标的等额子仓位预算（组合权益/预计持股数），卖出基于该股持仓；保护可用资金、持仓和持股数上限。

parameters — expected_holdings：正整数，默认 10；ratio：(0,1]，10% 指子仓位的 10%；其余参数同信号契约。

output — 带 quantity、ratio、ratio_basis、reason 的信号字典，需放入钩子返回列表；不足一手时数量为零。

example — return [context.signal(symbol, 'buy', float(0.10), '符合买入规则', price=reference_price)]
# 部分卖出
return [context.signal(symbol, 'sell', float(0.50), '降低风险')]

runtime — 同次调用自动预留费用及数量；实盘未处理建议跨轮锁定，同标的待买入时不重复建议；确认/修正/拒绝后释放，快测/回测模拟成交后推进。

## context.store.get(key, default=None) / set(key, value) / delete(key)

key — store

name — 策略 KV 状态

signature — context.store.get(key, default=None) / set(key, value) / delete(key)

description — 保存候选股票、阈值及其他跨阶段和跨日信息。阶段失败不提交。

parameters — key：1–128 字符；value：JSON 值或有限 Decimal；状态最多 256 KiB。

output — get 返回独立副本；set/delete 无返回值。Decimal 持久化为字符串，读取时用 Decimal 恢复。

example — context.store.set('candidates', symbols)
candidates = context.store.get('candidates', [])
context.store.set('limit', float(10.50))
limit = float(context.store.get('limit'))

runtime — 快测和回测在单次运行内存保存；实盘按实例保存到 MariaDB，与阶段建议原子提交。源码全局变量不能替代 KV。

## context.data / float(value)

key — snapshot

name — 阶段与数值工具

signature — context.data / float(value)

description — 读取trading_day、phase、decision_at与原始阶段快照；研究使用float与DataFrame，Decimal保留为账本兼容工具。

parameters — 研究参数显式使用float；原始快照可能含存储数字字符串，推荐history/financials读取研究表。

output — 上下文独立副本；日期及时间使用带时区 ISO 字符串。

example — ratio = float(parameters.get('ratio', 0.10))
print(context.data['trading_day'], context.data['phase'])

runtime — 统一三个钩子 before_market/on_market/after_market；实盘盘后默认关闭。数据读取接口和 KV 在三个运行时相同。

## context.library(key, **parameters)

key — library

name — 平台原始数据

signature — context.library(key, **parameters)

description — 读取平台维护的数据。

parameters — market.daily-bars、market.value、fundamental.latest、fundamental.history；symbol，基本面另传 dataset。

output — 可见记录序列、最新记录或None；研究数值为float。market.daily-bars默认按决策日锚定前复权。

example — bars = context.library('market.daily-bars', symbol=symbol)

runtime — 回测预热后只读快照，遵守 available_at；原始数据必须使用 library；factor 仅计算因子。

## context.library('financial.income-statements', symbol=symbol, period='all')

key — financial-reports

name — 年报、季报与基本面

signature — context.library('financial.income-statements', symbol=symbol, period='all')

description — 八类入口：financial.balance-sheets/income-statements/cash-flow-statements/financial-indicators/company-profiles/dividend-plans/shareholder-counts/business-compositions。

parameters — symbol：股票代码；period：all（默认）、annual（年报）、quarterly（非年报，含中报）。

output — 各报告期当时可见版本的记录序列，按报告期升序。缺失数值为None；金额元、比例百分数。

example — reports = context.library('financial.income-statements', symbol='000001', period='annual')
for row in reports:
    print(row['report_period'], row.get('parent_net_profit'))

runtime — 三个运行时一致，先按available_at过滤未来，再选择报告版本；利润和现金流为累计口径。未知版本时间只在实际采集后可见。

## context.corporate_actions(symbol, *, since=None)

key — context.corporate_actions

name — 已生效公司行为

signature — context.corporate_actions(symbol, *, since=None)

description — 读取已生效的价格调整事件，供策略调整保存的价格锚。通达信数据采用生效日历史重建，原始观测时间保留在输入审计中。

parameters — symbol：证券代码；since：价格锚所属日期，仅返回该日期之后的事件。

output — 事件列表：event_id、record_key、ex_date、price_ratio、share_multiplier、cash_per_share

example — events = context.corporate_actions('000001')

runtime — 不暴露未来生效事件；现金和股份分量用于价格换算，不替代实际权益账本。按event_id与record_key幂等处理；范围内未知事件会报错，已处理源条款修订须复核。

## context.record_map(dataset, *, annual_years=None)

按证券代码返回已可见记录列表的映射。annual_years 可指定 1–20 年的年报回看范围。

## market.daily-bars K 线

读取截至 as_of 可见的日线 K 线

参数 {'symbol': '证券代码'} 默认 {}

输出 K 线序列

`context.library('market.daily-bars', symbol='000001')`

## market.value 市值

读取最新可见市值

参数 {'symbol': '证券代码'} 默认 {}

输出 市值记录

`context.library('market.value', symbol='000001')`

## fundamental.latest 最新基本面记录

读取指定基本面数据集截至决策时点的最新记录

参数 {'symbol': '证券代码', 'dataset': '基本面数据集'} 默认 {}

输出 最新记录或空值

`context.library('fundamental.latest', symbol='000001', dataset='valuation-indicators')`

## fundamental.history 历史基本面记录

按可获知时间读取财务、估值、质押等历史记录

参数 {'symbol': '证券代码', 'dataset': '基本面数据集'} 默认 {}

输出 历史记录序列

`context.library('fundamental.history', symbol='000001', dataset='financial-indicators')`

## financial.balance-sheets 资产负债表

按决策时点读取各报告期当时可见版本；保留来源与修订信息，不按最初公告倒灌修订值。金额元、比例百分数，利润/现金流为累计口径。

参数 {'symbol': '股票代码', 'period': 'all（默认）、annual（年报）、quarterly（非年报）'} 默认 {'period': 'all'}

输出 按报告期升序的记录序列；period可传all/annual/quarterly（非年报），无数据为[]

`context.library('financial.balance-sheets', symbol='000001', period='annual')`

## financial.income-statements 利润表

按决策时点读取各报告期当时可见版本；保留来源与修订信息，不按最初公告倒灌修订值。金额元、比例百分数，利润/现金流为累计口径。

参数 {'symbol': '股票代码', 'period': 'all（默认）、annual（年报）、quarterly（非年报）'} 默认 {'period': 'all'}

输出 按报告期升序的记录序列；period可传all/annual/quarterly（非年报），无数据为[]

`context.library('financial.income-statements', symbol='000001', period='annual')`

## financial.cash-flow-statements 现金流量表

按决策时点读取各报告期当时可见版本；保留来源与修订信息，不按最初公告倒灌修订值。金额元、比例百分数，利润/现金流为累计口径。

参数 {'symbol': '股票代码', 'period': 'all（默认）、annual（年报）、quarterly（非年报）'} 默认 {'period': 'all'}

输出 按报告期升序的记录序列；period可传all/annual/quarterly（非年报），无数据为[]

`context.library('financial.cash-flow-statements', symbol='000001', period='annual')`

## financial.financial-indicators 主要财务指标

按决策时点读取各报告期当时可见版本；保留来源与修订信息，不按最初公告倒灌修订值。金额元、比例百分数，利润/现金流为累计口径。

参数 {'symbol': '股票代码', 'period': 'all（默认）、annual（年报）、quarterly（非年报）'} 默认 {'period': 'all'}

输出 按报告期升序的记录序列；period可传all/annual/quarterly（非年报），无数据为[]

`context.library('financial.financial-indicators', symbol='000001', period='annual')`

## financial.company-profiles 公司概况

按决策时点读取各报告期当时可见版本；保留来源与修订信息，不按最初公告倒灌修订值。金额元、比例百分数，利润/现金流为累计口径。

参数 {'symbol': '股票代码', 'period': 'all（默认）、annual（年报）、quarterly（非年报）'} 默认 {'period': 'all'}

输出 按报告期升序的记录序列；period可传all/annual/quarterly（非年报），无数据为[]

`context.library('financial.company-profiles', symbol='000001', period='annual')`

## financial.dividend-plans 分红送配

按决策时点读取各报告期当时可见版本；保留来源与修订信息，不按最初公告倒灌修订值。金额元、比例百分数，利润/现金流为累计口径。

参数 {'symbol': '股票代码', 'period': 'all（默认）、annual（年报）、quarterly（非年报）'} 默认 {'period': 'all'}

输出 按报告期升序的记录序列；period可传all/annual/quarterly（非年报），无数据为[]

`context.library('financial.dividend-plans', symbol='000001', period='annual')`

## financial.shareholder-counts 股东户数与股本

按决策时点读取各报告期当时可见版本；保留来源与修订信息，不按最初公告倒灌修订值。金额元、比例百分数，利润/现金流为累计口径。

参数 {'symbol': '股票代码', 'period': 'all（默认）、annual（年报）、quarterly（非年报）'} 默认 {'period': 'all'}

输出 按报告期升序的记录序列；period可传all/annual/quarterly（非年报），无数据为[]

`context.library('financial.shareholder-counts', symbol='000001', period='annual')`

## financial.business-compositions 主营构成

按决策时点读取各报告期当时可见版本；保留来源与修订信息，不按最初公告倒灌修订值。金额元、比例百分数，利润/现金流为累计口径。

参数 {'symbol': '股票代码', 'period': 'all（默认）、annual（年报）、quarterly（非年报）'} 默认 {'period': 'all'}

输出 按报告期升序的记录序列；period可传all/annual/quarterly（非年报），无数据为[]

`context.library('financial.business-compositions', symbol='000001', period='annual')`
