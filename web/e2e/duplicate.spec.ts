import { expect, test } from "@playwright/test";

import { signIn } from "./helpers";

test("re-entering a saved bill asks first, and Save anyway saves it", async ({ page }) => {
  await signIn(page, "/invoices/new?kind=purchase");

  // A supplier bill that's already in the demo data.
  const list = await (await page.request.get("/api/invoices?kind=purchase&page_size=1")).json();
  const saved = list.items[0];

  await page.getByLabel("Invoice / bill no.").fill(saved.invoice_number.toLowerCase()); // typed differently
  await page.getByLabel("Date").fill(saved.date);
  await page.getByLabel("Supplier", { exact: true }).fill(saved.party_name);
  await page.getByRole("combobox", { name: "Item 1" }).fill("Sugar 1 kg");
  await page.getByLabel("Rate (₹)").first().fill("40");
  await page.getByRole("button", { name: "Save invoice" }).click();

  const notice = page.getByRole("alert").filter({ hasText: "Looks like this bill is already saved" });
  await expect(notice).toBeVisible();
  await expect(notice).toContainText(saved.invoice_number);
  await expect(notice.getByRole("link", { name: "Open the saved bill" })).toHaveAttribute("href", `/invoices/${saved.id}`);
  await expect(page).toHaveURL(/\/invoices\/new/); // nothing saved yet

  await notice.getByRole("button", { name: "Save anyway" }).click();
  await expect(page).toHaveURL(/\/invoices\/[0-9a-f-]{36}\?saved=1$/);
  expect(page.url()).not.toContain(saved.id);
  await expect(page.getByText("Saved.")).toBeVisible();
});
