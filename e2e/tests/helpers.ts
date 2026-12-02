import { test as base, expect, type APIRequestContext, type Page } from "@playwright/test";
import { createPrivateKey, sign } from "node:crypto";
import { readFileSync } from "node:fs";

/**
 * Shared fixtures for the end-to-end suite.
 *
 * The credentials below are the ones docker-compose gives a local stack, and
 * they exist nowhere else. The suite is meant to run against a throwaway
 * instance: it creates and deletes real records.
 */

/**
 * The suite's `test`, with the interface pinned to English.
 *
 * The app serves the instance's `default_lang` (French out of the box) until the
 * viewer picks a language, which is stored under `trt_lang`. Every selector here
 * names an English label, so the suite makes that choice explicitly, before the
 * first navigation, rather than depending on a server setting an administrator is
 * free to change. `page.locale` in the config only affects date and number
 * formatting, never the interface language.
 */
export const test = base.extend({
  page: async ({ page }, use) => {
    await page.addInitScript(() => window.localStorage.setItem("trt_lang", "en"));
    await use(page);
  },
});

export { expect };
export const BREAKGLASS = {
  email: process.env.E2E_ADMIN_EMAIL || "admin@local",
  password: process.env.E2E_ADMIN_PASSWORD || "changeme-admin",
};

/** Sign in through the real form and wait until the app shell is on screen. */
export async function signIn(page: Page, who = BREAKGLASS) {
  await page.goto("/");
  await page.getByLabel("Email").fill(who.email);
  await page.getByLabel("Password").fill(who.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  // The left navigation only exists once a session is established, so its
  // appearance is the honest signal that the login worked.
  await expect(page.getByRole("link", { name: "Dashboard" })).toBeVisible();
  await dismissWelcome(page);
}

/**
 * Close the getting-started dialog if it is up.
 *
 * It is shown once per user per browser, gated by a localStorage key, and every
 * Playwright test starts from a clean profile - so it is up every single time.
 * Its overlay swallows clicks, which is exactly the kind of failure that reads
 * as "the button is broken" while nothing is broken at all. Dismissing it is
 * also what a real user does on their first visit.
 */
export async function dismissWelcome(page: Page) {
  const later = page.getByRole("button", { name: "Later" });
  if (await later.isVisible({ timeout: 2_000 }).catch(() => false)) {
    await later.click();
    await expect(later).toBeHidden();
  }
}

/** A name nothing else will collide with, so a leftover from a failed run is obvious. */
export function uniqueName(prefix: string): string {
  return `${prefix}-e2e-${Date.now().toString(36)}`;
}

/**
 * Open a tribe the suite created by installing its licence (docs/39): without
 * one, a tribe is a name only and nothing can go into it.
 *
 * The licence is signed with a throwaway key the CI job generates for the run
 * (E2E_LICENCE_KEY, a PEM file); the image under test accepts it because the
 * same job baked its public half in (Dockerfile, LICENCE_TEST_PUBLIC_KEY). No real
 * image carries that key. Locally, see e2e/README.md.
 */
export async function licenseTribe(api: APIRequestContext, tribe: string) {
  const path = process.env.E2E_LICENCE_KEY;
  if (!path) throw new Error("E2E_LICENCE_KEY is not set: see e2e/README.md");
  const body = Buffer.from(JSON.stringify({
    id: `L-E2E-${tribe}`, customer: "E2E", tribe,
    issued: new Date().toISOString().slice(0, 10), expires: null, grace_days: 30,
  }));
  const sig = sign(null, body, createPrivateKey(readFileSync(path)));
  const token = `TFU2.${body.toString("base64url")}.${sig.toString("base64url")}`;
  const r = await api.put("/api/admin/licence", { data: { token } });
  expect(r.ok(), await r.text()).toBeTruthy();
}

/** Forget the licence of a tribe the suite deleted. */
export async function unlicenseTribe(api: APIRequestContext, tribe: string) {
  await api.delete(`/api/admin/licence?tribe=${encodeURIComponent(tribe)}`);
}
