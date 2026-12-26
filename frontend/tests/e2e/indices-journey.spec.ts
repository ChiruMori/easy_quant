import { expect, test } from "@playwright/test"

test("指数入口、ETF 只读列表与360px K线旅程", async ({ page }) => {
  await page.goto("/login")
  await page.getByLabel("用户名").fill("admin")
  await page.getByLabel("密码").fill("change-this-admin-password")
  await page.getByRole("button", { name: "登录", exact: true }).click()
  await expect(page).toHaveURL(/\/$/)
  await page.setViewportSize({ width: 360, height: 900 })
  await page.goto("/market")
  await page.getByRole("tab", { name: "指数" }).click()
  await expect(page.getByRole("link", { name: /科创综指/ })).toBeVisible()
  await expect(page.getByRole("checkbox")).toHaveCount(0)
  await page.getByRole("tab", { name: "ETF" }).click()
  await page.getByRole("link", { name: /510300/ }).click()
  await expect(page.getByRole("heading", { name: /510300/ })).toBeVisible()
  await expect(page.getByText("标记停牌")).toHaveCount(0)
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360)
})
