# 平台因子

策略中使用 context.factor(...) 调用以下示例的 factor(...)。先检查 available 再读取 value。

## technical.ma 移动平均线（含 5 日均线）

计算逻辑：最近window个收盘价求算术均值，window=5即5日均线。结果含义：描述近期平均价格水平，用于平滑价格；不直接规定买卖方向。

参数 {'symbol': '证券代码', 'window': '窗口'} 默认 {'window': 5} 数据 ('daily-bars',)

输出 均线或数据不足 示例 {'available': True, 'value': 10.50, 'window': 5}
数据不足：{'available': False, 'required': 5, 'actual': 3}

`factor('technical.ma', symbol='000001', window=5)`

## stat.expected-return 历史预期回报

计算逻辑：相邻收盘价比减1得到日收益，求平均值作为expected_return；正收益日数除以收益样本数作为win_rate。结果含义：二者只描述输入历史样本，不是未来收益或获胜概率保证。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('daily-bars',)

输出 胜率与预期回报 示例 {'available': True, 'expected_return': 0.012, 'win_rate': 0.6}
数据不足：{'available': False, 'expected_return': None, 'win_rate': None}

`factor('stat.expected-return', symbol='000001')`

## technical.rsi 相对强弱指标 RSI

计算逻辑：最近window个价差分别取上涨和下跌绝对值的简单均值，RS=平均上涨/平均下跌，RSI=100-100/(1+RS)；平均下跌为零时返回100。结果含义：较高表示近期上涨价差相对更强；全平也按当前实现返回100。此接口不是Wilder递归平滑的rsi。

参数 {'symbol': '证券代码', 'window': '窗口，默认 14'} 默认 {'window': 14} 数据 ('daily-bars',)

输出 RSI 或数据不足说明 示例 {'available': True, 'value': 62.5, 'window': 14}
数据不足：{'available': False, 'required': 15, 'actual': 10}

`factor('technical.rsi', symbol='000001', window=14)`

## technical.macd 指数平滑异同移动平均线 MACD

计算逻辑：快慢EMA之差为DIF，DIF的信号EMA为DEA，柱值=2*(DIF-DEA)，EMA从窗口首值递推。结果含义：DIF正表示快线高于慢线，柱值正表示DIF高于DEA；数值使用价格单位，不代表收益率。

参数 {'symbol': '证券代码', 'fast': '快线', 'slow': '慢线', 'signal': '信号线'} 默认 {'fast': 12, 'slow': 26, 'signal': 9} 数据 ('daily-bars',)

输出 DIF、DEA、柱值或数据不足说明 示例 {'available': True, 'dif': 0.12, 'dea': 0.08, 'histogram': 0.08}
数据不足：{'available': False, 'required': 35, 'actual': 20}

`factor('technical.macd', symbol='000001', fast=12, slow=26, signal=9)`

## alpha101_1 下跌波动与价格极值位置

下跌波动与价格极值位置。
公式：R(ArgMax(Where(ret<0, Std(ret,20), C)^2,5))-0.5
计算逻辑：下跌日用20日收益波动替换收盘价，其他日用收盘价；平方后找最近5日最大值的位置，再截面排名并减0.5。
结果含义：值较高表示替换后序列的最大值出现得相对较晚；它混合了价格与下跌波动，并非单纯的涨跌幅。
算子说明：C/O/H/L/V分别为收盘/开盘/最高/最低/成交量；W为成交额/成交量；ret=C/前收盘-1，ADV20=20日均量。R为指定股票池同日平均并列秩/N，TR为当前值在自身窗口内的平均并列秩/N；两者不可互换。Delta(X,n)=X-Delay(X,n)，Delay滞后n个网格交易日；Sum/Mean/Min/Max/Std为滚动窗口运算，Std和Cov使用总体定义。Corr为相关系数，Sign为符号，Abs为绝对值，Where为条件选择。ArgMax从窗口最早一天算1，取首个最大值位置；DecayLinear给新数据更大权重。这些解释描述公式的机械含义，不构成买卖建议；高分不等于未来收益更高。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('alpha101_1', symbol='000001', symbols=['000001', '000002', '000003'])`

## alpha101_2 量变与日内涨跌的反向相关

量变与日内涨跌的反向相关。
公式：-Corr(R(Delta(Log(V),2)), R((C-O)/O),6)
计算逻辑：分别对两日对数成交量变化和当日开收盘收益做截面排名，再求最近6日相关系数并取负。
结果含义：值较高意味着量变排名与日内涨跌排名更倾向反向变化；值较低意味着二者更同向。
算子说明：C/O/H/L/V分别为收盘/开盘/最高/最低/成交量；W为成交额/成交量；ret=C/前收盘-1，ADV20=20日均量。R为指定股票池同日平均并列秩/N，TR为当前值在自身窗口内的平均并列秩/N；两者不可互换。Delta(X,n)=X-Delay(X,n)，Delay滞后n个网格交易日；Sum/Mean/Min/Max/Std为滚动窗口运算，Std和Cov使用总体定义。Corr为相关系数，Sign为符号，Abs为绝对值，Where为条件选择。ArgMax从窗口最早一天算1，取首个最大值位置；DecayLinear给新数据更大权重。这些解释描述公式的机械含义，不构成买卖建议；高分不等于未来收益更高。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('alpha101_2', symbol='000001', symbols=['000001', '000002', '000003'])`

## alpha101_3 开盘价格与成交量排名的反向相关

开盘价格与成交量排名的反向相关。
公式：-Corr(R(O),R(V),10)
计算逻辑：每日在指定股票池中分别排列开盘价、成交量，再计算两条排名序列的10日相关系数并取负。
结果含义：值较高表示价格排名和成交量排名在这段时间更反向；比较的是池内相对位置，并非单只股票的价格与成交量绝对值。
算子说明：C/O/H/L/V分别为收盘/开盘/最高/最低/成交量；W为成交额/成交量；ret=C/前收盘-1，ADV20=20日均量。R为指定股票池同日平均并列秩/N，TR为当前值在自身窗口内的平均并列秩/N；两者不可互换。Delta(X,n)=X-Delay(X,n)，Delay滞后n个网格交易日；Sum/Mean/Min/Max/Std为滚动窗口运算，Std和Cov使用总体定义。Corr为相关系数，Sign为符号，Abs为绝对值，Where为条件选择。ArgMax从窗口最早一天算1，取首个最大值位置；DecayLinear给新数据更大权重。这些解释描述公式的机械含义，不构成买卖建议；高分不等于未来收益更高。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('alpha101_3', symbol='000001', symbols=['000001', '000002', '000003'])`

## alpha101_4 最低价相对位置的短期反转

最低价相对位置的短期反转。
公式：-TR(R(L),9)
计算逻辑：先求每天最低价的截面排名，再把今日排名放入该股票最近9日排名序列中比较，最后取负。
结果含义：更接近零表示今日最低价的池内排名处于自身近期低位；更负表示处于近期高位。
算子说明：C/O/H/L/V分别为收盘/开盘/最高/最低/成交量；W为成交额/成交量；ret=C/前收盘-1，ADV20=20日均量。R为指定股票池同日平均并列秩/N，TR为当前值在自身窗口内的平均并列秩/N；两者不可互换。Delta(X,n)=X-Delay(X,n)，Delay滞后n个网格交易日；Sum/Mean/Min/Max/Std为滚动窗口运算，Std和Cov使用总体定义。Corr为相关系数，Sign为符号，Abs为绝对值，Where为条件选择。ArgMax从窗口最早一天算1，取首个最大值位置；DecayLinear给新数据更大权重。这些解释描述公式的机械含义，不构成买卖建议；高分不等于未来收益更高。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('alpha101_4', symbol='000001', symbols=['000001', '000002', '000003'])`

## alpha101_5 开盘偏离均价与收盘偏离均价组合

开盘偏离均价与收盘偏离均价组合。
公式：R(O-Mean(W,10)) * -Abs(R(C-W))
计算逻辑：对开盘价减10日VWAP均值、收盘价减当日VWAP分别做截面排名，再将前者乘以后者绝对值的负数。
结果含义：两种偏离的排名同时较高时结果更负；数值同时受隔夜开盘位置与当日收盘相对成交均价的位置影响。
算子说明：C/O/H/L/V分别为收盘/开盘/最高/最低/成交量；W为成交额/成交量；ret=C/前收盘-1，ADV20=20日均量。R为指定股票池同日平均并列秩/N，TR为当前值在自身窗口内的平均并列秩/N；两者不可互换。Delta(X,n)=X-Delay(X,n)，Delay滞后n个网格交易日；Sum/Mean/Min/Max/Std为滚动窗口运算，Std和Cov使用总体定义。Corr为相关系数，Sign为符号，Abs为绝对值，Where为条件选择。ArgMax从窗口最早一天算1，取首个最大值位置；DecayLinear给新数据更大权重。这些解释描述公式的机械含义，不构成买卖建议；高分不等于未来收益更高。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('alpha101_5', symbol='000001', symbols=['000001', '000002', '000003'])`

## alpha101_6 开盘价与成交量的反向相关

开盘价与成交量的反向相关。
公式：-Corr(O,V,10)
计算逻辑：直接使用该股票最近10日开盘价与成交量计算相关系数，再取负，不做截面排名。
结果含义：正值表示开盘价与成交量近期负相关，负值表示正相关；不同于第3项的排名相关。
算子说明：C/O/H/L/V分别为收盘/开盘/最高/最低/成交量；W为成交额/成交量；ret=C/前收盘-1，ADV20=20日均量。R为指定股票池同日平均并列秩/N，TR为当前值在自身窗口内的平均并列秩/N；两者不可互换。Delta(X,n)=X-Delay(X,n)，Delay滞后n个网格交易日；Sum/Mean/Min/Max/Std为滚动窗口运算，Std和Cov使用总体定义。Corr为相关系数，Sign为符号，Abs为绝对值，Where为条件选择。ArgMax从窗口最早一天算1，取首个最大值位置；DecayLinear给新数据更大权重。这些解释描述公式的机械含义，不构成买卖建议；高分不等于未来收益更高。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('alpha101_6', symbol='000001', symbols=['000001', '000002', '000003'])`

## alpha101_7 放量条件下的价格变化反转

放量条件下的价格变化反转。
公式：Where(V>ADV20, -TR(Abs(Delta(C,7)),60)*Sign(Delta(C,7)), -1)
计算逻辑：当日成交量超过20日均量时，比较7日价格变化绝对值在60日内的位置，再乘以变化方向的负号；否则固定返回-1。
结果含义：放量且近期跌幅较突出时为较大的正值，放量且涨幅突出时为较小的负值；未放量的-1只是分支固定值。
算子说明：C/O/H/L/V分别为收盘/开盘/最高/最低/成交量；W为成交额/成交量；ret=C/前收盘-1，ADV20=20日均量。R为指定股票池同日平均并列秩/N，TR为当前值在自身窗口内的平均并列秩/N；两者不可互换。Delta(X,n)=X-Delay(X,n)，Delay滞后n个网格交易日；Sum/Mean/Min/Max/Std为滚动窗口运算，Std和Cov使用总体定义。Corr为相关系数，Sign为符号，Abs为绝对值，Where为条件选择。ArgMax从窗口最早一天算1，取首个最大值位置；DecayLinear给新数据更大权重。这些解释描述公式的机械含义，不构成买卖建议；高分不等于未来收益更高。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('alpha101_7', symbol='000001', symbols=['000001', '000002', '000003'])`

## alpha101_8 开盘价与收益累计乘积的变化

开盘价与收益累计乘积的变化。
公式：-R(Delta(Sum(O,5)*Sum(ret,5),10))
计算逻辑：将5日开盘价之和与5日日收益之和相乘，计算该乘积相对10日前的变化，再截面排名并取负。
结果含义：更接近零表示该复合量的增幅排名较低，更负表示增幅排名较高；它不是5日累计收益率本身。
算子说明：C/O/H/L/V分别为收盘/开盘/最高/最低/成交量；W为成交额/成交量；ret=C/前收盘-1，ADV20=20日均量。R为指定股票池同日平均并列秩/N，TR为当前值在自身窗口内的平均并列秩/N；两者不可互换。Delta(X,n)=X-Delay(X,n)，Delay滞后n个网格交易日；Sum/Mean/Min/Max/Std为滚动窗口运算，Std和Cov使用总体定义。Corr为相关系数，Sign为符号，Abs为绝对值，Where为条件选择。ArgMax从窗口最早一天算1，取首个最大值位置；DecayLinear给新数据更大权重。这些解释描述公式的机械含义，不构成买卖建议；高分不等于未来收益更高。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('alpha101_8', symbol='000001', symbols=['000001', '000002', '000003'])`

## alpha101_9 连续同向时保留、混合走势时反转

