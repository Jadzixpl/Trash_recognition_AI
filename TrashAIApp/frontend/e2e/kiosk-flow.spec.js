// Test E2E całego przepływu: kiosk -> zapis feedbacku -> panel administratora.
import { expect, test } from "@playwright/test";

const API = "http://127.0.0.1:8000";

async function feedbackList(request) {
  const response = await request.get(`${API}/api/feedback`);
  expect(response.ok()).toBeTruthy();
  return response.json();
}

/** Otwiera kiosk w stanie "oczekiwania", a potem wpuszcza detekcje z backendu. */
async function openKioskAndDetect(page) {
  await page.route("**/api/camera/detections", (route) => route.fulfill({ json: { detections: [] } }));
  await page.goto("/");
  await expect(page.getByText("Oczekiwanie na odpad")).toBeVisible();
  await expect(page.getByAltText("Podgląd kamery")).toHaveCount(0);

  await page.unroute("**/api/camera/detections");
  await expect(page.getByText("Wykryte materiały")).toBeVisible();
  await expect(page.getByAltText("Podgląd kamery")).toBeVisible();
}

test("użytkownik potwierdza wynik, a admin widzi zdjęcie i statystyki", async ({ page, request }) => {
  const before = await feedbackList(request);

  // 1-2. kiosk: oczekiwanie -> wykrycie plastiku
  await openKioskAndDetect(page);
  await expect(page.locator(".detection-card")).toContainText("Plastik");
  await expect(page.locator(".detection-card")).toContainText("91.0%");

  // 3-4. potwierdzenie -> zdjęcie -> podziękowanie
  await page.getByRole("button", { name: "✓ Tak, poprawnie" }).click();
  await expect(page.getByText("Pozostaw odpad na miejscu")).toBeVisible();
  await expect(page.getByText("Dziękujemy!")).toBeVisible();
  await expect(page.getByText("Dziękujemy!")).toBeHidden({ timeout: 5_000 });

  // zapis w backendzie
  const after = await feedbackList(request);
  expect(after.length).toBe(before.length + 1);
  const newest = after.find((item) => !before.some((old) => old.id === item.id));
  expect(newest).toMatchObject({ type: "confirmed", metadata: { selected_class: "plastic" } });

  // 5. logowanie do panelu admina skrótem klawiszowym
  await page.keyboard.press("Control+Shift+KeyQ");
  await page.getByPlaceholder("Hasło").fill("zle-haslo");
  await page.getByRole("button", { name: "Zaloguj" }).click();
  await expect(page.getByText("Nieprawidłowe hasło.")).toBeVisible();
  await page.getByPlaceholder("Hasło").fill("admin123");
  await page.getByPlaceholder("Hasło").press("Enter");
  await expect(page).toHaveURL(/\/admin$/);

  // feedback w panelu
  await page.getByRole("button", { name: /Feedback/ }).click();
  const photo = page.getByAltText(newest.id);
  await expect(photo).toBeVisible();
  await expect.poll(() => photo.evaluate((img) => img.naturalWidth)).toBeGreaterThan(0);
  await page.getByRole("button", { name: "Potwierdzone" }).first().click();
  await expect(photo).toBeVisible();
  await page.getByRole("button", { name: "Poprawione" }).first().click();
  await expect(photo).toBeHidden();

  // 6. statystyki zawierają plastik
  await page.getByRole("button", { name: "← Powrót" }).click();
  await page.getByRole("button", { name: /Statystyki/ }).click();
  await expect(page.getByText("Pobieranie statystyk...")).toBeHidden();
  await expect(page.locator(".recharts-wrapper")).toBeVisible();
  await expect(page.locator(".recharts-wrapper")).toContainText("Plastik");
  await expect(page.locator(".recharts-bar-rectangle path").first()).toBeVisible();
});

test("użytkownik poprawia klasyfikację na metal", async ({ page, request }) => {
  const before = await feedbackList(request);
  await openKioskAndDetect(page);

  await page.getByRole("button", { name: "✏️ Popraw klasyfikację" }).click();
  await expect(page.getByText("Wybierz właściwą frakcję")).toBeVisible();
  await page.getByRole("button", { name: "Metal" }).click();
  await expect(page.getByText("Dziękujemy!")).toBeVisible();

  const after = await feedbackList(request);
  const newest = after.find((item) => !before.some((old) => old.id === item.id));
  expect(newest).toMatchObject({ type: "corrected", metadata: { selected_class: "metal" } });
});

test("użytkownik nie jest pewien - zdjęcie trafia do 'Niepewne'", async ({ page, request }) => {
  const before = await feedbackList(request);
  await openKioskAndDetect(page);

  await page.getByRole("button", { name: "Nie jestem pewien" }).click();
  await expect(page.getByText("Dziękujemy!")).toBeVisible();
  // po podziękowaniu kiosk wraca do pytania o wynik
  await expect(page.getByText("Czy wynik jest poprawny?")).toBeVisible({ timeout: 5_000 });

  const after = await feedbackList(request);
  const newest = after.find((item) => !before.some((old) => old.id === item.id));
  expect(newest?.type).toBe("unsure");
});
