from decimal import Decimal

from easy_quant.domain.backtesting.metrics import relative_metrics


def test_daily_relative_performance():
    result = relative_metrics(
        list(map(Decimal, [100, 120, 108])), list(map(Decimal, [100, 110, 109]))
    )
    assert result["excess_return"] == Decimal("-0.01")
    assert result["max_excess_return"] == Decimal("0.1")
    assert result["win_rate"] == Decimal("0.5")
    assert result["sharpe_ratio"] is not None
    assert abs(result["sharpe_ratio"] - Decimal(28).sqrt()) < Decimal("1e-20")
    assert relative_metrics([Decimal(1)] * 2)["sharpe_ratio"] is None