连续同向时保留、混合走势时反转。
公式：Where(Min(Delta(C,1),5)>0 or Max(Delta(C,1),5)<0, Delta(C,1), -Delta(C,1))
计算逻辑：检查最近5个单日收盘价差：若全部严格上涨或全部严格下跌，保留今日价差；否则取今日价差的相反数。
结果含义：连续单向走势走延续分支，方向混合或出现零价差时走反转分支；结果单位是价格，不是收益率。
算子说明：C/O/H/L/V分别为收盘/开盘/最高/最低/成交量；W为成交额/成交量；ret=C/前收盘-1，ADV20=20日均量。R为指定股票池同日平均并列秩/N，TR为当前值在自身窗口内的平均并列秩/N；两者不可互换。Delta(X,n)=X-Delay(X,n)，Delay滞后n个网格交易日；Sum/Mean/Min/Max/Std为滚动窗口运算，Std和Cov使用总体定义。Corr为相关系数，Sign为符号，Abs为绝对值，Where为条件选择。ArgMax从窗口最早一天算1，取首个最大值位置；DecayLinear给新数据更大权重。这些解释描述公式的机械含义，不构成买卖建议；高分不等于未来收益更高。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('alpha101_9', symbol='000001', symbols=['000001', '000002', '000003'])`

## alpha101_10 四日走势条件切换后的截面排名

四日走势条件切换后的截面排名。
公式：R(Where(Min(Delta(C,1),4)>0 or Max(Delta(C,1),4)<0, Delta(C,1), -Delta(C,1)))
计算逻辑：以最近4个单日价差判断是否连续同向；同向保留今日价差，否则取反，最后在股票池中排名。
结果含义：值较高表示条件切换后的价差相对较大；与第9项相比，窗口更短且结果经过截面排名。
算子说明：C/O/H/L/V分别为收盘/开盘/最高/最低/成交量；W为成交额/成交量；ret=C/前收盘-1，ADV20=20日均量。R为指定股票池同日平均并列秩/N，TR为当前值在自身窗口内的平均并列秩/N；两者不可互换。Delta(X,n)=X-Delay(X,n)，Delay滞后n个网格交易日；Sum/Mean/Min/Max/Std为滚动窗口运算，Std和Cov使用总体定义。Corr为相关系数，Sign为符号，Abs为绝对值，Where为条件选择。ArgMax从窗口最早一天算1，取首个最大值位置；DecayLinear给新数据更大权重。这些解释描述公式的机械含义，不构成买卖建议；高分不等于未来收益更高。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('alpha101_10', symbol='000001', symbols=['000001', '000002', '000003'])`

## alpha101_11 均价偏离极值与量变组合

均价偏离极值与量变组合。
公式：(R(Max(W-C,3))+R(Min(W-C,3)))*R(Delta(V,3))
计算逻辑：取VWAP减收盘价最近3日的最大和最小值，分别截面排名并相加，再乘以3日成交量变化的排名。
结果含义：值较高表示收盘低于成交均价的偏离位置和成交量增长排名的组合较强；不能仅凭结果判断是上涨还是下跌。
算子说明：C/O/H/L/V分别为收盘/开盘/最高/最低/成交量；W为成交额/成交量；ret=C/前收盘-1，ADV20=20日均量。R为指定股票池同日平均并列秩/N，TR为当前值在自身窗口内的平均并列秩/N；两者不可互换。Delta(X,n)=X-Delay(X,n)，Delay滞后n个网格交易日；Sum/Mean/Min/Max/Std为滚动窗口运算，Std和Cov使用总体定义。Corr为相关系数，Sign为符号，Abs为绝对值，Where为条件选择。ArgMax从窗口最早一天算1，取首个最大值位置；DecayLinear给新数据更大权重。这些解释描述公式的机械含义，不构成买卖建议；高分不等于未来收益更高。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('alpha101_11', symbol='000001', symbols=['000001', '000002', '000003'])`

## alpha101_12 成交量变化方向与价格变化反转

成交量变化方向与价格变化反转。
公式：Sign(Delta(V,1)) * -Delta(C,1)
计算逻辑：只取成交量较昨日增加还是减少的方向，乘以今日收盘价差的负值。
结果含义：量增价跌或量减价涨时为正，量增价涨或量减价跌时为负；成交量不变时为零。
算子说明：C/O/H/L/V分别为收盘/开盘/最高/最低/成交量；W为成交额/成交量；ret=C/前收盘-1，ADV20=20日均量。R为指定股票池同日平均并列秩/N，TR为当前值在自身窗口内的平均并列秩/N；两者不可互换。Delta(X,n)=X-Delay(X,n)，Delay滞后n个网格交易日；Sum/Mean/Min/Max/Std为滚动窗口运算，Std和Cov使用总体定义。Corr为相关系数，Sign为符号，Abs为绝对值，Where为条件选择。ArgMax从窗口最早一天算1，取首个最大值位置；DecayLinear给新数据更大权重。这些解释描述公式的机械含义，不构成买卖建议；高分不等于未来收益更高。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('alpha101_12', symbol='000001', symbols=['000001', '000002', '000003'])`

## alpha101_13 收盘价排名与成交量排名的协方差

收盘价排名与成交量排名的协方差。
公式：-R(Cov(R(C),R(V),5))
计算逻辑：先对每日收盘价、成交量做截面排名，再计算两条排名序列的5日协方差，对协方差排名后取负。
结果含义：更接近零表示量价排名的共同变动较弱或更反向；使用协方差而非相关系数，仍受排名波动幅度影响。
算子说明：C/O/H/L/V分别为收盘/开盘/最高/最低/成交量；W为成交额/成交量；ret=C/前收盘-1，ADV20=20日均量。R为指定股票池同日平均并列秩/N，TR为当前值在自身窗口内的平均并列秩/N；两者不可互换。Delta(X,n)=X-Delay(X,n)，Delay滞后n个网格交易日；Sum/Mean/Min/Max/Std为滚动窗口运算，Std和Cov使用总体定义。Corr为相关系数，Sign为符号，Abs为绝对值，Where为条件选择。ArgMax从窗口最早一天算1，取首个最大值位置；DecayLinear给新数据更大权重。这些解释描述公式的机械含义，不构成买卖建议；高分不等于未来收益更高。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('alpha101_13', symbol='000001', symbols=['000001', '000002', '000003'])`

## alpha101_14 收益变化排名与开盘量相关组合

收益变化排名与开盘量相关组合。
公式：-R(Delta(ret,3))*Corr(O,V,10)
计算逻辑：对今日收益率相对3日前的变化做截面排名，再乘以10日开盘价与成交量相关系数的负值。
结果含义：结果符号由量价相关的反向符号决定，幅度同时受收益变化的相对排名影响；不是单独的三日收益率。
算子说明：C/O/H/L/V分别为收盘/开盘/最高/最低/成交量；W为成交额/成交量；ret=C/前收盘-1，ADV20=20日均量。R为指定股票池同日平均并列秩/N，TR为当前值在自身窗口内的平均并列秩/N；两者不可互换。Delta(X,n)=X-Delay(X,n)，Delay滞后n个网格交易日；Sum/Mean/Min/Max/Std为滚动窗口运算，Std和Cov使用总体定义。Corr为相关系数，Sign为符号，Abs为绝对值，Where为条件选择。ArgMax从窗口最早一天算1，取首个最大值位置；DecayLinear给新数据更大权重。这些解释描述公式的机械含义，不构成买卖建议；高分不等于未来收益更高。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('alpha101_14', symbol='000001', symbols=['000001', '000002', '000003'])`

## alpha101_15 高价与成交量排名相关的短期累积

高价与成交量排名相关的短期累积。
公式：-Sum(R(Corr(R(H),R(V),3)),3)
计算逻辑：每日先排列最高价和成交量，求3日排名相关，再对相关系数做截面排名，累计最近3日的排名后取负。
结果含义：更负表示短期内高价排名与成交量排名的相关性排名持续较高；更接近零表示持续较低。
算子说明：C/O/H/L/V分别为收盘/开盘/最高/最低/成交量；W为成交额/成交量；ret=C/前收盘-1，ADV20=20日均量。R为指定股票池同日平均并列秩/N，TR为当前值在自身窗口内的平均并列秩/N；两者不可互换。Delta(X,n)=X-Delay(X,n)，Delay滞后n个网格交易日；Sum/Mean/Min/Max/Std为滚动窗口运算，Std和Cov使用总体定义。Corr为相关系数，Sign为符号，Abs为绝对值，Where为条件选择。ArgMax从窗口最早一天算1，取首个最大值位置；DecayLinear给新数据更大权重。这些解释描述公式的机械含义，不构成买卖建议；高分不等于未来收益更高。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('alpha101_15', symbol='000001', symbols=['000001', '000002', '000003'])`

## alpha101_16 最高价排名与成交量排名的协方差

最高价排名与成交量排名的协方差。
公式：-R(Cov(R(H),R(V),5))
计算逻辑：对每日最高价和成交量分别截面排名，求5日协方差，再对协方差截面排名并取负。
结果含义：更接近零表示最高价与成交量相对排名的共同变动排名较低；与第13项的区别是使用最高价。
算子说明：C/O/H/L/V分别为收盘/开盘/最高/最低/成交量；W为成交额/成交量；ret=C/前收盘-1，ADV20=20日均量。R为指定股票池同日平均并列秩/N，TR为当前值在自身窗口内的平均并列秩/N；两者不可互换。Delta(X,n)=X-Delay(X,n)，Delay滞后n个网格交易日；Sum/Mean/Min/Max/Std为滚动窗口运算，Std和Cov使用总体定义。Corr为相关系数，Sign为符号，Abs为绝对值，Where为条件选择。ArgMax从窗口最早一天算1，取首个最大值位置；DecayLinear给新数据更大权重。这些解释描述公式的机械含义，不构成买卖建议；高分不等于未来收益更高。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('alpha101_16', symbol='000001', symbols=['000001', '000002', '000003'])`

## alpha101_17 价格位置、价差变化与相对成交量组合

价格位置、价差变化与相对成交量组合。
公式：-R(TR(C,10))*R(Delta(Delta(C,1),1))*R(TR(V/ADV20,5))
计算逻辑：将收盘价在自身10日内的位置、单日价差的变化、相对20日均量在自身5日内的位置分别截面排名，再相乘并取负。
结果含义：三项相对排名同时较高时结果更负；它把价格位置、价格变化的加速度和相对放量程度结合起来。
算子说明：C/O/H/L/V分别为收盘/开盘/最高/最低/成交量；W为成交额/成交量；ret=C/前收盘-1，ADV20=20日均量。R为指定股票池同日平均并列秩/N，TR为当前值在自身窗口内的平均并列秩/N；两者不可互换。Delta(X,n)=X-Delay(X,n)，Delay滞后n个网格交易日；Sum/Mean/Min/Max/Std为滚动窗口运算，Std和Cov使用总体定义。Corr为相关系数，Sign为符号，Abs为绝对值，Where为条件选择。ArgMax从窗口最早一天算1，取首个最大值位置；DecayLinear给新数据更大权重。这些解释描述公式的机械含义，不构成买卖建议；高分不等于未来收益更高。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('alpha101_17', symbol='000001', symbols=['000001', '000002', '000003'])`

## alpha101_18 日内价差波动与开收盘相关组合

日内价差波动与开收盘相关组合。
公式：-R(Std(Abs(C-O),5)+(C-O)+Corr(C,O,10))
计算逻辑：将5日日内价差绝对值的标准差、今日开收盘价差、10日开收盘相关系数相加，再截面排名并取负。
结果含义：更负表示这个复合分数排名较高；公式直接混合价格量纲和相关系数，不能将其解释为标准化风险值。
算子说明：C/O/H/L/V分别为收盘/开盘/最高/最低/成交量；W为成交额/成交量；ret=C/前收盘-1，ADV20=20日均量。R为指定股票池同日平均并列秩/N，TR为当前值在自身窗口内的平均并列秩/N；两者不可互换。Delta(X,n)=X-Delay(X,n)，Delay滞后n个网格交易日；Sum/Mean/Min/Max/Std为滚动窗口运算，Std和Cov使用总体定义。Corr为相关系数，Sign为符号，Abs为绝对值，Where为条件选择。ArgMax从窗口最早一天算1，取首个最大值位置；DecayLinear给新数据更大权重。这些解释描述公式的机械含义，不构成买卖建议；高分不等于未来收益更高。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('alpha101_18', symbol='000001', symbols=['000001', '000002', '000003'])`

## alpha101_19 周度价格反转与量价相关惩罚

