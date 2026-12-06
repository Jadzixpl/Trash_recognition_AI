// Testy dymne całego stosu: frontend (Vite) + backend (FastAPI) w przeglądarce.
import { expect, test } from "@playwright/test";

const API = "http://127.0.0.1:8000";

test("backend odpowiada", async ({ request }) => {
  const health = await request.get(`${API}/api/health`);
  expect(health.ok()).toBeTruthy();
  expect(await health.json()).toMatchObject({ status: "ok" });
});

test("kiosk się ładuje bez błędów w konsoli", async ({ page }) => {
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("console", (msg) => msg.type() === "error" && errors.push(msg.text()));

  await page.goto("/");
  await expect(page.getByRole("heading", { name: "WasteVisionAI", level: 1 })).toBeVisible();
  await expect(page.locator(".clock")).toHaveText(/\d{2}:\d{2}:\d{2}/);
  // kiosk zaczyna odpytywać backend i przechodzi w tryb aktywny
  await expect(page.getByText("Wykryte materiały")).toBeVisible();
  expect(errors).toEqual([]);
});

test("panel administratora się ładuje", async ({ page }) => {
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));

  await page.goto("/admin");
  await expect(page.getByRole("heading", { name: "Panel administratora", level: 1 })).toBeVisible();
  await expect(page.getByText("YOLO11s")).toBeVisible();
  await expect(page.getByText("online")).toBeVisible();
  expect(errors).toEqual([]);
});
