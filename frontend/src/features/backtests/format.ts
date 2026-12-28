const metricLabels: Record<string, string> = {
  excess_return: "超额收益",
  max_excess_return: "最大超额收益",
  sharpe_ratio: "夏普比率",
  win_rate: "胜率",
  cumulative_return: "累计收益率",
  annualized_return: "年化收益率",
  max_drawdown: "最大回撤",
  volatility: "年化波动率",
  risk_adjusted_return: "风险调整收益",
  turnover: "换手率",
  trade_count: "交易次数",
  benchmark_return: "基准收益率",
}

const percentageMetrics = new Set([
  "excess_return",
  "max_excess_return",
  "win_rate",
  "cumulative_return",
  "annualized_return",
  "max_drawdown",
  "volatility",
  "turnover",
  "benchmark_return",
])

export const backtestStatusLabel = (status: string) =>
  ({
    pending: "等待中",
    queued: "排队中",
    snapshotting: "正在生成数据快照",
    running: "运行中",
    succeeded: "已完成",
    failed: "失败",
    cancelled: "已取消",
  })[status] ?? status

export const metricLabel = (key: string) => metricLabels[key] ?? key

export function formatMetric(key: string, value: string | number | null): string {
  if (value === null) return "—"
  if (key === "trade_count") return String(value)
  const number = Number(value)
  if (!Number.isFinite(number)) return String(value)
  if (percentageMetrics.has(key)) {
    return `${(number * 100).toLocaleString("zh-CN", { maximumFractionDigits: 2 })}%`
  }
  return number.toLocaleString("zh-CN", { maximumFractionDigits: 4 })
}

export const metricHelp: Record<string, string> = {
  excess_return: "策略累计收益率减去同期基准累计收益率。未设置基准时不计算。",
  max_excess_return: "从首个交易日起，每日累计收益率与同期基准累计收益率之差的最高值。",
  sharpe_ratio:
    "日收益率均值除以日收益率标准差，再乘以 √252。无风险利率按 0 计算，波动为零时不计算。",
  win_rate: "按交易日统计，组合净值上涨的天数除以有前一日净值的交易日数，持平日计入分母。",
  risk_adjusted_return: "年化收益率除以年化波动率，波动为零时不计算。",
  turnover: "所有买卖成交金额之和除以初始资金，按整个回测区间累计。",
  volatility: "组合日收益率的总体标准差乘以 √252，反映收益波动程度。",
}