周度价格反转与量价相关惩罚。
公式：A=-Sign((C-Delay(C,7))+Delta(C,7))*(1+R(1+Sum(ret,250))); B=R(Corr(R(W-C),R(V),12)*R(Corr(R(C),R(ADV20),12))); result=A-B^2
计算逻辑：先按7日价格变化方向取反，并用250日日收益之和的排名放大；再计算两种12日排名相关的组合排名，减去其平方。
结果含义：第一部分给近期下跌正号、上涨负号，第二部分始终非正；二者合成后不能只按7日涨跌判断结果。这里遵循本平台参考列表的复合公式。
算子说明：C/O/H/L/V分别为收盘/开盘/最高/最低/成交量；W为成交额/成交量；ret=C/前收盘-1，ADV20=20日均量。R为指定股票池同日平均并列秩/N，TR为当前值在自身窗口内的平均并列秩/N；两者不可互换。Delta(X,n)=X-Delay(X,n)，Delay滞后n个网格交易日；Sum/Mean/Min/Max/Std为滚动窗口运算，Std和Cov使用总体定义。Corr为相关系数，Sign为符号，Abs为绝对值，Where为条件选择。ArgMax从窗口最早一天算1，取首个最大值位置；DecayLinear给新数据更大权重。这些解释描述公式的机械含义，不构成买卖建议；高分不等于未来收益更高。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('alpha101_19', symbol='000001', symbols=['000001', '000002', '000003'])`

## alpha101_20 开盘相对昨日价格区间的位置

开盘相对昨日价格区间的位置。
公式：-R(O-Delay(H,1))*R(O-Delay(C,1))*R(O-Delay(L,1))
计算逻辑：分别计算今日开盘相对昨日最高、收盘、最低价的差，做截面排名，将三项排名相乘并取负。
结果含义：开盘相对昨日价格区间的三种偏离排名同时较高时更负；它描述相对跳空位置，而不是实际跳空百分比。
算子说明：C/O/H/L/V分别为收盘/开盘/最高/最低/成交量；W为成交额/成交量；ret=C/前收盘-1，ADV20=20日均量。R为指定股票池同日平均并列秩/N，TR为当前值在自身窗口内的平均并列秩/N；两者不可互换。Delta(X,n)=X-Delay(X,n)，Delay滞后n个网格交易日；Sum/Mean/Min/Max/Std为滚动窗口运算，Std和Cov使用总体定义。Corr为相关系数，Sign为符号，Abs为绝对值，Where为条件选择。ArgMax从窗口最早一天算1，取首个最大值位置；DecayLinear给新数据更大权重。这些解释描述公式的机械含义，不构成买卖建议；高分不等于未来收益更高。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('alpha101_20', symbol='000001', symbols=['000001', '000002', '000003'])`

## alpha101_22 高价量相关变化与价格波动组合

高价量相关变化与价格波动组合。
公式：-Delta(Corr(H,V,5),5)*R(Std(C,20))
计算逻辑：计算最高价与成交量的5日相关系数相对5日前的变化，取负后乘以20日收盘价波动的截面排名。
结果含义：量价相关减弱时为正、增强时为负；价格波动排名越高，对相关变化的放大越强。
算子说明：C/O/H/L/V分别为收盘/开盘/最高/最低/成交量；W为成交额/成交量；ret=C/前收盘-1，ADV20=20日均量。R为指定股票池同日平均并列秩/N，TR为当前值在自身窗口内的平均并列秩/N；两者不可互换。Delta(X,n)=X-Delay(X,n)，Delay滞后n个网格交易日；Sum/Mean/Min/Max/Std为滚动窗口运算，Std和Cov使用总体定义。Corr为相关系数，Sign为符号，Abs为绝对值，Where为条件选择。ArgMax从窗口最早一天算1，取首个最大值位置；DecayLinear给新数据更大权重。这些解释描述公式的机械含义，不构成买卖建议；高分不等于未来收益更高。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('alpha101_22', symbol='000001', symbols=['000001', '000002', '000003'])`

## alpha101_23 高价高于近期均值时的高价变化反转

高价高于近期均值时的高价变化反转。
公式：Where(H>Mean(H,20), -Delta(H,2), 0)
计算逻辑：当今日最高价超过20日最高价均值时，返回最高价相对两日前变化的负值；否则返回零。
结果含义：进入条件分支后，高价较两日前上升为负、下降为正；零也可能只是未满足条件，不代表市场没有波动。
算子说明：C/O/H/L/V分别为收盘/开盘/最高/最低/成交量；W为成交额/成交量；ret=C/前收盘-1，ADV20=20日均量。R为指定股票池同日平均并列秩/N，TR为当前值在自身窗口内的平均并列秩/N；两者不可互换。Delta(X,n)=X-Delay(X,n)，Delay滞后n个网格交易日；Sum/Mean/Min/Max/Std为滚动窗口运算，Std和Cov使用总体定义。Corr为相关系数，Sign为符号，Abs为绝对值，Where为条件选择。ArgMax从窗口最早一天算1，取首个最大值位置；DecayLinear给新数据更大权重。这些解释描述公式的机械含义，不构成买卖建议；高分不等于未来收益更高。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('alpha101_23', symbol='000001', symbols=['000001', '000002', '000003'])`

## alpha101_25 收益、均量、均价和收盘位置组合

收益、均量、均价和收盘位置组合。
公式：R(-ret*ADV20*W*(H-C))
计算逻辑：将当日收益的负值、20日均量、当日VWAP及最高价减收盘价相乘，再截面排名。
结果含义：其他项非负时，下跌且收盘远离最高价的组合分数可较高；大成交量和高价格也会放大原始分数。
算子说明：C/O/H/L/V分别为收盘/开盘/最高/最低/成交量；W为成交额/成交量；ret=C/前收盘-1，ADV20=20日均量。R为指定股票池同日平均并列秩/N，TR为当前值在自身窗口内的平均并列秩/N；两者不可互换。Delta(X,n)=X-Delay(X,n)，Delay滞后n个网格交易日；Sum/Mean/Min/Max/Std为滚动窗口运算，Std和Cov使用总体定义。Corr为相关系数，Sign为符号，Abs为绝对值，Where为条件选择。ArgMax从窗口最早一天算1，取首个最大值位置；DecayLinear给新数据更大权重。这些解释描述公式的机械含义，不构成买卖建议；高分不等于未来收益更高。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('alpha101_25', symbol='000001', symbols=['000001', '000002', '000003'])`

## alpha101_33 开收盘相对涨幅排名

开收盘相对涨幅排名。
公式：R(O/C-1)
计算逻辑：用开盘价除以收盘价再减1，在指定股票池中排名。
结果含义：值较高对应日内下跌相对更明显或上涨更弱；注意分母是收盘价，与(C-O)/O的常规日内收益不同。
算子说明：C/O/H/L/V分别为收盘/开盘/最高/最低/成交量；W为成交额/成交量；ret=C/前收盘-1，ADV20=20日均量。R为指定股票池同日平均并列秩/N，TR为当前值在自身窗口内的平均并列秩/N；两者不可互换。Delta(X,n)=X-Delay(X,n)，Delay滞后n个网格交易日；Sum/Mean/Min/Max/Std为滚动窗口运算，Std和Cov使用总体定义。Corr为相关系数，Sign为符号，Abs为绝对值，Where为条件选择。ArgMax从窗口最早一天算1，取首个最大值位置；DecayLinear给新数据更大权重。这些解释描述公式的机械含义，不构成买卖建议；高分不等于未来收益更高。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('alpha101_33', symbol='000001', symbols=['000001', '000002', '000003'])`

## alpha101_34 短长波动比与单日价差的反转排名

短长波动比与单日价差的反转排名。
公式：R(2-R(Std(ret,2)/Std(ret,5))-R(Delta(C,1)))
计算逻辑：分别排列2日与5日收益波动之比、今日收盘价差；用2减去两项排名，再对结果截面排名。
结果含义：短期波动比排名较低、今日价差排名较低的股票，最终分数倾向更高；五日波动为零时不可计算。
算子说明：C/O/H/L/V分别为收盘/开盘/最高/最低/成交量；W为成交额/成交量；ret=C/前收盘-1，ADV20=20日均量。R为指定股票池同日平均并列秩/N，TR为当前值在自身窗口内的平均并列秩/N；两者不可互换。Delta(X,n)=X-Delay(X,n)，Delay滞后n个网格交易日；Sum/Mean/Min/Max/Std为滚动窗口运算，Std和Cov使用总体定义。Corr为相关系数，Sign为符号，Abs为绝对值，Where为条件选择。ArgMax从窗口最早一天算1，取首个最大值位置；DecayLinear给新数据更大权重。这些解释描述公式的机械含义，不构成买卖建议；高分不等于未来收益更高。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('alpha101_34', symbol='000001', symbols=['000001', '000002', '000003'])`

## alpha101_41 日内价格区间几何中心与成交均价偏离

日内价格区间几何中心与成交均价偏离。
公式：Sqrt(H*L)-W
计算逻辑：取当日最高价与最低价的几何平均，减去当日VWAP。
结果含义：正值表示几何价格中心高于成交均价，负值表示低于；结果单位是价格，不作截面排名。
算子说明：C/O/H/L/V分别为收盘/开盘/最高/最低/成交量；W为成交额/成交量；ret=C/前收盘-1，ADV20=20日均量。R为指定股票池同日平均并列秩/N，TR为当前值在自身窗口内的平均并列秩/N；两者不可互换。Delta(X,n)=X-Delay(X,n)，Delay滞后n个网格交易日；Sum/Mean/Min/Max/Std为滚动窗口运算，Std和Cov使用总体定义。Corr为相关系数，Sign为符号，Abs为绝对值，Where为条件选择。ArgMax从窗口最早一天算1，取首个最大值位置；DecayLinear给新数据更大权重。这些解释描述公式的机械含义，不构成买卖建议；高分不等于未来收益更高。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('alpha101_41', symbol='000001', symbols=['000001', '000002', '000003'])`

## alpha101_52 近期低点变化、长短收益差和量位置组合

近期低点变化、长短收益差和量位置组合。
公式：(Delay(Min(L,5),5)-Min(L,5))*R((Sum(ret,240)-Sum(ret,20))/220)*TR(V,5)
计算逻辑：比较当前与5日前的滚动5日最低价，乘以剔除最近20日后的220日日收益均值排名，再乘以今日成交量的5日时间序列排名。
结果含义：近期滚动低点下移时第一项为正，上移时为负；长期收益相对位置和近期量位置共同调节幅度。
算子说明：C/O/H/L/V分别为收盘/开盘/最高/最低/成交量；W为成交额/成交量；ret=C/前收盘-1，ADV20=20日均量。R为指定股票池同日平均并列秩/N，TR为当前值在自身窗口内的平均并列秩/N；两者不可互换。Delta(X,n)=X-Delay(X,n)，Delay滞后n个网格交易日；Sum/Mean/Min/Max/Std为滚动窗口运算，Std和Cov使用总体定义。Corr为相关系数，Sign为符号，Abs为绝对值，Where为条件选择。ArgMax从窗口最早一天算1，取首个最大值位置；DecayLinear给新数据更大权重。这些解释描述公式的机械含义，不构成买卖建议；高分不等于未来收益更高。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('alpha101_52', symbol='000001', symbols=['000001', '000002', '000003'])`

## alpha101_53 收盘在日内区间中位置的变化反转

收盘在日内区间中位置的变化反转。
公式：-Delta(((C-L)-(H-C))/(C-L),9)
计算逻辑：先计算收盘相对日内高低点的位置比率，再取该比率相对9日前变化的负值。
结果含义：正值表示这个位置比率下降，负值表示上升；C等于L时分母为零，不能将结果当作零。
算子说明：C/O/H/L/V分别为收盘/开盘/最高/最低/成交量；W为成交额/成交量；ret=C/前收盘-1，ADV20=20日均量。R为指定股票池同日平均并列秩/N，TR为当前值在自身窗口内的平均并列秩/N；两者不可互换。Delta(X,n)=X-Delay(X,n)，Delay滞后n个网格交易日；Sum/Mean/Min/Max/Std为滚动窗口运算，Std和Cov使用总体定义。Corr为相关系数，Sign为符号，Abs为绝对值，Where为条件选择。ArgMax从窗口最早一天算1，取首个最大值位置；DecayLinear给新数据更大权重。这些解释描述公式的机械含义，不构成买卖建议；高分不等于未来收益更高。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('alpha101_53', symbol='000001', symbols=['000001', '000002', '000003'])`

## alpha101_54 日内收盘位置与开收盘比的非线性组合

