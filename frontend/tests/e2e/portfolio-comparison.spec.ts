import { expect, type Page, test } from "@playwright/test"

async function expectMarkersAligned(page: Page) {
  const coordinates = await page.locator("[data-trade-marker]").evaluateAll((markers) =>
    markers.map((marker) => {
      // 两日 fixture 直接对照主曲线端点；轴文字会为避免溢出自行内移。
      const firstDay = document.querySelector(".recharts-xAxis text")?.textContent
      const curve = document.querySelector(".recharts-area-curve") as SVGPathElement
      const curvePoint = curve.getPointAtLength(
        marker.getAttribute("data-marker-day") === firstDay ? 0 : curve.getTotalLength(),
      )
      const circle = marker.querySelector("circle")
      const path = marker.querySelector("path")
      const centerX = circle?.getAttribute("cx") ?? path?.getAttribute("d")?.split(" ")[1]
      const centerY = circle
        ? Number(circle.getAttribute("cy"))
        : Number(path?.getAttribute("d")?.split(" ")[2]) + 4
      return {
        centerX: Number(centerX),
        centerY,
        dayX: curvePoint.x,
        curveY: curvePoint.y,
        single: Boolean(circle),
        letterX: Number(marker.querySelector("text")?.getAttribute("x")),
      }
    }),
  )
  expect(coordinates.length).toBeGreaterThan(0)
  for (const point of coordinates) {
    expect(point.centerX).toBeCloseTo(point.dayX, 2)
    expect(point.centerY).toBeCloseTo(point.curveY, 2)
    if (point.single) expect(point.letterX).toBeCloseTo(point.dayX, 2)
  }
}

