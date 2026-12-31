import { expect, type Page, test } from "@playwright/test"

async function login(page: Page) {
  await page.goto("/login")
  await page.getByLabel("用户名").fill("admin")
  await page.getByLabel("密码").fill("change-this-admin-password")
  await page.getByRole("button", { name: "登录", exact: true }).click()
  await expect(page).toHaveURL(/\/$/)
}

test("窄视口分页控件不重叠且可跳页", async ({ page }) => {
  await page.setViewportSize({ width: 740, height: 900 })
  await login(page)
  await page.route("**/api/v1/admin/market-data/coverage?**", (route) =>
    route.fulfill({
      json: {
        data: {
          instrument_count: 6001,
          total: 6001,
          page: Number(new URL(route.request().url()).searchParams.get("page") ?? "1"),
          page_size: 50,
          next_cursor: "000001",
          previous_cursor: "000001",
          items: [
            {
              symbol: "000001",
              name: "平安银行",
              exchange: "深圳证券交易所",
              first_trading_day: null,
              last_trading_day: null,
              record_count: 0,
              sync_status: "未同步",
              freshness_status: "not_updated",
              updated: false,
              stale: false,
              previous_trading_day: "2026-09-29",
              recommended_end_day: "2026-09-30",
            },
          ],
        },
      },
    }),
  )
  await page.goto("/admin/data?tab=stocks")
  const controls = [
    page.getByRole("button", { name: "上一页" }),
    page.getByRole("button", { name: "下一页" }),
    page.getByLabel("页码"),
    page.getByRole("button", { name: "跳转" }),
  ]
  await expect(controls[3]).toBeVisible()
  const boxes = await Promise.all(controls.map((control) => control.boundingBox()))
  for (const box of boxes) {
    expect(box).not.toBeNull()
    expect(box!.x).toBeGreaterThanOrEqual(0)
    expect(box!.x + box!.width).toBeLessThanOrEqual(740)
  }
  for (let index = 1; index < boxes.length; index += 1) {
    expect(
      boxes[index]!.x >= boxes[index - 1]!.x + boxes[index - 1]!.width ||
        boxes[index]!.y >= boxes[index - 1]!.y + boxes[index - 1]!.height,
    ).toBe(true)
  }
  await controls[2].fill("120")
  await controls[3].click()
  await expect(page.getByText(/第 120 \/ 121 页/)).toBeVisible()
})

test("股票详情可切换日周月 K 线", async ({ page }) => {
  await login(page)
  await page.goto("/admin/data/import")
  await page.getByLabel("选择 CSV 文件").setInputFiles({
    name: "bars.csv",
    mimeType: "text/csv",
    buffer: Buffer.from(
      "symbol,trading_day,open,high,low,close,volume\n" +
        "000001,2026-09-28,10,11,9,10.5,1000\n" +
        "000001,2026-09-29,10.5,12,10,11,1200",
    ),
  })
  await expect(page.getByText(/预检通过/)).toBeVisible()
  await page.getByRole("button", { name: "确认导入" }).click()
  await expect(page.getByText(/已导入/)).toBeVisible()
  await page.goto("/admin/data/instruments/000001")
  await expect(page.getByText(/分红或份额变动缺少实施公告/)).toBeVisible()
  // CSV 未声明复权口径时只浏览原价；不把未知口径默认为可研究的前复权。
  await page.getByRole("tab", { name: "不复权", exact: true }).click()
  await expect(page.getByRole("img", { name: "可缩放和拖动的 K 线图" })).toBeVisible()
  for (const period of ["周 K", "月 K", "日 K"]) {
    await page.getByRole("radio", { name: period }).click()
    await expect(page.getByRole("radio", { name: period })).toHaveAttribute("data-state", "on")
  }
  await page.getByLabel("状态依据").fill("交易所停牌公告")
  await page.getByRole("button", { name: "标记停牌" }).click()
  await expect(page.getByText("已停牌")).toBeVisible()
  await page.goto("/admin/data?tab=stocks")
  await page.getByLabel("名称或代码").fill("000001")
  await page.getByRole("button", { name: "搜索" }).click()
  await expect(page.getByRole("table").getByText("已停牌")).toBeVisible()
  const row = page.getByRole("row").filter({ hasText: "000001" })
  await expect(row.getByText("数据落后")).toHaveCount(0)
  await expect(row.getByText("已过时")).toHaveCount(0)
  await expect(row.getByText("来源尚未发布新数据")).toHaveCount(0)
  await expect(page.getByRole("button", { name: /更新至/ })).toHaveCount(0)
})

