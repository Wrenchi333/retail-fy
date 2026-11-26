import { expect, test } from "@playwright/test";

import { expectNoHorizontalScroll, signIn } from "./helpers";

test("upload → review → save creates an invoice linked to the original", async ({ page }, info) => {
  const billNo = `E2E-${info.project.name}-${Date.now()}`;
  await signIn(page, "/scan");
  await expect(page.getByRole("heading", { name: "Scan invoices" })).toBeVisible();

  // Upload through the real file input (AI is off in e2e, so the review form starts blank).
  const csv = `Pune Wholesale Mart\nBill,${billNo}\nItem,Qty,Rate,GST\nSugar 1 kg,20,40.00,5%\nTotal,,,840.00\n`;
  await page.getByLabel("Choose invoice files").setInputFiles({ name: "bill.csv", mimeType: "text/csv", buffer: Buffer.from(csv) });

  const card = page.getByRole("listitem").filter({ hasText: "bill.csv" }).first();
  await expect(card.getByText("Ready to review")).toBeVisible();
  await card.getByRole("link", { name: "Review" }).click();

  await expect(page).toHaveURL(/\/scan\/[0-9a-f-]{36}$/);
  await expect(page.getByRole("heading", { name: "Check and save" })).toBeVisible();
  await expect(page.getByText("AI reading is not set up")).toBeVisible();

  // Fill the review form from the bill.
  await page.getByRole("radio", { name: "Purchase" }).check({ force: true });
  await page.getByLabel("Invoice / bill no.").fill(billNo);
  await page.getByLabel("Supplier", { exact: true }).fill("Pune Wholesale Mart");
  await page.getByRole("combobox", { name: "Item 1" }).fill("Sugar 1 kg");
  await page.getByLabel("HSN", { exact: true }).first().fill("1701");
  await page.getByLabel("Qty", { exact: true }).first().fill("20");
  await page.getByLabel("Rate (₹)").first().fill("40");
  await page.getByLabel("GST", { exact: true }).first().selectOption("5");
  await page.getByLabel("Total printed on the bill (optional)").fill("840");
  await expect(page.locator("#tot-heading").locator("..")).toContainText("₹840.00");
  await expectNoHorizontalScroll(page);

  await page.getByRole("button", { name: "Save invoice" }).click();

  // Saved: the invoice page shows it came from a scan, with a link to the stored file.
  await expect(page).toHaveURL(/\/invoices\/[0-9a-f-]{36}\?saved=1$/);
  await expect(page.getByText("Saved.")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Pune Wholesale Mart" })).toBeVisible();
  await expect(page.getByText("Scanned bill")).toBeVisible();
  const original = page.getByRole("link", { name: "View original" });
  const res = await page.request.get((await original.getAttribute("href"))!);
  expect(res.ok()).toBeTruthy();
  expect(await res.text()).toContain(billNo);

  // The scan no longer waits for review.
  const pending = await page.request.get("/api/jobs?pending=true");
  expect(await pending.json()).toEqual([]);
});