for (const width of [1440, 360]) {
  test(`回测与实盘复用曲线、临时比较与单位切换 ${width}px`, async ({ page }, testInfo) => {
    test.setTimeout(90000)
    await page.setViewportSize({ width, height: 1000 })
    await page.goto("/login")
    await page.getByLabel("用户名", { exact: true }).fill("admin")
    await page.getByLabel("密码", { exact: true }).fill("change-this-admin-password")
    await page.getByRole("button", { name: "登录", exact: true }).click()
    await expect(page).toHaveURL(/\/$/)
    const run = {
      id: "chart-v1",
      strategy_version_id: "v",
      created_at: "2026-10-21T02:00:00Z",
      status: "succeeded",
      progress: 100,
      config: { initial_cash: "100000", start_day: "2026-10-20", end_day: "2026-10-21" },
      benchmark: { symbol: "sh000300", name: "沪深300" },
      periods: [
        { trading_day: "2026-10-20", equity: "100000", benchmark_equity: "100000" },
        { trading_day: "2026-10-21", equity: "110000", benchmark_equity: "105000" },
      ],
      metrics: {},
      trades: [
        {
          trading_day: "2026-10-21",
          symbol: "000001",
          action: "sell",
          quantity: "100",
          price: "11",
          fee: "0",
        },
        {
          trading_day: "2026-10-20",
          symbol: "000001",
          action: "buy",
          quantity: "100",
          price: "10.12",
          fee: "0",
        },
        {
          trading_day: "2026-10-20",
          symbol: "000002",
          action: "buy",
          quantity: "200",
          price: "20",
          fee: "0",
        },
        {
          trading_day: "2026-10-20",
          symbol: "000001",
          action: "sell",
          quantity: "100",
          price: "10.5",
          fee: "0",
        },
      ],
      assumptions: { commission_rate: "0.0003", slippage_rate: "0.001" },
      snapshot_id: "snapshot",
      application_version: "fixture-v1",
    }
    const live = {
      id: "chart-live-v1",
      name: "图表测试",
      status: "active",
      strategy_version_id: "v",
      backtest_id: run.id,
      next_decision_at: "",
      portfolio: {
        cash: "1000.123",
        available_cash: "987.6789",
        reserved_cash: "12.4441",
        capital_pool: "100000",
        initial_equity: "100000",
        reserved_positions: {},
        positions: { "000001": "100", "000002": "200" },
        position_values: { "000001": "1012.50", "000002": null },
        trade_markers: [
          {
            at: "2026-10-19T16:10:00Z",
            symbol: "000001",
            action: "buy",
            quantity: "100",
            price: "10.125",
          },
          {
            at: "2026-10-20T02:00:00Z",
            symbol: "000002",
            action: "buy",
            quantity: "200",
            price: "20",
          },
          {
            at: "2026-10-20T03:00:00Z",
            symbol: "000001",
            action: "sell",
            quantity: "100",
            price: "10.5",
          },
        ],
        profit: "12.5",
        return_rate: "0.000125",
        missing_symbols: [],
        valuation_note: "按已发布日线收盘价估值。",
        curve: [
          { at: "2026-10-20T02:00:00Z", profit: "0", return_rate: "0" },
          { at: "2026-10-21T02:00:00Z", profit: "12.5", return_rate: "0.000125" },
        ],
      },
      operations: {
        items: [
          {
            id: "pending",
            instrument_id: "000001",
            action: "buy",
            quantity: "100",
            ratio: "0.333333333333333333",
            ratio_basis: "1000",
            reason: "仓位比例建议",
            status: "pending",
            version: 0,
          },
        ],
        total: 25,
        page: 1,
        page_size: 20,
      },
      notification_deliveries: [
        {
          id: "delivery-v1",
          status: "retry",
          channel: "ntfy",
          attempts: 1,
          updated_at: "2026-10-21T02:00:00Z",
          error: "通知服务暂时不可用，将自动重试",
          error_code: "ntfy_transport",
        },
      ],
    }
    await page.route("**/api/v1/backtests**", (route) =>
      route.fulfill({
        json: {
          data: new URL(route.request().url()).pathname.endsWith("/stock-performance")
            ? { items: [], total: 0, page: 1, page_size: 20 }
            : new URL(route.request().url()).pathname.endsWith("/backtests")
              ? [run]
              : run,
        },
      }),
    )
    let valuationFailed = false
    await page.route("**/api/v1/live-instances/chart-live-v1**", (route) => {
      const path = new URL(route.request().url()).pathname
      if (path.endsWith("/portfolio") && !valuationFailed) {
        valuationFailed = true
        return route.fulfill({ status: 503, json: { error: { message: "估值暂时不可用" } } })
      }
      return route.fulfill({
        json: {
          data: path.endsWith("/portfolio")
            ? live.portfolio
            : path.endsWith("/deliveries")
              ? { items: live.notification_deliveries, page: 1, page_size: 20, total: 1 }
              : live,
        },
      })
    })
    const longName = "这是一个超过二十字的回测名称用于验证截断展示与标题提示"
    let failure = true
    await page.route("**/api/v1/chart-comparisons/**", (route) => {
      const url = new URL(route.request().url())
      if (url.pathname.endsWith("/instruments"))
        return route.fulfill({ json: { data: [{ id: "000001", name: "平安银行" }] } })
      if (url.pathname.endsWith("/candidates"))
        return route.fulfill({
          json: {
            data: [
              { id: "other-chart-v1", name: "同期回测" },
              { id: "long-chart", name: longName },
              ...Array.from({ length: 23 }, (_, index) => ({
                id: `extra-${index}`,
                name: `比较对象${index}`,
              })),
            ],
          },
        })
      if (failure) {
        failure = false
        return route.fulfill({
          status: 409,
          json: { error: { code: "state_conflict", message: "比较标的缺少起点行情" } },
        })
      }
      const other = url.searchParams.get("backtest_id")
      return route.fulfill({
        json: {
          data: {
            id: other ? "backtest:other-chart-v1" : "instrument:000001",
            name: other ? "同期回测" : "平安银行",
            points: [
              { day: "2026-10-20", amount: "100000", return_rate: "0" },
              { day: "2026-10-21", amount: "108000", return_rate: ".08" },
            ],
          },
        },
      })
    })
    await page.goto("/backtests")
    await expect(page.getByRole("columnheader", { name: "创建时间" })).toBeVisible()
    await expect(page.getByRole("cell", { name: "2026/10/21 10:00:00" })).toBeVisible()
    await page.goto("/backtests/chart-v1")
    await expect(page.locator('[data-trade-marker="mixed"]')).toHaveCount(1)
    await expect(page.locator('[data-trade-marker="sell"]')).toHaveCount(1)
    await expectMarkersAligned(page)
    await page.locator('[data-trade-marker="mixed"]').focus()
    await expect(page.getByRole("tooltip")).toContainText("3 笔模拟成交")
    await expect(page.getByRole("tooltip")).toContainText("000002")
    await page.getByRole("tab", { name: "收益率（%）", exact: true }).click()
    await expect(page.locator("[data-trade-marker]")).toHaveCount(2)
    await expectMarkersAligned(page)
    await expect(page.getByRole("img", { name: /组合权益曲线/ })).toHaveAttribute(
      "aria-label",
      /单位为%/,
    )
    await page.getByRole("button", { name: "添加对比", exact: true }).click()
    await page.getByLabel("搜索对比对象").fill("平安银行")
    await page.getByRole("dialog").getByRole("button", { name: "搜索", exact: true }).click()
    await page.getByRole("button", { name: "平安银行 · 000001", exact: true }).click()
    await expect(page.getByRole("alert")).toContainText("缺少起点行情")
    await page.getByRole("button", { name: "平安银行 · 000001", exact: true }).click()
    await expect(page.getByRole("button", { name: "移除对比 平安银行", exact: true })).toBeVisible()
    await page.getByRole("button", { name: "添加对比", exact: true }).click()
    await page.getByRole("combobox", { name: "对比来源", exact: true }).click()
    await page.getByRole("option", { name: "相同配置的回测", exact: true }).click()
    await page.getByLabel("搜索对比对象").fill("")
    await page.getByRole("dialog").getByRole("button", { name: "搜索", exact: true }).click()
    await expect(page.getByTitle(longName, { exact: true })).toHaveText(
      Array.from(longName).slice(0, 20).join("") + "…",
    )
    await expect(page.locator('[data-slot="popover-content"] button[title]')).toHaveCount(20)
    await page.getByRole("button", { name: "同期回测", exact: true }).click()
    await expect(page.getByRole("button", { name: "移除对比 同期回测", exact: true })).toBeVisible()
    const unitBox = await page.getByRole("tablist", { name: "图表显示单位" }).boundingBox()
    const addBox = await page.getByRole("button", { name: "添加对比", exact: true }).boundingBox()
    const tagBox = await page
      .getByRole("button", { name: "移除对比 同期回测", exact: true })
      .locator("..")
      .boundingBox()
    expect(unitBox?.height).toBe(32)
    expect(addBox?.height).toBe(unitBox?.height)
    expect(tagBox?.height).toBe(unitBox?.height)

    await page.getByRole("tab", { name: "金额（元）", exact: true }).click()
    const paths = page.locator(".recharts-line-curve")
    await expect(paths).toHaveCount(3)
    for (const path of await paths.all())
      expect(await path.evaluate((element) => getComputedStyle(element).stroke)).not.toBe("none")
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
      width,
    )
    await page.screenshot({ path: testInfo.outputPath(`comparison-${width}.png`), fullPage: true })
    await page.reload()
    await expect(page.getByRole("button", { name: /^移除对比/ })).toHaveCount(0)
    run.periods = Array.from({ length: 181 }, (_, i) => ({
      trading_day: new Date(Date.UTC(2026, 9, 21 - 180 + i)).toISOString().slice(0, 10),
      equity: String(100000 + i),
      benchmark_equity: "100000",
    }))
    await page.reload()
    await expect(page.getByText("2026-07-21 至 2026-10-21", { exact: true })).toBeVisible()
    await expect(page.getByRole("button", { name: "1个月", exact: true })).toHaveCount(0)
    const slide = page.getByLabel("拖动两端选择范围，拖动中间移动窗口").locator("canvas")
    await slide.scrollIntoViewIfNeeded()
    const box = await slide.boundingBox()
    if (!box) throw new Error("缺少范围拖动条")
    const drag = async (from: number, to: number) => {
      await page.mouse.move(box.x + box.width * from, box.y + box.height / 2)
      await page.mouse.down()
      await page.mouse.move(box.x + box.width * to, box.y + box.height / 2, { steps: 10 })
      await page.mouse.up()
    }
    await slide.screenshot({ path: testInfo.outputPath(`zoom-${width}.png`) })
    await drag(0.75, 0.4)
    await expect(page.locator("[data-trade-marker]")).toHaveCount(0)
    await drag(0.4, 0.9)
    await expect(page.locator("[data-trade-marker]")).toHaveCount(2)
    await page.goto("/live/chart-live-v1")
    await expect(page.getByRole("alert")).toContainText("估值暂时不可用")
    await page.getByRole("button", { name: "重试估值", exact: true }).click()
    const valuation = page.getByRole("button", { name: "000001 预估总价值说明" })
    await expect(valuation).toHaveText("1012.50")
    await expect(page.getByRole("button", { name: "000002 预估总价值说明" })).toHaveText(
      "暂不可估值",
    )
    await valuation.hover()
    await expect(page.getByRole("tooltip")).toContainText("行情可能延迟")
    await page.mouse.move(0, 0)
    await page.getByRole("button", { name: /^查看完整说明/ }).click()
    await expect(page.getByRole("dialog")).toContainText("33.33%")
    await page.keyboard.press("Escape")
    await expect(page.locator("[data-trade-marker]")).toHaveCount(2)
    await expectMarkersAligned(page)
    await page.locator('[data-trade-marker="buy"]').focus()
    await expect(page.getByRole("tooltip")).toContainText("2026-10-20 买入 B，2 笔实际成交")
    await expect(page.getByRole("region", { name: "可用资金", exact: true })).toContainText(
      "987.68 元",
    )
    await expect(page.getByRole("region", { name: "锁定资金", exact: true })).toContainText(
      "12.44 元",
    )
    await expect(page.getByRole("cell", { name: /ntfy_transport/ })).toBeVisible()
    await page.getByRole("tab", { name: "收益率（%）", exact: true }).click()
    await expect(page.locator("[data-trade-marker]")).toHaveCount(2)
    await expectMarkersAligned(page)
    await expect(page.getByRole("img", { name: /累计收益曲线/ })).toHaveAttribute(
      "aria-label",
      /单位为%/,
    )
    await page.getByRole("button", { name: "添加对比", exact: true }).click()
    await expect(page.getByRole("combobox", { name: "对比来源", exact: true })).toHaveCount(0)
    await page.getByLabel("搜索对比对象").fill("平安银行")
    await page.getByRole("dialog").getByRole("button", { name: "搜索", exact: true }).click()
    await page.getByRole("button", { name: "平安银行 · 000001", exact: true }).click()
    await expect(page.getByRole("button", { name: "移除对比 平安银行", exact: true })).toBeVisible()
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
      width,
    )
    await page.screenshot({
      path: testInfo.outputPath(`live-comparison-${width}.png`),
      fullPage: true,
    })
  })
}