日内收盘位置与开收盘比的非线性组合。
公式：-((L-C)*O^5)/((L-H)*C^5)
计算逻辑：将收盘相对最低价的位置和开盘/收盘比的五次幂结合；等价于-(C-L)/(H-L)*(O/C)^5。
结果含义：正常正价格区间下结果非正；收盘越靠近最高价、开盘/收盘比越大时更负。高低价相等或收盘为零时不可计算。
算子说明：C/O/H/L/V分别为收盘/开盘/最高/最低/成交量；W为成交额/成交量；ret=C/前收盘-1，ADV20=20日均量。R为指定股票池同日平均并列秩/N，TR为当前值在自身窗口内的平均并列秩/N；两者不可互换。Delta(X,n)=X-Delay(X,n)，Delay滞后n个网格交易日；Sum/Mean/Min/Max/Std为滚动窗口运算，Std和Cov使用总体定义。Corr为相关系数，Sign为符号，Abs为绝对值，Where为条件选择。ArgMax从窗口最早一天算1，取首个最大值位置；DecayLinear给新数据更大权重。这些解释描述公式的机械含义，不构成买卖建议；高分不等于未来收益更高。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('alpha101_54', symbol='000001', symbols=['000001', '000002', '000003'])`

## alpha101_57 收盘偏离均价相对价格峰值时点的比例

收盘偏离均价相对价格峰值时点的比例。
公式：-(C-W)/DecayLinear(R(ArgMax(C,30)),2)
计算逻辑：找到30日收盘最高值首次出现的位置并做截面排名，对这个排名做2日线性衰减平均，再以收盘减VWAP的负值除以它。
结果含义：收盘低于VWAP时为正，高于时为负；分母较小会放大偏离，因此需要同时理解价格峰值时点排名。
算子说明：C/O/H/L/V分别为收盘/开盘/最高/最低/成交量；W为成交额/成交量；ret=C/前收盘-1，ADV20=20日均量。R为指定股票池同日平均并列秩/N，TR为当前值在自身窗口内的平均并列秩/N；两者不可互换。Delta(X,n)=X-Delay(X,n)，Delay滞后n个网格交易日；Sum/Mean/Min/Max/Std为滚动窗口运算，Std和Cov使用总体定义。Corr为相关系数，Sign为符号，Abs为绝对值，Where为条件选择。ArgMax从窗口最早一天算1，取首个最大值位置；DecayLinear给新数据更大权重。这些解释描述公式的机械含义，不构成买卖建议；高分不等于未来收益更高。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('alpha101_57', symbol='000001', symbols=['000001', '000002', '000003'])`

## alpha101_101 日内实体相对价格振幅

日内实体相对价格振幅。
公式：(C-O)/(H-L+0.001)
计算逻辑：以当日收盘减开盘的价差，除以最高减最低的振幅加0.001。
结果含义：正值表示收盘高于开盘，负值相反；绝对值越大，开收盘实体相对当日振幅越大。0.001是价格单位常数。
算子说明：C/O/H/L/V分别为收盘/开盘/最高/最低/成交量；W为成交额/成交量；ret=C/前收盘-1，ADV20=20日均量。R为指定股票池同日平均并列秩/N，TR为当前值在自身窗口内的平均并列秩/N；两者不可互换。Delta(X,n)=X-Delay(X,n)，Delay滞后n个网格交易日；Sum/Mean/Min/Max/Std为滚动窗口运算，Std和Cov使用总体定义。Corr为相关系数，Sign为符号，Abs为绝对值，Where为条件选择。ArgMax从窗口最早一天算1，取首个最大值位置；DecayLinear给新数据更大权重。这些解释描述公式的机械含义，不构成买卖建议；高分不等于未来收益更高。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('alpha101_101', symbol='000001', symbols=['000001', '000002', '000003'])`

## return_5d return_5d

计算逻辑：窗口累计收益率：末日收盘价/窗口前收盘价-1。
结果含义：正值为该窗口价格上涨，负值为下跌；不含分红再投资和交易费用。
数据窗口：默认预热6个交易日。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('return_5d', symbol='000001', symbols=['000001', '000002', '000003'])`

## return_21d return_21d

计算逻辑：窗口累计收益率：末日收盘价/窗口前收盘价-1。
结果含义：正值为该窗口价格上涨，负值为下跌；不含分红再投资和交易费用。
数据窗口：默认预热22个交易日。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('return_21d', symbol='000001', symbols=['000001', '000002', '000003'])`

## return_42d return_42d

计算逻辑：窗口累计收益率：末日收盘价/窗口前收盘价-1。
结果含义：正值为该窗口价格上涨，负值为下跌；不含分红再投资和交易费用。
数据窗口：默认预热43个交易日。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('return_42d', symbol='000001', symbols=['000001', '000002', '000003'])`

## return_63d return_63d

计算逻辑：窗口累计收益率：末日收盘价/窗口前收盘价-1。
结果含义：正值为该窗口价格上涨，负值为下跌；不含分红再投资和交易费用。
数据窗口：默认预热64个交易日。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('return_63d', symbol='000001', symbols=['000001', '000002', '000003'])`

## return_126d return_126d

计算逻辑：窗口累计收益率：末日收盘价/窗口前收盘价-1。
结果含义：正值为该窗口价格上涨，负值为下跌；不含分红再投资和交易费用。
数据窗口：默认预热127个交易日。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('return_126d', symbol='000001', symbols=['000001', '000002', '000003'])`

## return_252d return_252d

计算逻辑：窗口累计收益率：末日收盘价/窗口前收盘价-1。
结果含义：正值为该窗口价格上涨，负值为下跌；不含分红再投资和交易费用。
数据窗口：默认预热253个交易日。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('return_252d', symbol='000001', symbols=['000001', '000002', '000003'])`

## ma_20d ma_20d

计算逻辑：窗口收盘价的算术均值。
结果含义：表示窗口内平均价格水平；它平滑价格，不直接给出买卖方向。
数据窗口：默认预热20个交易日。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('ma_20d', symbol='000001', symbols=['000001', '000002', '000003'])`

## price_position_ir_60d price_position_ir_60d

计算逻辑：日内(收盘-开盘)/(最高-最低)的窗口均值/总体标准差。
结果含义：正值表示开收盘实体平均向上，负值向下；绝对值兼顾这种位置的稳定性。
数据窗口：默认预热60个交易日。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('price_position_ir_60d', symbol='000001', symbols=['000001', '000002', '000003'])`

## alpha_125d_000300 alpha_125d_000300

计算逻辑：股票日收益对指数日收益含截距回归的截距。
结果含义：正截距表示在该窗口线性模型中有未被指数解释的平均正收益成分，不是未来超额收益承诺。
数据窗口：默认预热126个交易日。回归指数：sh000300。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('alpha_125d_000300', symbol='000001', symbols=['000001', '000002', '000003'])`

## alpha_250d_000300 alpha_250d_000300

计算逻辑：股票日收益对指数日收益含截距回归的截距。
结果含义：正截距表示在该窗口线性模型中有未被指数解释的平均正收益成分，不是未来超额收益承诺。
数据窗口：默认预热251个交易日。回归指数：sh000300。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('alpha_250d_000300', symbol='000001', symbols=['000001', '000002', '000003'])`

## alpha_500d_000300 alpha_500d_000300

计算逻辑：股票日收益对指数日收益含截距回归的截距。
结果含义：正截距表示在该窗口线性模型中有未被指数解释的平均正收益成分，不是未来超额收益承诺。
数据窗口：默认预热501个交易日。回归指数：sh000300。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('alpha_500d_000300', symbol='000001', symbols=['000001', '000002', '000003'])`

## alpha_528d_000001 alpha_528d_000001

计算逻辑：股票日收益对指数日收益含截距回归的截距。
结果含义：正截距表示在该窗口线性模型中有未被指数解释的平均正收益成分，不是未来超额收益承诺。
数据窗口：默认预热529个交易日。回归指数：sh000001。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('alpha_528d_000001', symbol='000001', symbols=['000001', '000002', '000003'])`

## alpha_792d_000001 alpha_792d_000001

计算逻辑：股票日收益对指数日收益含截距回归的截距。
结果含义：正截距表示在该窗口线性模型中有未被指数解释的平均正收益成分，不是未来超额收益承诺。
数据窗口：默认预热793个交易日。回归指数：sh000001。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('alpha_792d_000001', symbol='000001', symbols=['000001', '000002', '000003'])`

## alpha_1000d_000300 alpha_1000d_000300

计算逻辑：股票日收益对指数日收益含截距回归的截距。
结果含义：正截距表示在该窗口线性模型中有未被指数解释的平均正收益成分，不是未来超额收益承诺。
数据窗口：默认预热1001个交易日。回归指数：sh000300。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('alpha_1000d_000300', symbol='000001', symbols=['000001', '000002', '000003'])`

## alpha_1320d_000001 alpha_1320d_000001

计算逻辑：股票日收益对指数日收益含截距回归的截距。
结果含义：正截距表示在该窗口线性模型中有未被指数解释的平均正收益成分，不是未来超额收益承诺。
数据窗口：默认预热1321个交易日。回归指数：sh000001。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('alpha_1320d_000001', symbol='000001', symbols=['000001', '000002', '000003'])`

## rsrs rsrs

计算逻辑：18日Low对High回归斜率，再以200个斜率计算Z值。
结果含义：正值表示最新Low对High回归斜率高于自身近期均值，负值相反；回归方向采用本平台参考公式。
数据窗口：默认预热217个交易日。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('rsrs', symbol='000001', symbols=['000001', '000002', '000003'])`

## MACD MACD

计算逻辑：12/26日EMA差值减9日信号EMA后乘2。
结果含义：正柱值表示DIF高于DEA，负柱值相反；数值保留价格单位。
数据窗口：默认预热250个交易日。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('MACD', symbol='000001', symbols=['000001', '000002', '000003'])`

## dif dif

计算逻辑：12日EMA减26日EMA。
结果含义：正值表示快线高于慢线，负值相反；绝对值受股票价格量级影响。
数据窗口：默认预热250个交易日。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('dif', symbol='000001', symbols=['000001', '000002', '000003'])`

## dea dea

计算逻辑：12/26日EMA差值的9日EMA。
结果含义：它是平滑后的DIF信号线，用来描述趋势变化的较慢部分，而非独立收益预测。
数据窗口：默认预热250个交易日。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('dea', symbol='000001', symbols=['000001', '000002', '000003'])`

## days_down_up days_down_up

计算逻辑：连续上涨天数减连续下跌天数再减1的绝对值。
结果含义：数值受连续方向与减1偏移共同影响；上涨n天为abs(n-1)，下跌n天为n+1，并非对称连续天数。
数据窗口：默认预热250个交易日。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('days_down_up', symbol='000001', symbols=['000001', '000002', '000003'])`

## amount_ma_20d amount_ma_20d

计算逻辑：窗口成交额（元）的算术均值。
结果含义：越大表示近期日均成交金额越多；它受公司规模和价格影响，不等于换手率。
数据窗口：默认预热20个交易日。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('amount_ma_20d', symbol='000001', symbols=['000001', '000002', '000003'])`

## sum_abs_rtn_amount_20d sum_abs_rtn_amount_20d

计算逻辑：窗口绝对日收益之和/窗口成交额之和。
结果含义：越大表示单位累计成交金额伴随更大价格波动，可描述流动性摩擦；不同金额单位下不可直接比较。
数据窗口：默认预热21个交易日。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('sum_abs_rtn_amount_20d', symbol='000001', symbols=['000001', '000002', '000003'])`

## volume_alpha_300d_000001 volume_alpha_300d_000001

计算逻辑：五日累计成交量变化率对指数同口径变化率回归的截距。
结果含义：正截距表示成交量变化中存在未被指数同口径量变解释的平均正成分。
数据窗口：默认预热305个交易日。回归指数：sh000001。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('volume_alpha_300d_000001', symbol='000001', symbols=['000001', '000002', '000003'])`

## volume_alpha_300d_000300 volume_alpha_300d_000300

计算逻辑：五日累计成交量变化率对指数同口径变化率回归的截距。
结果含义：正截距表示成交量变化中存在未被指数同口径量变解释的平均正成分。
数据窗口：默认预热305个交易日。回归指数：sh000300。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('volume_alpha_300d_000300', symbol='000001', symbols=['000001', '000002', '000003'])`

## rsi rsi

计算逻辑：14日Wilder递归平滑的相对强弱指标。
结果含义：较高表示平滑后的上涨价差相对下跌价差更强；指标本身不规定超买超卖阈值或交易动作。
数据窗口：默认预热250个交易日。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('rsi', symbol='000001', symbols=['000001', '000002', '000003'])`

## price_dist price_dist

计算逻辑：价格按1/10/100缩放后距离下一个整数的差。
结果含义：越小表示越接近缩放后的下一个整数关口，整数点返回1；它不衡量未来突破概率。
数据窗口：默认预热1个交易日。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('price_dist', symbol='000001', symbols=['000001', '000002', '000003'])`

## days_beyond_upper_lower_21d days_beyond_upper_lower_21d

计算逻辑：每日滚动Z值大于1与小于-1的窗口天数之差。
结果含义：正值表示近期高于自身滚动均值一倍标准差的天数更多，负值表示低于的天数更多。
数据窗口：默认预热41个交易日。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('days_beyond_upper_lower_21d', symbol='000001', symbols=['000001', '000002', '000003'])`

