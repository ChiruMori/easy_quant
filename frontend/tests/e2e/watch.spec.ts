import { expect, test } from "@playwright/test"

test("窄屏指标观测搜索、详情和管理测试门禁", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 850 })
  await page.goto("/login")
  await page.getByLabel("用户名").fill("admin")
  await page.getByLabel("密码").fill("change-this-admin-password")
  await page.getByRole("button", { name: "登录", exact: true }).click()
  await expect(page).toHaveURL(/\/$/)
  await page.goto("/watches")
  await page.getByPlaceholder("搜索名称、描述或标签").fill("超卖")
  await page.getByRole("link", { name: "超卖" }).click()
  await expect(page.getByText("等待首次执行")).toBeVisible()
  await expect
    .poll(() => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
    .toBeTruthy()
  await page.goto("/admin/watches")
  await page.getByRole("button", { name: "新建观测" }).click()
  await page.getByLabel("观测名称").fill("示例观测")
  await expect(page.getByRole("button", { name: "保存", exact: true })).toBeDisabled()
  await page.getByRole("button", { name: "快速测试" }).click()
  await expect(page.getByText(/缺少该股数据/).first()).toBeVisible()
})