test("批量刷新停复牌状态后更新覆盖，无需拉取日线", async ({ page }) => {
  await login(page)
  let refreshed = false
  await page.route("**/api/v1/admin/market-data/coverage?**", (route) =>
    route.fulfill({
      json: {
        data: {
          instrument_count: 1,
          total: 1,
          page: 1,
          page_size: 50,
          recommended_end_day: "2026-10-14",
          items: [
            {
              symbol: "600293",
              name: "三峡新材",
              exchange: "上海证券交易所",
              status: refreshed ? "suspended" : "active",
              first_trading_day: "2000-09-19",
              last_trading_day: "2026-09-28",
              record_count: 6000,
              sync_status: refreshed ? "已停牌" : "数据落后",
              stale: !refreshed,
              recommended_end_day: "2026-10-14",
            },
          ],
        },
      },
    }),
  )
  await page.route("**/api/v1/admin/market-data/acquisitions", async (route) => {
    expect(route.request().postDataJSON()).toMatchObject({
      dataset_key: "trading-status",
      end_day: "2026-10-14",
    })
    await route.fulfill({
      json: { data: { id: "suspension", dataset_key: "trading-status", status: "queued" } },
    })
  })
  await page.route("**/api/v1/admin/market-data/acquisitions/suspension", async (route) => {
    refreshed = true
    await route.fulfill({
      json: {
        data: {
          id: "suspension",
          dataset_key: "trading-status",
          status: "succeeded",
          record_count: 1,
          message: "已确认 1 只股票整日停牌",
        },
      },
    })
  })
  await page.goto("/admin/data?tab=stocks")
  await expect(page.getByRole("button", { name: "更新至 2026-10-14" })).toBeVisible()
  await page.getByRole("button", { name: "数据维护" }).click()
  await page.getByRole("menuitem", { name: "刷新停复牌状态" }).click()
  expect(refreshed).toBe(false)
  await page.getByRole("button", { name: "确认刷新停复牌状态" }).click()
  await expect(page.getByText(/已确认 1 只股票整日停牌/)).toBeVisible()
  await expect(page.getByRole("table").getByText("已停牌")).toBeVisible()
  await expect(page.getByRole("button", { name: /更新至/ })).toHaveCount(0)
})

test("板块窄屏支持排序、指标切换和证券跳转", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 800 })
  await login(page)
  await page.route("**/market-data/boards/BK1130", (route) =>
    route.fulfill({
      json: {
        data: {
          name: "时空大数据",
          kind: "概念",
          members: [1, 2].map((i) => ({
            symbol: "00000" + i,
            name: "样本" + i,
            industry: "软件",
            updated: "2026-12-24",
            day: "2026-12-23",
            metrics: {
              "1": i * 5,
              "5": 3.39,
              "10": 2.37,
              "20": 2.03,
              "30": 0.62,
              CS: 0.8,
              SM: 1.38,
              ML: 1.11,
              bias: 2.2,
            },
          })),
        },
      },
    }),
  )
  await page.goto("/boards/BK1130")
  await expect(page.locator("tbody tr").first()).toContainText("样本2")
  const firstDay = page.getByRole("button", { name: "1日", exact: true })
  await expect(firstDay.locator("..")).toHaveAttribute("aria-sort", "descending")
  const colors = await page
    .locator("tbody tr td:nth-child(3)")
    .evaluateAll((cells) => cells.map((cell) => getComputedStyle(cell).backgroundColor))
  expect(colors[0]).not.toEqual(colors[1])
  await firstDay.click()
  await expect(firstDay.locator("..")).toHaveAttribute("aria-sort", "ascending")
  await expect(page.locator("tbody tr").first()).toContainText("样本1")
  await page.getByText("选择指标列", { exact: false }).click()
  await expect(page.getByText("统计口径")).toBeVisible()
  await expect(page.locator("pre")).toBeVisible()
  await expect(page.locator("pre")).toHaveText('stocks = context.board_members("BK1130")')
  await page.getByRole("button", { name: "VCS计算规则" }).hover()
  await expect(page.getByRole("tooltip")).toContainText("5 日均量")
  await page.getByRole("checkbox", { name: "VCS" }).check()
  await expect(page.getByRole("button", { name: "VCS", exact: true })).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360)
  await page.getByText("样本1", { exact: false }).click()
  await expect(page).toHaveURL(/instruments\/000001/)
})