## return_std_21d return_std_21d

计算逻辑：窗口日收益的总体标准差。
结果含义：越大表示近期日收益波动越大；没有年化，也不表示收益方向。
数据窗口：默认预热22个交易日。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('return_std_21d', symbol='000001', symbols=['000001', '000002', '000003'])`

## high_low_21d high_low_21d

计算逻辑：窗口累计净值最高/最低之比，等价于同口径收盘价最高/最低。
结果含义：至少为1，越大表示窗口价格高低跨度越大，既可能来自趋势也可能来自往返波动。
数据窗口：默认预热21个交易日。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('high_low_21d', symbol='000001', symbols=['000001', '000002', '000003'])`

## return_std_42d return_std_42d

计算逻辑：窗口日收益的总体标准差。
结果含义：越大表示近期日收益波动越大；没有年化，也不表示收益方向。
数据窗口：默认预热43个交易日。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('return_std_42d', symbol='000001', symbols=['000001', '000002', '000003'])`

## high_low_42d high_low_42d

计算逻辑：窗口累计净值最高/最低之比，等价于同口径收盘价最高/最低。
结果含义：至少为1，越大表示窗口价格高低跨度越大，既可能来自趋势也可能来自往返波动。
数据窗口：默认预热42个交易日。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('high_low_42d', symbol='000001', symbols=['000001', '000002', '000003'])`

## return_std_63d return_std_63d

计算逻辑：窗口日收益的总体标准差。
结果含义：越大表示近期日收益波动越大；没有年化，也不表示收益方向。
数据窗口：默认预热64个交易日。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('return_std_63d', symbol='000001', symbols=['000001', '000002', '000003'])`

## high_low_63d high_low_63d

计算逻辑：窗口累计净值最高/最低之比，等价于同口径收盘价最高/最低。
结果含义：至少为1，越大表示窗口价格高低跨度越大，既可能来自趋势也可能来自往返波动。
数据窗口：默认预热63个交易日。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('high_low_63d', symbol='000001', symbols=['000001', '000002', '000003'])`

## return_std_126d return_std_126d

计算逻辑：窗口日收益的总体标准差。
结果含义：越大表示近期日收益波动越大；没有年化，也不表示收益方向。
数据窗口：默认预热127个交易日。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('return_std_126d', symbol='000001', symbols=['000001', '000002', '000003'])`

## high_low_126d high_low_126d

计算逻辑：窗口累计净值最高/最低之比，等价于同口径收盘价最高/最低。
结果含义：至少为1，越大表示窗口价格高低跨度越大，既可能来自趋势也可能来自往返波动。
数据窗口：默认预热126个交易日。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('high_low_126d', symbol='000001', symbols=['000001', '000002', '000003'])`

## return_std_252d return_std_252d

计算逻辑：窗口日收益的总体标准差。
结果含义：越大表示近期日收益波动越大；没有年化，也不表示收益方向。
数据窗口：默认预热253个交易日。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('return_std_252d', symbol='000001', symbols=['000001', '000002', '000003'])`

## high_low_252d high_low_252d

计算逻辑：窗口累计净值最高/最低之比，等价于同口径收盘价最高/最低。
结果含义：至少为1，越大表示窗口价格高低跨度越大，既可能来自趋势也可能来自往返波动。
数据窗口：默认预热252个交易日。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('high_low_252d', symbol='000001', symbols=['000001', '000002', '000003'])`

## sharpe_60d sharpe_60d

计算逻辑：窗口日收益均值/总体标准差，不年化、不扣无风险利率。
结果含义：正值表示窗口平均日收益为正，绝对值按波动缩放；不是年化或扣除无风险利率后的标准Sharpe。
数据窗口：默认预热61个交易日。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('sharpe_60d', symbol='000001', symbols=['000001', '000002', '000003'])`

## sharpe_750d sharpe_750d

计算逻辑：窗口日收益均值/总体标准差，不年化、不扣无风险利率。
结果含义：正值表示窗口平均日收益为正，绝对值按波动缩放；不是年化或扣除无风险利率后的标准Sharpe。
数据窗口：默认预热751个交易日。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('sharpe_750d', symbol='000001', symbols=['000001', '000002', '000003'])`

## adjusted_sharpe_750d adjusted_sharpe_750d

计算逻辑：窗口日收益均值/总体标准差的四次方。
结果含义：符号仍由平均收益决定，但对波动施加四次方惩罚，不能与普通Sharpe直接比较量级。
数据窗口：默认预热751个交易日。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('adjusted_sharpe_750d', symbol='000001', symbols=['000001', '000002', '000003'])`

## beta_60d_000300 beta_60d_000300

计算逻辑：股票日收益对指数日收益含截距回归的斜率。
结果含义：Beta为1表示模型中对指数收益变化约一倍敏感；负值表示反向敏感。
数据窗口：默认预热61个交易日。回归指数：sh000300。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('beta_60d_000300', symbol='000001', symbols=['000001', '000002', '000003'])`

## beta_125d_000300 beta_125d_000300

计算逻辑：股票日收益对指数日收益含截距回归的斜率。
结果含义：Beta为1表示模型中对指数收益变化约一倍敏感；负值表示反向敏感。
数据窗口：默认预热126个交易日。回归指数：sh000300。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('beta_125d_000300', symbol='000001', symbols=['000001', '000002', '000003'])`

## beta_250d_000300 beta_250d_000300

计算逻辑：股票日收益对指数日收益含截距回归的斜率。
结果含义：Beta为1表示模型中对指数收益变化约一倍敏感；负值表示反向敏感。
数据窗口：默认预热251个交易日。回归指数：sh000300。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('beta_250d_000300', symbol='000001', symbols=['000001', '000002', '000003'])`

## beta_500d_000300 beta_500d_000300

计算逻辑：股票日收益对指数日收益含截距回归的斜率。
结果含义：Beta为1表示模型中对指数收益变化约一倍敏感；负值表示反向敏感。
数据窗口：默认预热501个交易日。回归指数：sh000300。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('beta_500d_000300', symbol='000001', symbols=['000001', '000002', '000003'])`

## beta_1000d_000300 beta_1000d_000300

计算逻辑：股票日收益对指数日收益含截距回归的斜率。
结果含义：Beta为1表示模型中对指数收益变化约一倍敏感；负值表示反向敏感。
数据窗口：默认预热1001个交易日。回归指数：sh000300。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('beta_1000d_000300', symbol='000001', symbols=['000001', '000002', '000003'])`

## beta_1320d_000001 beta_1320d_000001

计算逻辑：股票日收益对指数日收益含截距回归的斜率。
结果含义：Beta为1表示模型中对指数收益变化约一倍敏感；负值表示反向敏感。
数据窗口：默认预热1321个交易日。回归指数：sh000001。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('beta_1320d_000001', symbol='000001', symbols=['000001', '000002', '000003'])`

## volume_beta_120d_000300 volume_beta_120d_000300

计算逻辑：五日累计成交量变化率对指数同口径变化率回归的斜率。
结果含义：越大表示成交量变化对指数成交量变化更敏感；它不是价格收益Beta。
数据窗口：默认预热125个交易日。回归指数：sh000300。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('volume_beta_120d_000300', symbol='000001', symbols=['000001', '000002', '000003'])`

## sigma_1320d_000001 sigma_1320d_000001

计算逻辑：股票日收益对指数回归后残差的总体标准差。
结果含义：越大表示该窗口内未被指数线性模型解释的收益波动越大。
数据窗口：默认预热1321个交易日。回归指数：sh000001。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('sigma_1320d_000001', symbol='000001', symbols=['000001', '000002', '000003'])`

## sigma_1320d_000300 sigma_1320d_000300

计算逻辑：股票日收益对指数回归后残差的总体标准差。
结果含义：越大表示该窗口内未被指数线性模型解释的收益波动越大。
数据窗口：默认预热1321个交易日。回归指数：sh000300。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('sigma_1320d_000300', symbol='000001', symbols=['000001', '000002', '000003'])`

## beta_consistency_1320d_000300 beta_consistency_1320d_000300

计算逻辑：股票对指数回归的Beta乘残差后的总体标准差。
结果含义：这是Beta加权的残差波动，较大表示该量更波动，不能把高值直接解释为更稳定。
数据窗口：默认预热1321个交易日。回归指数：sh000300。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('beta_consistency_1320d_000300', symbol='000001', symbols=['000001', '000002', '000003'])`

## log_price log_price

计算逻辑：收盘价的自然对数。
结果含义：用于压缩价格量级差异；它仍然反映价格水平，不是估值高低判断。
数据窗口：默认预热1个交易日。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('daily-bars',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('log_price', symbol='000001', symbols=['000001', '000002', '000003'])`

## size size

