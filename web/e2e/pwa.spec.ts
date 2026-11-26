import { expect, test } from "@playwright/test";

import { signIn } from "./helpers";

test("installable PWA: manifest, service worker, and offline fallback", async ({ page, context }) => {
  await signIn(page, "/calculator");

  const manifest = await (await page.request.get("/manifest.webmanifest")).json();
  expect(manifest).toMatchObject({ name: "Retail-FY", display: "standalone", start_url: "/dashboard" });
  expect(manifest.icons.map((i: { sizes: string }) => i.sizes)).toEqual(expect.arrayContaining(["192x192", "512x512"]));

  // Service worker active and controlling the page.
  await page.evaluate(() => navigator.serviceWorker.ready);
  await page.reload();
  await expect.poll(() => page.evaluate(() => !!navigator.serviceWorker.controller)).toBe(true);
  await page.reload(); // now the calculator page itself is in the cache
  await expect(page.getByRole("heading", { name: "GST calculator" })).toBeVisible();

  await context.setOffline(true);

  // A visited page still opens, and its maths works without the network.
  await page.reload();
  await expect(page.getByRole("heading", { name: "GST calculator" })).toBeVisible();
  await page.getByLabel("Price per unit (₹)").fill("100");
  await expect(page.locator("#result")).toContainText("₹118.00");

  // A page never visited falls back to the offline screen.
  await page.goto("/rates");
  await expect(page.getByRole("heading", { name: "You're offline" })).toBeVisible();

  // Money data is never served from cache.
  const apiOffline = await page.evaluate(() => fetch("/api/dashboard").then(() => "ok", () => "failed"));
  expect(apiOffline).toBe("failed");

  await context.setOffline(false);
});