test("申万列表展示十个标签并由余数进入个股", async ({ page }) => {
  await login(page)
  await page.route("**/market-data/instruments/000001", (route) =>
    route.fulfill({
      json: {
        data: { symbol: "000001", name: "样本", exchange: "深圳证券交易所", status: "active" },
      },
    }),
  )
  await page.route("**/market-data/industries**", (route) =>
    route.fulfill({
      json: {
        data: {
          "000001": {
            name: "农业",
            second: "种植业",
            secondCode: "110100",
            thirdCode: "110101",
            third: "种子",
            code: "801010",
            security: "样本",
            extra: 2,
            tags: Array.from({ length: 10 }, (_, i) => ({
              name: "板块" + i,
              code: "BK" + i,
              kind: "概念",
            })),
          },
        },
      },
    }),
  )
  await page.setViewportSize({ width: 360, height: 800 })
  await page.goto("/market?industry=801010")
  await expect(page.getByText("种植业")).toBeVisible()
  await expect(page.getByText("种子")).toBeVisible()
  await expect(page.getByText(/结果可能存在偏差/)).toBeVisible()
  await expect(page.getByRole("link", { name: "农业", exact: true })).toHaveCount(0)
  await page.getByRole("link", { name: "种植业", exact: true }).click()
  await expect(page.getByRole("heading", { name: "种植业 · 成分证券" })).toBeVisible()
  await page.getByRole("link", { name: "种子", exact: true }).click()
  await expect(page.getByRole("heading", { name: "种子 · 成分证券" })).toBeVisible()
  await expect(page.getByRole("link", { name: "种子", exact: true })).toHaveCount(0)
  await page.getByRole("link", { name: "农业", exact: true }).click()
  await expect(page.locator('tbody a[href^="/boards/"]')).toHaveCount(10)
  await expect(page.getByRole("link", { name: "板块0" })).toHaveAttribute("href", "/boards/BK0")
  await page.getByText("+2", { exact: true }).click()
  await expect(page).toHaveURL(/instruments\/000001/)
  const levels = page.getByRole("list", { name: "申万行业" })
  await expect(levels.getByRole("link")).toHaveCount(3)
  const tag = levels.getByText("种子", { exact: true })
  const before = await tag.evaluate((e) => getComputedStyle(e).backgroundColor)
  await tag.hover()
  await expect.poll(() => tag.evaluate((e) => getComputedStyle(e).backgroundColor)).not.toBe(before)
  await expect(tag).toHaveClass(/hover:bg-sky-200/)
  await tag.click()
  await expect(page).toHaveURL(/industry=110101/)
})

for (const section of ["boards", "watches"]) {
  test(section + " 分页保留全量排序", async ({ page }) => {
    await page.setViewportSize({ width: 360, height: 800 })
    await login(page)
    await page.route("**/market-data/" + section + "/test", (route) =>
      route.fulfill({
        json: {
          data: {
            name: "分页验证",
            kind: "概念",
            members: Array.from({ length: 201 }, (_, i) => ({
              symbol: String(600000 + i),
              name: "样本" + i,
              industry: "软件",
              updated: "2026-12-24",
              day: "2026-12-23",
              metrics: { "1": i },
            })),
          },
        },
      }),
    )
    await page.goto("/" + section + "/test")
    const rows = page.locator("tbody tr")
    await expect(rows).toHaveCount(100)
    await page.getByRole("button", { name: "1日", exact: true }).click()
    await page.getByRole("button", { name: "下一页" }).click()
    await expect(page.getByText("第 2 / 3 页，共 201 条")).toBeVisible()
    await expect(rows.first()).toContainText("样本100")
    await expect(rows.last()).toContainText("样本199")
    await page.getByLabel("页码", { exact: true }).fill("3")
    await page.getByRole("button", { name: "跳转", exact: true }).click()
    await expect(rows).toHaveCount(1)
    await expect(rows.first()).toContainText("样本200")
    await page.getByRole("button", { name: "上一页" }).click()
    await expect(rows.first()).toContainText("样本100")
  })
}

test("窄屏导入 SKILL", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 800 })
  await login(page)
  await page.getByText("导入 SKILL").click()
  const dialog = page.getByRole("dialog")
  await expect(dialog.getByText("复制提示词")).toBeVisible()
  expect(await dialog.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true)
  const download = page.waitForEvent("download")
  await dialog.getByText("下载 SKILL").click()
  expect((await download).suggestedFilename()).toBe("strategy-write.zip")
})
test("特殊复权核验支持按股票检索并保存公告依据", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 800 })
  await login(page)
  let verified = false
  await page.route("**/admin/market-data/price-reviews", (route) => {
    if (route.request().method() === "POST") {
      expect(route.request().postDataJSON()).toMatchObject({
        method: "unchanged",
        symbol: "002086",
        notice_date: "2023-12-29",
        revision: "v1",
      })
      verified = true
      return route.fulfill({ json: { data: { saved: true } } })
    }
    return route.fulfill({
      json: {
        data: [
          {
            symbol: "002086",
            name: "东方海洋",
            revision: "v1",
            issue: { ex_date: "2023-12-29", reason: "特殊事件" },
            previous_day: "2023-12-27",
            previous_close: "2.87",
            status: verified ? "verified" : "pending",
            history: [],
          },
        ],
      },
    })
  })
  await page.goto("/admin/data/price-reviews")
  await page.getByLabel("搜索事件").fill("002086")
  await page.getByRole("button", { name: "核验", exact: true }).click()
  await page.getByLabel("不调整价格").check()
  await page.getByLabel("公告日期").fill("2023-12-29")
  await page.getByLabel("公告标题").fill("测试公告编号")
  await page.getByText("确认保存").click()
  const status = page.getByRole("combobox", { name: "核验状态" })
  await expect(status).toHaveText("待处理 0")
  await status.click()
  await page.getByRole("option", { name: "已核验 1" }).click()
  await expect(page.getByText("查看与更正")).toBeVisible()
  await status.click()
  await page.getByRole("option", { name: "全部 1" }).click()
  await expect(status).toHaveText("全部 1")
  await expect(page.getByLabel("搜索事件")).toHaveValue("002086")
})