计算逻辑：最新可见总市值（元）除以百万后取负自然对数。
结果含义：越小表示所用快照总市值越大；它描述规模，不代表公司质量。
数据窗口：默认预热1个交易日。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('market-values',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('size', symbol='000001', symbols=['000001', '000002', '000003'])`

## float_size float_size

计算逻辑：最新可见流通市值（元）除以百万后取负自然对数。
结果含义：越小表示所用快照流通市值越大；不同于总市值规模。
数据窗口：默认预热1个交易日。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('market-values',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('float_size', symbol='000001', symbols=['000001', '000002', '000003'])`

## nl_size nl_size

计算逻辑：显式股票池内Size三次方对Size含截距回归的残差。
结果含义：正值表示Size三次方高于池内线性拟合值，负值相反；结果依赖所选股票池，不等于单纯小盘得分。
数据窗口：默认预热1个交易日。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('market-values',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('nl_size', symbol='000001', symbols=['000001', '000002', '000003'])`

## npm_q npm_q

计算逻辑：CrossSectionalRank((net_profit) / operating_revenue)；流量采用quarter口径，时点分母取同报告期末值。
结果含义：比率为小数，不乘100；截面排名采用平均并列秩/N，越高表示原始比率越高，不保证未来收益。
数据约束：合并CNY报表，同一来源、相同报告期；TTM=当期累计+上年全年-上年同期；单季=累计差分。年度项只取最新可见年报。市值取决策时点最新可见快照，不推算为当日市值。分母非正、缺期或任何股票池成员缺失均不可用。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('income-statements',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('npm_q', symbol='000001', symbols=['000001', '000002', '000003'])`

## asset_turnover asset_turnover

计算逻辑：CrossSectionalRank((operating_revenue) / total_assets)；流量采用ttm口径，时点分母取同报告期末值。
结果含义：比率为小数，不乘100；截面排名采用平均并列秩/N，越高表示原始比率越高，不保证未来收益。
数据约束：合并CNY报表，同一来源、相同报告期；TTM=当期累计+上年全年-上年同期；单季=累计差分。年度项只取最新可见年报。市值取决策时点最新可见快照，不推算为当日市值。分母非正、缺期或任何股票池成员缺失均不可用。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('balance-sheets', 'income-statements')

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('asset_turnover', symbol='000001', symbols=['000001', '000002', '000003'])`

## npm_y npm_y

计算逻辑：CrossSectionalRank((net_profit) / operating_revenue)；流量采用annual口径，时点分母取同报告期末值。
结果含义：比率为小数，不乘100；截面排名采用平均并列秩/N，越高表示原始比率越高，不保证未来收益。
数据约束：合并CNY报表，同一来源、相同报告期；TTM=当期累计+上年全年-上年同期；单季=累计差分。年度项只取最新可见年报。市值取决策时点最新可见快照，不推算为当日市值。分母非正、缺期或任何股票池成员缺失均不可用。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('income-statements',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('npm_y', symbol='000001', symbols=['000001', '000002', '000003'])`

## opm_y opm_y

计算逻辑：CrossSectionalRank((operating_profit) / operating_revenue)；流量采用annual口径，时点分母取同报告期末值。
结果含义：比率为小数，不乘100；截面排名采用平均并列秩/N，越高表示原始比率越高，不保证未来收益。
数据约束：合并CNY报表，同一来源、相同报告期；TTM=当期累计+上年全年-上年同期；单季=累计差分。年度项只取最新可见年报。市值取决策时点最新可见快照，不推算为当日市值。分母非正、缺期或任何股票池成员缺失均不可用。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('income-statements',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('opm_y', symbol='000001', symbols=['000001', '000002', '000003'])`

## npm_ttm npm_ttm

计算逻辑：CrossSectionalRank((net_profit) / operating_revenue)；流量采用ttm口径，时点分母取同报告期末值。
结果含义：比率为小数，不乘100；截面排名采用平均并列秩/N，越高表示原始比率越高，不保证未来收益。
数据约束：合并CNY报表，同一来源、相同报告期；TTM=当期累计+上年全年-上年同期；单季=累计差分。年度项只取最新可见年报。市值取决策时点最新可见快照，不推算为当日市值。分母非正、缺期或任何股票池成员缺失均不可用。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('income-statements',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('npm_ttm', symbol='000001', symbols=['000001', '000002', '000003'])`

## opm_ttm opm_ttm

计算逻辑：CrossSectionalRank((operating_profit) / operating_revenue)；流量采用ttm口径，时点分母取同报告期末值。
结果含义：比率为小数，不乘100；截面排名采用平均并列秩/N，越高表示原始比率越高，不保证未来收益。
数据约束：合并CNY报表，同一来源、相同报告期；TTM=当期累计+上年全年-上年同期；单季=累计差分。年度项只取最新可见年报。市值取决策时点最新可见快照，不推算为当日市值。分母非正、缺期或任何股票池成员缺失均不可用。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('income-statements',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('opm_ttm', symbol='000001', symbols=['000001', '000002', '000003'])`

## receivable_turnover receivable_turnover

计算逻辑：CrossSectionalRank((operating_revenue) / accounts_receivable)；流量采用ttm口径，时点分母取同报告期末值。
结果含义：比率为小数，不乘100；截面排名采用平均并列秩/N，越高表示原始比率越高，不保证未来收益。
数据约束：合并CNY报表，同一来源、相同报告期；TTM=当期累计+上年全年-上年同期；单季=累计差分。年度项只取最新可见年报。市值取决策时点最新可见快照，不推算为当日市值。分母非正、缺期或任何股票池成员缺失均不可用。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('balance-sheets', 'income-statements')

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('receivable_turnover', symbol='000001', symbols=['000001', '000002', '000003'])`

## equity_turnover equity_turnover

计算逻辑：CrossSectionalRank((operating_revenue) / total_equity)；流量采用ttm口径，时点分母取同报告期末值。
结果含义：比率为小数，不乘100；截面排名采用平均并列秩/N，越高表示原始比率越高，不保证未来收益。
数据约束：合并CNY报表，同一来源、相同报告期；TTM=当期累计+上年全年-上年同期；单季=累计差分。年度项只取最新可见年报。市值取决策时点最新可见快照，不推算为当日市值。分母非正、缺期或任何股票池成员缺失均不可用。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('balance-sheets', 'income-statements')

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('equity_turnover', symbol='000001', symbols=['000001', '000002', '000003'])`

## sales_to_market sales_to_market

计算逻辑：(operating_revenue) / market_cap；流量采用quarter口径，时点分母取同报告期末值。
结果含义：比率为小数，不乘100；截面排名采用平均并列秩/N，越高表示原始比率越高，不保证未来收益。
数据约束：合并CNY报表，同一来源、相同报告期；TTM=当期累计+上年全年-上年同期；单季=累计差分。年度项只取最新可见年报。市值取决策时点最新可见快照，不推算为当日市值。分母非正、缺期或任何股票池成员缺失均不可用。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('income-statements', 'market-values')

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('sales_to_market', symbol='000001', symbols=['000001', '000002', '000003'])`

## eps_y eps_y

计算逻辑：CrossSectionalRank((eps) / one)；流量采用annual口径，时点分母取同报告期末值。
结果含义：比率为小数，不乘100；截面排名采用平均并列秩/N，越高表示原始比率越高，不保证未来收益。
数据约束：合并CNY报表，同一来源、相同报告期；TTM=当期累计+上年全年-上年同期；单季=累计差分。年度项只取最新可见年报。市值取决策时点最新可见快照，不推算为当日市值。分母非正、缺期或任何股票池成员缺失均不可用。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('income-statements',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('eps_y', symbol='000001', symbols=['000001', '000002', '000003'])`

## np_to_inventory_yoy np_to_inventory_yoy

计算逻辑：CrossSectionalRank((NetProfit_Q / Inventory) / (上年同季NetProfit_Q / 上年同季Inventory) - 1)；流量采用quarter口径，时点分母取同报告期末值。
结果含义：比率为小数，不乘100；截面排名采用平均并列秩/N，越高表示原始比率越高，不保证未来收益。
数据约束：合并CNY报表，同一来源、相同报告期；TTM=当期累计+上年全年-上年同期；单季=累计差分。年度项只取最新可见年报。市值取决策时点最新可见快照，不推算为当日市值。分母非正、缺期或任何股票池成员缺失均不可用。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('balance-sheets', 'income-statements')

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('np_to_inventory_yoy', symbol='000001', symbols=['000001', '000002', '000003'])`

## market_value_leverage market_value_leverage

计算逻辑：CrossSectionalRank((market_cap-total_liabilities+current_liabilities) / market_cap)；流量采用point口径，时点分母取同报告期末值。
结果含义：比率为小数，不乘100；截面排名采用平均并列秩/N，越高表示原始比率越高，不保证未来收益。
数据约束：合并CNY报表，同一来源、相同报告期；TTM=当期累计+上年全年-上年同期；单季=累计差分。年度项只取最新可见年报。市值取决策时点最新可见快照，不推算为当日市值。分母非正、缺期或任何股票池成员缺失均不可用。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('balance-sheets', 'market-values')

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('market_value_leverage', symbol='000001', symbols=['000001', '000002', '000003'])`

## debt_asset_ratio debt_asset_ratio

计算逻辑：(total_liabilities) / total_assets；流量采用annual口径，时点分母取同报告期末值。
结果含义：比率为小数，不乘100；截面排名采用平均并列秩/N，越高表示原始比率越高，不保证未来收益。
数据约束：合并CNY报表，同一来源、相同报告期；TTM=当期累计+上年全年-上年同期；单季=累计差分。年度项只取最新可见年报。市值取决策时点最新可见快照，不推算为当日市值。分母非正、缺期或任何股票池成员缺失均不可用。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('balance-sheets',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('debt_asset_ratio', symbol='000001', symbols=['000001', '000002', '000003'])`

## de de

计算逻辑：(total_liabilities) / total_equity；流量采用point口径，时点分母取同报告期末值。
结果含义：比率为小数，不乘100；截面排名采用平均并列秩/N，越高表示原始比率越高，不保证未来收益。
数据约束：合并CNY报表，同一来源、相同报告期；TTM=当期累计+上年全年-上年同期；单季=累计差分。年度项只取最新可见年报。市值取决策时点最新可见快照，不推算为当日市值。分母非正、缺期或任何股票池成员缺失均不可用。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('balance-sheets',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('de', symbol='000001', symbols=['000001', '000002', '000003'])`

## financial_leverage financial_leverage

计算逻辑：CrossSectionalRank((total_assets) / total_equity)；流量采用point口径，时点分母取同报告期末值。
结果含义：比率为小数，不乘100；截面排名采用平均并列秩/N，越高表示原始比率越高，不保证未来收益。
数据约束：合并CNY报表，同一来源、相同报告期；TTM=当期累计+上年全年-上年同期；单季=累计差分。年度项只取最新可见年报。市值取决策时点最新可见快照，不推算为当日市值。分母非正、缺期或任何股票池成员缺失均不可用。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('balance-sheets',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('financial_leverage', symbol='000001', symbols=['000001', '000002', '000003'])`

## current_ratio current_ratio

计算逻辑：(current_assets) / current_liabilities；流量采用annual口径，时点分母取同报告期末值。
结果含义：比率为小数，不乘100；截面排名采用平均并列秩/N，越高表示原始比率越高，不保证未来收益。
数据约束：合并CNY报表，同一来源、相同报告期；TTM=当期累计+上年全年-上年同期；单季=累计差分。年度项只取最新可见年报。市值取决策时点最新可见快照，不推算为当日市值。分母非正、缺期或任何股票池成员缺失均不可用。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('balance-sheets',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('current_ratio', symbol='000001', symbols=['000001', '000002', '000003'])`

## quick_ratio quick_ratio

计算逻辑：(current_assets-inventory) / current_liabilities；流量采用annual口径，时点分母取同报告期末值。
结果含义：比率为小数，不乘100；截面排名采用平均并列秩/N，越高表示原始比率越高，不保证未来收益。
数据约束：合并CNY报表，同一来源、相同报告期；TTM=当期累计+上年全年-上年同期；单季=累计差分。年度项只取最新可见年报。市值取决策时点最新可见快照，不推算为当日市值。分母非正、缺期或任何股票池成员缺失均不可用。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('balance-sheets',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('quick_ratio', symbol='000001', symbols=['000001', '000002', '000003'])`

## roe_y roe_y

计算逻辑：(parent_net_profit) / total_equity；流量采用annual口径，时点分母取同报告期末值。
结果含义：比率为小数，不乘100；截面排名采用平均并列秩/N，越高表示原始比率越高，不保证未来收益。
数据约束：合并CNY报表，同一来源、相同报告期；TTM=当期累计+上年全年-上年同期；单季=累计差分。年度项只取最新可见年报。市值取决策时点最新可见快照，不推算为当日市值。分母非正、缺期或任何股票池成员缺失均不可用。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('balance-sheets', 'income-statements')

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('roe_y', symbol='000001', symbols=['000001', '000002', '000003'])`

## roe_ttm roe_ttm

计算逻辑：(parent_net_profit) / total_equity；流量采用ttm口径，时点分母取同报告期末值。
结果含义：比率为小数，不乘100；截面排名采用平均并列秩/N，越高表示原始比率越高，不保证未来收益。
数据约束：合并CNY报表，同一来源、相同报告期；TTM=当期累计+上年全年-上年同期；单季=累计差分。年度项只取最新可见年报。市值取决策时点最新可见快照，不推算为当日市值。分母非正、缺期或任何股票池成员缺失均不可用。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('balance-sheets', 'income-statements')

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('roe_ttm', symbol='000001', symbols=['000001', '000002', '000003'])`

## roa_y roa_y

计算逻辑：CrossSectionalRank((net_profit) / total_assets)；流量采用annual口径，时点分母取同报告期末值。
结果含义：比率为小数，不乘100；截面排名采用平均并列秩/N，越高表示原始比率越高，不保证未来收益。
数据约束：合并CNY报表，同一来源、相同报告期；TTM=当期累计+上年全年-上年同期；单季=累计差分。年度项只取最新可见年报。市值取决策时点最新可见快照，不推算为当日市值。分母非正、缺期或任何股票池成员缺失均不可用。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('balance-sheets', 'income-statements')

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('roa_y', symbol='000001', symbols=['000001', '000002', '000003'])`

## roa_q roa_q

计算逻辑：CrossSectionalRank((net_profit) / total_assets)；流量采用quarter口径，时点分母取同报告期末值。
结果含义：比率为小数，不乘100；截面排名采用平均并列秩/N，越高表示原始比率越高，不保证未来收益。
数据约束：合并CNY报表，同一来源、相同报告期；TTM=当期累计+上年全年-上年同期；单季=累计差分。年度项只取最新可见年报。市值取决策时点最新可见快照，不推算为当日市值。分母非正、缺期或任何股票池成员缺失均不可用。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('balance-sheets', 'income-statements')

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('roa_q', symbol='000001', symbols=['000001', '000002', '000003'])`

## roa_ttm roa_ttm

计算逻辑：CrossSectionalRank((net_profit) / total_assets)；流量采用ttm口径，时点分母取同报告期末值。
结果含义：比率为小数，不乘100；截面排名采用平均并列秩/N，越高表示原始比率越高，不保证未来收益。
数据约束：合并CNY报表，同一来源、相同报告期；TTM=当期累计+上年全年-上年同期；单季=累计差分。年度项只取最新可见年报。市值取决策时点最新可见快照，不推算为当日市值。分母非正、缺期或任何股票池成员缺失均不可用。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('balance-sheets', 'income-statements')

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('roa_ttm', symbol='000001', symbols=['000001', '000002', '000003'])`

## inventory_turnover inventory_turnover

计算逻辑：CrossSectionalRank((operating_cost) / inventory)；流量采用ttm口径，时点分母取同报告期末值。
结果含义：比率为小数，不乘100；截面排名采用平均并列秩/N，越高表示原始比率越高，不保证未来收益。
数据约束：合并CNY报表，同一来源、相同报告期；TTM=当期累计+上年全年-上年同期；单季=累计差分。年度项只取最新可见年报。市值取决策时点最新可见快照，不推算为当日市值。分母非正、缺期或任何股票池成员缺失均不可用。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('balance-sheets', 'income-statements')

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('inventory_turnover', symbol='000001', symbols=['000001', '000002', '000003'])`

## cash_profit_ratio cash_profit_ratio

计算逻辑：CrossSectionalRank((operating_cash_flow-net_profit) / net_profit)；流量采用ttm口径，时点分母取同报告期末值。
结果含义：比率为小数，不乘100；截面排名采用平均并列秩/N，越高表示原始比率越高，不保证未来收益。
数据约束：合并CNY报表，同一来源、相同报告期；TTM=当期累计+上年全年-上年同期；单季=累计差分。年度项只取最新可见年报。市值取决策时点最新可见快照，不推算为当日市值。分母非正、缺期或任何股票池成员缺失均不可用。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('cash-flow-statements', 'income-statements')

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('cash_profit_ratio', symbol='000001', symbols=['000001', '000002', '000003'])`

## opt_tpro opt_tpro

计算逻辑：CrossSectionalRank((operating_profit) / total_profit)；流量采用quarter口径，时点分母取同报告期末值。
结果含义：比率为小数，不乘100；截面排名采用平均并列秩/N，越高表示原始比率越高，不保证未来收益。
数据约束：合并CNY报表，同一来源、相同报告期；TTM=当期累计+上年全年-上年同期；单季=累计差分。年度项只取最新可见年报。市值取决策时点最新可见快照，不推算为当日市值。分母非正、缺期或任何股票池成员缺失均不可用。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('income-statements',)

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('opt_tpro', symbol='000001', symbols=['000001', '000002', '000003'])`

## earnings_to_price earnings_to_price

计算逻辑：(parent_net_profit) / market_cap；流量采用ttm口径，时点分母取同报告期末值。
结果含义：比率为小数，不乘100；截面排名采用平均并列秩/N，越高表示原始比率越高，不保证未来收益。
数据约束：合并CNY报表，同一来源、相同报告期；TTM=当期累计+上年全年-上年同期；单季=累计差分。年度项只取最新可见年报。市值取决策时点最新可见快照，不推算为当日市值。分母非正、缺期或任何股票池成员缺失均不可用。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('income-statements', 'market-values')

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('earnings_to_price', symbol='000001', symbols=['000001', '000002', '000003'])`

## earnings_cut_to_market earnings_cut_to_market

计算逻辑：(adjusted_net_profit) / market_cap；流量采用ttm口径，时点分母取同报告期末值。
结果含义：比率为小数，不乘100；截面排名采用平均并列秩/N，越高表示原始比率越高，不保证未来收益。
数据约束：合并CNY报表，同一来源、相同报告期；TTM=当期累计+上年全年-上年同期；单季=累计差分。年度项只取最新可见年报。市值取决策时点最新可见快照，不推算为当日市值。分母非正、缺期或任何股票池成员缺失均不可用。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('income-statements', 'market-values')

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('earnings_cut_to_market', symbol='000001', symbols=['000001', '000002', '000003'])`

## ocf_to_market ocf_to_market

计算逻辑：(operating_cash_flow) / market_cap；流量采用ttm口径，时点分母取同报告期末值。
结果含义：比率为小数，不乘100；截面排名采用平均并列秩/N，越高表示原始比率越高，不保证未来收益。
数据约束：合并CNY报表，同一来源、相同报告期；TTM=当期累计+上年全年-上年同期；单季=累计差分。年度项只取最新可见年报。市值取决策时点最新可见快照，不推算为当日市值。分母非正、缺期或任何股票池成员缺失均不可用。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('cash-flow-statements', 'market-values')

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('ocf_to_market', symbol='000001', symbols=['000001', '000002', '000003'])`

## ncf_to_market ncf_to_market

计算逻辑：(operating_cash_flow+investing_cash_flow+financing_cash_flow) / market_cap；流量采用ttm口径，时点分母取同报告期末值。
结果含义：比率为小数，不乘100；截面排名采用平均并列秩/N，越高表示原始比率越高，不保证未来收益。
数据约束：合并CNY报表，同一来源、相同报告期；TTM=当期累计+上年全年-上年同期；单季=累计差分。年度项只取最新可见年报。市值取决策时点最新可见快照，不推算为当日市值。分母非正、缺期或任何股票池成员缺失均不可用。

参数 {'symbol': '证券代码', 'symbols': '截面项必传的显式股票池；其余可省略'} 默认 {'symbols': None} 数据 ('cash-flow-statements', 'market-values')

输出 {'available': True, 'value': float} 或 {'available': False, 'reason': str} 示例 {'available': True, 'value': 0.1}

`context.factor('ncf_to_market', symbol='000001', symbols=['000001', '000002', '000003'])`

## technical.new3c NEW3C · 50日均线上行，三日前收盘创20日新高，随后三日振幅不超过3%且缩量

计算逻辑：50日均线上行，三日前收盘创20日新高，随后三日振幅不超过3%且缩量。结果含义：形态满足返回1，否则返回0，连续指标返回原值。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('daily-bars',)

输出 指标值或数据不足说明 示例 {'available': True, 'value': 1}

`factor('technical.new3c', symbol='000001')`

## technical.lps LPS · 近五日出现放量突破，今天缩量回踩突破位，收盘守住支撑

计算逻辑：近五日出现放量突破，今天缩量回踩突破位，收盘守住支撑。结果含义：形态满足返回1，否则返回0，连续指标返回原值。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('daily-bars',)

输出 指标值或数据不足说明 示例 {'available': True, 'value': 1}

`factor('technical.lps', symbol='000001')`

## technical.joc JOC · 前20日高低差不超过15%，今日收盘放量突破区间上沿

计算逻辑：前20日高低差不超过15%，今日收盘放量突破区间上沿。结果含义：形态满足返回1，否则返回0，连续指标返回原值。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('daily-bars',)

输出 指标值或数据不足说明 示例 {'available': True, 'value': 1}

`factor('technical.joc', symbol='000001')`

## technical.w_bottom W_BOTTOM · 前40日分两段寻找相近双底，间隔至少五日，收盘放量突破颈线

计算逻辑：前40日分两段寻找相近双底，间隔至少五日，收盘放量突破颈线。结果含义：形态满足返回1，否则返回0，连续指标返回原值。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('daily-bars',)

输出 指标值或数据不足说明 示例 {'available': True, 'value': 1}

`factor('technical.w_bottom', symbol='000001')`

## technical.h1_strong H1_STRONG · 高1且十日涨幅超过3%，回调日振幅收缩

计算逻辑：高1且十日涨幅超过3%，回调日振幅收缩。结果含义：形态满足返回1，否则返回0，连续指标返回原值。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('daily-bars',)

输出 指标值或数据不足说明 示例 {'available': True, 'value': 1}

`factor('technical.h1_strong', symbol='000001')`

## technical.h1_mid H1_MID · 高1且十日涨幅为正，未达到强势标准

计算逻辑：高1且十日涨幅为正，未达到强势标准。结果含义：形态满足返回1，否则返回0，连续指标返回原值。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('daily-bars',)

输出 指标值或数据不足说明 示例 {'available': True, 'value': 1}

`factor('technical.h1_mid', symbol='000001')`

## technical.h1_weak H1_WEAK · 高1且十日涨幅非正

计算逻辑：高1且十日涨幅非正。结果含义：形态满足返回1，否则返回0，连续指标返回原值。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('daily-bars',)

输出 指标值或数据不足说明 示例 {'available': True, 'value': 1}

`factor('technical.h1_weak', symbol='000001')`

## technical.sos SOS · 突破前20日高点，量比至少1.5，日涨幅至少3%且收在日内区间上四分之一

计算逻辑：突破前20日高点，量比至少1.5，日涨幅至少3%且收在日内区间上四分之一。结果含义：形态满足返回1，否则返回0，连续指标返回原值。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('daily-bars',)

输出 指标值或数据不足说明 示例 {'available': True, 'value': 1}

`factor('technical.sos', symbol='000001')`

## technical.sos_h1 SOS_H1 · 前五日出现强势突破信号，今日出现高1

计算逻辑：前五日出现强势突破信号，今日出现高1。结果含义：形态满足返回1，否则返回0，连续指标返回原值。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('daily-bars',)

输出 指标值或数据不足说明 示例 {'available': True, 'value': 1}

`factor('technical.sos_h1', symbol='000001')`

## technical.trend TREND · 收盘在20日均线上，20日均线高于50日均线且两者均上行

计算逻辑：收盘在20日均线上，20日均线高于50日均线且两者均上行。结果含义：形态满足返回1，否则返回0，连续指标返回原值。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('daily-bars',)

输出 指标值或数据不足说明 示例 {'available': True, 'value': 1}

`factor('technical.trend', symbol='000001')`

## technical.resonance RESONANCE · 收盘价、5日、20日、60日均价依次降低

计算逻辑：收盘价、5日、20日、60日均价依次降低。结果含义：形态满足返回1，否则返回0，连续指标返回原值。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('daily-bars',)

输出 指标值或数据不足说明 示例 {'available': True, 'value': 1}

`factor('technical.resonance', symbol='000001')`

## technical.above50 ABOVE50 · 收盘价高于50日均线

计算逻辑：收盘价高于50日均线。结果含义：形态满足返回1，否则返回0，连续指标返回原值。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('daily-bars',)

输出 指标值或数据不足说明 示例 {'available': True, 'value': 1}

`factor('technical.above50', symbol='000001')`

## technical.above150 ABOVE150 · 收盘价高于150日均线

计算逻辑：收盘价高于150日均线。结果含义：形态满足返回1，否则返回0，连续指标返回原值。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('daily-bars',)

输出 指标值或数据不足说明 示例 {'available': True, 'value': 1}

`factor('technical.above150', symbol='000001')`

## technical.above200 ABOVE200 · 收盘价高于200日均线

计算逻辑：收盘价高于200日均线。结果含义：形态满足返回1，否则返回0，连续指标返回原值。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('daily-bars',)

输出 指标值或数据不足说明 示例 {'available': True, 'value': 1}

`factor('technical.above200', symbol='000001')`

## technical.dual_high DUAL_HIGH · 收盘同时达到20日和60日最高价

计算逻辑：收盘同时达到20日和60日最高价。结果含义：形态满足返回1，否则返回0，连续指标返回原值。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('daily-bars',)

输出 指标值或数据不足说明 示例 {'available': True, 'value': 1}

`factor('technical.dual_high', symbol='000001')`

## technical.hot HOT · 五日涨幅超过15%且收盘高于20日均价10%以上

计算逻辑：五日涨幅超过15%且收盘高于20日均价10%以上。结果含义：形态满足返回1，否则返回0，连续指标返回原值。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('daily-bars',)

输出 指标值或数据不足说明 示例 {'available': True, 'value': 1}

`factor('technical.hot', symbol='000001')`

## technical.low_vol LOW_VOL · 收盘低于五日前但高于20日均线，近五日高低价差不超过5%

计算逻辑：收盘低于五日前但高于20日均线，近五日高低价差不超过5%。结果含义：形态满足返回1，否则返回0，连续指标返回原值。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('daily-bars',)

输出 指标值或数据不足说明 示例 {'available': True, 'value': 1}

`factor('technical.low_vol', symbol='000001')`

## technical.oversold_drop OVERSOLD_DROP · 20日跌幅至少20%，14日上涨额占总波动不足30%

计算逻辑：20日跌幅至少20%，14日上涨额占总波动不足30%。结果含义：形态满足返回1，否则返回0，连续指标返回原值。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('daily-bars',)

输出 指标值或数据不足说明 示例 {'available': True, 'value': 1}

`factor('technical.oversold_drop', symbol='000001')`

## technical.vcp VCP · 三段五日振幅收窄且末段缩量

计算逻辑：三段五日振幅收窄且末段缩量。结果含义：形态满足返回1，否则返回0，连续指标返回原值。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('daily-bars',)

输出 指标值或数据不足说明 示例 {'available': True, 'value': 1}

`factor('technical.vcp', symbol='000001')`

## technical.c3 C3 · 三日最高与最低之差不超过最低价的3%

计算逻辑：三日最高与最低之差不超过最低价的3%。结果含义：形态满足返回1，否则返回0，连续指标返回原值。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('daily-bars',)

输出 指标值或数据不足说明 示例 {'available': True, 'value': 1}

`factor('technical.c3', symbol='000001')`

## technical.spring SPRING · 盘中下破前20日低点后收复

计算逻辑：盘中下破前20日低点后收复。结果含义：形态满足返回1，否则返回0，连续指标返回原值。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('daily-bars',)

输出 指标值或数据不足说明 示例 {'available': True, 'value': 1}

`factor('technical.spring', symbol='000001')`

## technical.mvp MVP · 15日至少12涨，均量增25%，价格涨20%

计算逻辑：15日至少12涨，均量增25%，价格涨20%。结果含义：形态满足返回1，否则返回0，连续指标返回原值。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('daily-bars',)

输出 指标值或数据不足说明 示例 {'available': True, 'value': 1}

`factor('technical.mvp', symbol='000001')`

## technical.mvp_loose MVP_LOOSE · 15日至少10涨，均量增15%，价格涨15%

计算逻辑：15日至少10涨，均量增15%，价格涨15%。结果含义：形态满足返回1，否则返回0，连续指标返回原值。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('daily-bars',)

输出 指标值或数据不足说明 示例 {'available': True, 'value': 1}

`factor('technical.mvp_loose', symbol='000001')`

## technical.nr4 NR4 · 四日最小日内价差

计算逻辑：四日最小日内价差。结果含义：形态满足返回1，否则返回0，连续指标返回原值。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('daily-bars',)

输出 指标值或数据不足说明 示例 {'available': True, 'value': 1}

`factor('technical.nr4', symbol='000001')`

## technical.nr7 NR7 · 七日最小日内价差

计算逻辑：七日最小日内价差。结果含义：形态满足返回1，否则返回0，连续指标返回原值。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('daily-bars',)

输出 指标值或数据不足说明 示例 {'available': True, 'value': 1}

`factor('technical.nr7', symbol='000001')`

## technical.ib IB · 今日高低区间包含于昨日

计算逻辑：今日高低区间包含于昨日。结果含义：形态满足返回1，否则返回0，连续指标返回原值。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('daily-bars',)

输出 指标值或数据不足说明 示例 {'available': True, 'value': 1}

`factor('technical.ib', symbol='000001')`

## technical.ibs IBS · 收盘价在日内区间的位置，0至1

计算逻辑：收盘价在日内区间的位置，0至1。结果含义：形态满足返回1，否则返回0，连续指标返回原值。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('daily-bars',)

输出 指标值或数据不足说明 示例 {'available': True, 'value': 1}

`factor('technical.ibs', symbol='000001')`

## technical.vol VOL · 成交量相对前20日均量的倍数

计算逻辑：成交量相对前20日均量的倍数。结果含义：形态满足返回1，否则返回0，连续指标返回原值。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('daily-bars',)

输出 指标值或数据不足说明 示例 {'available': True, 'value': 1}

`factor('technical.vol', symbol='000001')`

## technical.volume_up VOLUME_UP · 放量上涨，量比至少1.5

计算逻辑：放量上涨，量比至少1.5。结果含义：形态满足返回1，否则返回0，连续指标返回原值。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('daily-bars',)

输出 指标值或数据不足说明 示例 {'available': True, 'value': 1}

`factor('technical.volume_up', symbol='000001')`

## technical.breakout BREAKOUT · 收盘突破前20日最高价

计算逻辑：收盘突破前20日最高价。结果含义：形态满足返回1，否则返回0，连续指标返回原值。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('daily-bars',)

输出 指标值或数据不足说明 示例 {'available': True, 'value': 1}

`factor('technical.breakout', symbol='000001')`

## technical.volume_break VOLUME_BREAK · 放量突破前20日高点，量比至少1.5

计算逻辑：放量突破前20日高点，量比至少1.5。结果含义：形态满足返回1，否则返回0，连续指标返回原值。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('daily-bars',)

输出 指标值或数据不足说明 示例 {'available': True, 'value': 1}

`factor('technical.volume_break', symbol='000001')`

## technical.near_break NEAR_BREAK · 收盘距离前20日高点不足3%且未突破

计算逻辑：收盘距离前20日高点不足3%且未突破。结果含义：形态满足返回1，否则返回0，连续指标返回原值。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('daily-bars',)

输出 指标值或数据不足说明 示例 {'available': True, 'value': 1}

`factor('technical.near_break', symbol='000001')`

## technical.contract CONTRACT · 接近前20日高点且呈VCP形态

计算逻辑：接近前20日高点且呈VCP形态。结果含义：形态满足返回1，否则返回0，连续指标返回原值。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('daily-bars',)

输出 指标值或数据不足说明 示例 {'available': True, 'value': 1}

`factor('technical.contract', symbol='000001')`

## technical.cross50 CROSS50 · 收盘由下向上穿过50日均线

计算逻辑：收盘由下向上穿过50日均线。结果含义：形态满足返回1，否则返回0，连续指标返回原值。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('daily-bars',)

输出 指标值或数据不足说明 示例 {'available': True, 'value': 1}

`factor('technical.cross50', symbol='000001')`

## technical.cross20 CROSS20 · 收盘上穿20日指数均线，以首日收盘初始化

计算逻辑：收盘上穿20日指数均线，以首日收盘初始化。结果含义：形态满足返回1，否则返回0，连续指标返回原值。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('daily-bars',)

输出 指标值或数据不足说明 示例 {'available': True, 'value': 1}

`factor('technical.cross20', symbol='000001')`

## technical.bull BULL · 50、150、200日均线依次多头排列

计算逻辑：50、150、200日均线依次多头排列。结果含义：形态满足返回1，否则返回0，连续指标返回原值。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('daily-bars',)

输出 指标值或数据不足说明 示例 {'available': True, 'value': 1}

`factor('technical.bull', symbol='000001')`

## technical.minervini MINERVINI · 多头排列且200日均线上行，距年低至少30%，距年高至多25%，不含相对排名

计算逻辑：多头排列且200日均线上行，距年低至少30%，距年高至多25%，不含相对排名。结果含义：形态满足返回1，否则返回0，连续指标返回原值。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('daily-bars',)

输出 指标值或数据不足说明 示例 {'available': True, 'value': 1}

`factor('technical.minervini', symbol='000001')`

## technical.low20 LOW20 · 收盘创20日新低

计算逻辑：收盘创20日新低。结果含义：形态满足返回1，否则返回0，连续指标返回原值。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('daily-bars',)

输出 指标值或数据不足说明 示例 {'available': True, 'value': 1}

`factor('technical.low20', symbol='000001')`

## technical.high60 HIGH60 · 收盘创60日新高

计算逻辑：收盘创60日新高。结果含义：形态满足返回1，否则返回0，连续指标返回原值。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('daily-bars',)

输出 指标值或数据不足说明 示例 {'available': True, 'value': 1}

`factor('technical.high60', symbol='000001')`

## technical.high120 HIGH120 · 收盘创120日新高

计算逻辑：收盘创120日新高。结果含义：形态满足返回1，否则返回0，连续指标返回原值。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('daily-bars',)

输出 指标值或数据不足说明 示例 {'available': True, 'value': 1}

`factor('technical.high120', symbol='000001')`

## technical.high250 HIGH250 · 收盘创250日新高

计算逻辑：收盘创250日新高。结果含义：形态满足返回1，否则返回0，连续指标返回原值。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('daily-bars',)

输出 指标值或数据不足说明 示例 {'available': True, 'value': 1}

`factor('technical.high250', symbol='000001')`

## technical.low250 LOW250 · 收盘创250日新低

计算逻辑：收盘创250日新低。结果含义：形态满足返回1，否则返回0，连续指标返回原值。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('daily-bars',)

输出 指标值或数据不足说明 示例 {'available': True, 'value': 1}

`factor('technical.low250', symbol='000001')`

## technical.cs CS · 收盘相对5日均价偏离百分比

计算逻辑：收盘相对5日均价偏离百分比。结果含义：形态满足返回1，否则返回0，连续指标返回原值。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('daily-bars',)

输出 指标值或数据不足说明 示例 {'available': True, 'value': 1}

`factor('technical.cs', symbol='000001')`

## technical.cs_cross CS_CROSS · 五日均价偏离率上穿零轴

计算逻辑：五日均价偏离率上穿零轴。结果含义：形态满足返回1，否则返回0，连续指标返回原值。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('daily-bars',)

输出 指标值或数据不足说明 示例 {'available': True, 'value': 1}

`factor('technical.cs_cross', symbol='000001')`

## technical.cs_accel CS_ACCEL · 五日均价偏离率上升且增幅扩大

计算逻辑：五日均价偏离率上升且增幅扩大。结果含义：形态满足返回1，否则返回0，连续指标返回原值。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('daily-bars',)

输出 指标值或数据不足说明 示例 {'available': True, 'value': 1}

`factor('technical.cs_accel', symbol='000001')`

## technical.diverge DIVERGE · 收盘创20日新高且成交量低于前20日均量

计算逻辑：收盘创20日新高且成交量低于前20日均量。结果含义：形态满足返回1，否则返回0，连续指标返回原值。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('daily-bars',)

输出 指标值或数据不足说明 示例 {'available': True, 'value': 1}

`factor('technical.diverge', symbol='000001')`

## technical.h1 H1 · 前日高点下降后今日高点抬升

计算逻辑：前日高点下降后今日高点抬升。结果含义：形态满足返回1，否则返回0，连续指标返回原值。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('daily-bars',)

输出 指标值或数据不足说明 示例 {'available': True, 'value': 1}

`factor('technical.h1', symbol='000001')`

## technical.rps RPS · 决策时点可见的板块行情快照中20日涨幅全市场百分位，快照只保留最新一期

计算逻辑：决策时点可见的板块行情快照中20日涨幅全市场百分位，快照只保留最新一期。结果含义：形态满足返回1，否则返回0，连续指标返回原值。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('board-members',)

输出 指标值或数据不足说明 示例 {'available': True, 'value': 1}

`factor('technical.rps', symbol='000001')`

## technical.sctr SCTR 趋势强度百分位

5、20、30 日涨幅按 20%、30%、50% 加权，同分取百分位上界。默认使用最近可见的全市场板块快照，可传入同日截面。缺少快照不回填。

参数 {'symbol': '证券代码', 'symbols': '可选股票代码列表，须包含目标股票'} 默认 {'symbols': None} 数据 ('board-members',)

输出 百分位 0–100 示例 {'available': True, 'value': 50}

`context.factor('technical.sctr', symbol='000001', symbols=['000001','000002'])`

## financial.dy DY 区间股息率

以最新可见行情日为终点，向前取指定自然日数（左开右闭），按除息日去重的每十股税前现金之和除以十，再除以期末收盘价。无分红数据返回不可用。

参数 {'symbol': '证券代码', 'days': '自然日数，默认365'} 默认 {'days': 365} 数据 ('daily-bars', 'dividend-plans')

输出 百分数 示例 {'available': True, 'value': 3.2}

`context.factor('financial.dy', symbol='000001', days=365)`

## financial.pr PR 财务筛查

正市盈率除以正 ROE_TTM 百分数

参数 {'symbol': '证券代码'} 默认 {} 数据 ('balance-sheets', 'income-statements', 'market-values')

输出 正市盈率除以正 ROE_TTM 百分数 示例 {'available': True, 'value': 1}

`context.factor('financial.pr', symbol='000001')`

## financial.risk RISK 财务筛查

负债率达到60/80计2/4分，利润增速负值或不高于-30计1/3分，ROE低于5或为负计1/3分

参数 {'symbol': '证券代码'} 默认 {} 数据 ('balance-sheets', 'income-statements', 'financial-indicators')

输出 负债率达到60/80计2/4分，利润增速负值或不高于-30计1/3分，ROE低于5或为负计1/3分 示例 {'available': True, 'value': 1}

`context.factor('financial.risk', symbol='000001')`

## financial.cap 总市值（亿元）

使用决策时点可见的总市值（亿元），缺失不补零。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('market-values',)

输出 总市值（亿元） 示例 {'available': True, 'value': 10}

`context.factor('financial.cap', symbol='000001')`

## financial.pe 最新市盈率

使用决策时点可见的最新市盈率，缺失不补零。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('market-values',)

输出 最新市盈率 示例 {'available': True, 'value': 10}

`context.factor('financial.pe', symbol='000001')`

## financial.pb 最新市净率

使用决策时点可见的最新市净率，缺失不补零。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('market-values',)

输出 最新市净率 示例 {'available': True, 'value': 10}

`context.factor('financial.pb', symbol='000001')`

## financial.growth 归母净利润同比增速（%）

使用决策时点可见的归母净利润同比增速（%），缺失不补零。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('financial-indicators',)

输出 归母净利润同比增速（%） 示例 {'available': True, 'value': 10}

`context.factor('financial.growth', symbol='000001')`

## financial.holders 股东户数变动率（%）

使用决策时点可见的股东户数变动率（%），缺失不补零。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('shareholder-counts',)

输出 股东户数变动率（%） 示例 {'available': True, 'value': 10}

`context.factor('financial.holders', symbol='000001')`

## financial.debt 资产负债率（%）

使用决策时点可见的资产负债率（%），缺失不补零。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('balance-sheets',)

输出 资产负债率（%） 示例 {'available': True, 'value': 10}

`context.factor('financial.debt', symbol='000001')`

## financial.roe_min 最近连续三个年报披露的最低 ROE（%）

使用决策时点可见的最近连续三个年报披露的最低 ROE（%），缺失不补零。

参数 {'symbol': '证券代码'} 默认 {} 数据 ('financial-indicators',)

输出 最近连续三个年报披露的最低 ROE（%） 示例 {'available': True, 'value': 10}

`context.factor('financial.roe_min', symbol='000001')`
