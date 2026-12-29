export function EquityRiskNote() {
  return (
    <p>
      复权价仅用于研究，成交按原价计算。分红或份额变动缺少实施公告时，平台会暂停受影响持仓的权益处理，相关收益可能无法计算。
    </p>
  )
}

export function MarketBasisNote() {
  return (
    <aside className="space-y-1 rounded-md border border-amber-500/40 bg-amber-500/5 px-3 py-2 text-xs leading-5 text-foreground">
      <strong>权益与收益风险</strong>
      <EquityRiskNote />
      <p>ETF 拆分或分红可能导致原价跳变，复权行情不代表实际到账。指数点位不一定包含分红再投资。</p>
    </aside>
  )
}
