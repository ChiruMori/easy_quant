export function MarketBasisNote() {
  return (
    <aside className="rounded-md border border-amber-500/40 bg-amber-500/5 px-3 py-2 text-xs leading-5 text-foreground">
      <strong>ETF 与指数数据提示</strong> · ETF 复权仅覆盖已核验的通达信 GBBQ
      价格事件。拆分或分红可能造成原价跳变，请在详情页核对覆盖区间。复权价仅供研究，成交按原价计算。持仓缺少份额变更或分红权益资料时，系统会停止相关权益处理，请核对基金公告和实际账户。指数沿用发布点位，不能据此假定已含分红再投资。
    </aside>
  )
}
