import { expect, test } from "@playwright/test";

import { currentFyLabel, expectNoHorizontalScroll, signIn } from "./helpers";

test("P&L period switch updates the chart, statement and URL", async ({ page, isMobile }) => {
  await signIn(page, "/sales");
  await expect(page.getByRole("heading", { name: "Sales & profit" })).toBeVisible();

  const period = page.getByRole("group", { name: "Period" });
  await expect(period.getByRole("radio", { name: /Monthly/ })).toBeChecked();
  const statement = page.getByRole("region", { name: "Statement" });
  await expect(page.locator("figure svg.recharts-surface")).toBeVisible();

  // Rows in the statement: table on desktop, cards on phones (+1 card for the total).
  const rows = () => (isMobile ? statement.locator("ul > li") : statement.locator("tbody tr"));
  await expect(rows()).toHaveCount(isMobile ? 13 : 12);
  await expect(statement.getByText("Total", { exact: true }).filter({ visible: true })).toHaveCount(1);

  await period.getByText("Weekly", { exact: true }).click();
  await expect(page).toHaveURL(/period=weekly/);
  await expect(period.getByRole("radio", { name: /Weekly/ })).toBeChecked();
  await expect(rows()).toHaveCount(isMobile ? 13 : 12);
  await expect(page.getByText(/^\d{1,2}(–\d{1,2})? \w{3}/).first()).toBeVisible(); // week labels like "23–29 Nov"

  await period.getByText("Daily", { exact: true }).click();
  await expect(page).toHaveURL(/period=daily/);
  await expect(rows()).toHaveCount(isMobile ? 31 : 30);

  await period.getByText("Annual", { exact: true }).click();
  await expect(page).toHaveURL(/period=annual/);
  await expect(statement.getByText(currentFyLabel()).filter({ visible: true }).first()).toBeVisible();

  // The CSV export answers with a file for the selected period.
  const res = await page.request.get("/api/analytics/pl/export?period=annual&format=csv");
  expect(res.ok()).toBeTruthy();
  expect(await res.text()).toContain(currentFyLabel());

  await expectNoHorizontalScroll(page);
});
