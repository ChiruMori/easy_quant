import { expect, test } from "@playwright/test"

test("指数入口、ETF 只读列表与360px K线旅程", async ({ page }) => {
  await page.goto("/login")
  await page.getByLabel("用户名").fill("admin")
  await page.getByLabel("密码").fill("change-this-admin-password")
  await page.getByRole("button", { name: "登录", exact: true }).click()
  await expect(page).toHaveURL(/\/$/)
  await page.setViewportSize({ width: 360, height: 900 })
  await page.goto("/market")
  const search = page.getByLabel("搜索代码或名称")
  await search.fill("ping")
  await search.fill("平安")
  await page.getByRole("combobox", { name: "同步状态" }).click()
  await page.getByRole("option", { name: "未同步" }).click()
  await expect(page).toHaveURL(/market$/)
  await page.getByRole("button", { name: "搜索", exact: true }).click()
  await expect.poll(() => new URL(page.url()).searchParams.get("search")).toBe("平安")
  expect(new URL(page.url()).searchParams.get("status")).toBe("未同步")
  await page.getByRole("tab", { name: "指数" }).click()
  await expect(page.getByRole("link", { name: /科创综指/ })).toBeVisible()
  await expect(page.getByRole("checkbox")).toHaveCount(0)
  await page.getByRole("tab", { name: "ETF" }).click()
  await expect(page.getByRole("button", { name: "下一页" })).toHaveCount(0)
  await expect(page.getByRole("row")).toHaveCount(21)
  await page.getByRole("link", { name: /510300/ }).click()
  await expect(page.getByRole("heading", { name: /510300/ })).toBeVisible()
  await expect(page.getByRole("tablist", { name: "价格复权方式" })).toHaveCount(0)
  await expect(page.getByText("标记停牌")).toHaveCount(0)
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360)

  await page.goto("/admin/data?tab=etfs")
  await page.getByLabel("页码", { exact: true }).fill("2")
  await page.getByRole("button", { name: "跳转" }).click()
  await expect(page.getByText(/第 2 \/ .* 页/)).toBeVisible()
  await page.getByLabel("ETF代码或名称").fill("515000")
  await page.getByRole("button", { name: "搜索", exact: true }).click()
  await expect(page.getByRole("link", { name: /515000/ })).toBeVisible()
  await page.route("**/api/v1/market-data/instruments/515000", (route) =>
    route.fulfill({
      json: {
        data: {
          symbol: "515000",
          name: "科技ETF",
          price_coverage: { start: "2019-08-16", end: "2026-12-25", events: 1, issues: 0 },
        },
      },
    }),
  )
  await page.getByRole("link", { name: /515000/ }).click()
  await expect(page.getByRole("tab", { name: "前复权" })).toHaveAttribute("aria-selected", "true")
  await expect(page.getByText(/平台复权数据覆盖/)).toBeVisible()
})
