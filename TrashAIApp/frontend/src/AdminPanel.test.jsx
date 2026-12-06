import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import AdminPanel from "./AdminPanel";
import { callsTo, deferred, jsonResponse, mockApi } from "./test/mockApi";

const ADMIN = { success: true, system: "WasteVisionAI", model: "YOLO11s", status: "online" };
const today = new Date();
const YEAR = String(today.getFullYear());
const MONTH = String(today.getMonth() + 1).padStart(2, "0");

const STATS = [
  { name: "Plastik", amount: 3, color: "#facc15" },
  { name: "Szkło", amount: 1, color: "#4ade80" },
  { name: "Bio", color: "#8B4513" },
];

const FEEDBACK = [
  { id: "a", type: "confirmed", image_url: "/api/static/feedback/confirmed/images/a.jpg",
    metadata: { selected_class: "plastic", timestamp: "20260906_144113" } },
  { id: "b", type: "corrected", image_url: "/api/static/feedback/corrected/images/b.jpg",
    metadata: { selected_class: "glass", timestamp: "20260905_101010" } },
  { id: "c", type: "unsure", image_url: "/api/static/feedback/unsure/c.jpg",
    metadata: { selected_class: "Nieznana (Unsure)", timestamp: "20260101" } },
];

let api;

function setupApi(overrides = {}) {
  api = mockApi({
    "GET /api/admin": ADMIN,
    "GET /api/stats": STATS,
    "GET /api/feedback": FEEDBACK,
    "DELETE /api/feedback": { success: true },
    "GET /api/settings/power": { sleep_time: "22:30", wake_time: "07:15" },
    "POST /api/settings/power": jsonResponse({ success: true }),
    "GET /api/models/local": { models: ["best.pt", "nowy.pt"], active: "best.pt" },
    "GET /api/models/usb": { success: true, models: [{ filename: "usb.pt", path: "E:\\usb.pt" }] },
    "POST /api/models/import": { success: true, message: "Zaimportowano usb.pt" },
    "POST /api/models/active": { success: true, message: "Model zmieniony" },
    "POST /api/models/upload": { success: true, message: "Model zapisany" },
    "POST /api/feedback/export/usb": { success: true, message: "Zapisano na E:\\" },
    "GET /api/feedback/download": jsonResponse({}, { headers: { "Content-Disposition": 'attachment; filename="waste_dataset_1.zip"' } }),
    ...overrides,
  });
  return api;
}

async function renderAdmin() {
  const view = render(
    <MemoryRouter initialEntries={["/admin"]}>
      <Routes>
        <Route path="/" element={<div>STRONA KIOSKU</div>} />
        <Route path="/admin" element={<AdminPanel />} />
      </Routes>
    </MemoryRouter>
  );
  await screen.findByText("Statystyki");
  return view;
}

async function openView(label) {
  await renderAdmin();
  fireEvent.click(screen.getByText(label));
}

beforeEach(() => {
  vi.spyOn(console, "error").mockImplementation(() => {});
  setupApi();
});

describe("dashboard", () => {
  it("pokazuje ładowanie, a potem dane systemu", async () => {
    render(
      <MemoryRouter initialEntries={["/admin"]}>
        <AdminPanel />
      </MemoryRouter>
    );
    expect(screen.getByText("Ładowanie danych poczatkowych...")).toBeInTheDocument();
    expect(await screen.findByText("YOLO11s")).toBeInTheDocument();
    expect(screen.getByText("online")).toBeInTheDocument();
    expect(screen.getByText("WasteVisionAI", { selector: "strong" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Panel administratora");
    expect(api).toHaveBeenCalledWith("http://localhost:8000/api/admin");
  });

  it("pokazuje 'Brak danych', gdy backend nie odpowiada", async () => {
    setupApi({ "GET /api/admin": new Error("offline") });
    await renderAdmin();
    expect(screen.getAllByText("Brak danych")).toHaveLength(3);
    expect(console.error).toHaveBeenCalled();
  });

  it("przycisk Powrót na dashboardzie wraca do kiosku", async () => {
    await renderAdmin();
    fireEvent.click(screen.getByText("← Powrót"));
    expect(screen.getByText("STRONA KIOSKU")).toBeInTheDocument();
  });
});

describe("statystyki", () => {
  it("pobiera bieżący miesiąc i rysuje wykres", async () => {
    await openView("Statystyki");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Statystyki systemu");
    expect(screen.getByText("Pobieranie statystyk...")).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByText("Pobieranie statystyk...")).not.toBeInTheDocument());
    expect(screen.queryByText("Brak zarejestrowanych odpadów.")).not.toBeInTheDocument();
    expect(callsTo(api, "GET", `/api/stats?month=${YEAR}-${MONTH}`)).toHaveLength(1);
  });

  it("zmiana miesiąca i roku odświeża dane ('Cały rok' wysyła sam rok)", async () => {
    await openView("Statystyki");
    const [monthSelect, yearSelect] = screen.getAllByRole("combobox");
    fireEvent.change(monthSelect, { target: { value: "ALL" } });
    await waitFor(() => expect(callsTo(api, "GET", `/api/stats?month=${YEAR}`).some(([u]) => u.endsWith(`=${YEAR}`))).toBe(true));
    fireEvent.change(yearSelect, { target: { value: "2025" } });
    fireEvent.change(monthSelect, { target: { value: "03" } });
    await waitFor(() => expect(callsTo(api, "GET", "/api/stats?month=2025-03")).toHaveLength(1));
    expect(screen.getAllByRole("option")).toHaveLength(13 + 3);
  });

  it("pokazuje pusty stan, gdy brak odpadów", async () => {
    setupApi({ "GET /api/stats": [{ name: "Plastik", amount: 0, color: "#000" }] });
    await openView("Statystyki");
    expect(await screen.findByText("Brak zarejestrowanych odpadów.")).toBeInTheDocument();
  });

  it("błąd sieci = pusty wykres", async () => {
    setupApi({ "GET /api/stats": new Error("offline") });
    await openView("Statystyki");
    expect(await screen.findByText("Brak zarejestrowanych odpadów.")).toBeInTheDocument();
  });

  it("ignoruje spóźnione odpowiedzi po opuszczeniu widoku", async () => {
    const ok = deferred();
    const fail = deferred();
    const queue = [ok, fail];
    setupApi({ "GET /api/stats": () => queue.shift().promise });
    await openView("Statystyki");
    fireEvent.click(screen.getByText("← Powrót"));
    fireEvent.click(screen.getByText("Statystyki"));
    fireEvent.click(screen.getByText("← Powrót"));
    await act(async () => {
      ok.resolve(STATS);
      fail.resolve(new Error("offline"));
    });
    expect(screen.getByText("Feedback")).toBeInTheDocument();
  });
});

describe("feedback", () => {
  it("wyświetla galerię z nazwami, typami i datami", async () => {
    await openView("Feedback");
    expect(screen.getByText("Ładowanie zdjęć z serwera...")).toBeInTheDocument();
    expect(await screen.findByText("Plastik")).toBeInTheDocument();
    expect(screen.getByText("Szkło")).toBeInTheDocument();
    expect(screen.getByText("Nieznana (Unsure)")).toBeInTheDocument();
    expect(screen.getByText("Data: 2026-09-06 14:41:13")).toBeInTheDocument();
    expect(screen.getByText("Data: 20260101")).toBeInTheDocument();
    expect(screen.getByAltText("a")).toHaveAttribute("src", "http://localhost:8000/api/static/feedback/confirmed/images/a.jpg");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Audyt i zgłoszenia użytkowników");
  });

  it("filtruje po typie", async () => {
    await openView("Feedback");
    await screen.findByAltText("a");
    const filters = (name) => screen.getAllByRole("button", { name })[0];

    fireEvent.click(filters("Potwierdzone"));
    expect(screen.getAllByRole("img").map((i) => i.alt)).toEqual(["a"]);
    fireEvent.click(filters("Poprawione"));
    expect(screen.getAllByRole("img").map((i) => i.alt)).toEqual(["b"]);
    fireEvent.click(filters("Niepewne"));
    expect(screen.getAllByRole("img").map((i) => i.alt)).toEqual(["c"]);
    fireEvent.click(filters("Wszystkie"));
    expect(screen.getAllByRole("img")).toHaveLength(3);
  });

  it("pokazuje pusty stan przy błędzie pobierania", async () => {
    setupApi({ "GET /api/feedback": new Error("offline") });
    await openView("Feedback");
    expect(await screen.findByText("📭 Brak zdjęć dla wybranego filtru.")).toBeInTheDocument();
  });

  describe("eksport na USB", () => {
    it.each([
      [{ success: true, message: "OK" }, "Zgrywanie zakończone!\n\nOK"],
      [{ success: false, message: "Brak pendrive'a" }, "Błąd zgrywania:\n\nBrak pendrive'a"],
      [new Error("offline"), "Błąd połączenia z serwerem."],
    ])("odpowiedź %#", async (response, message) => {
      const pending = deferred();
      setupApi({ "POST /api/feedback/export/usb": () => pending.promise });
      await openView("Feedback");
      fireEvent.click(await screen.findByText("💾 Zgraj na USB"));
      expect(screen.getAllByText("⏳ Pakowanie...")).toHaveLength(2);
      await act(async () => pending.resolve(response));
      expect(window.alert).toHaveBeenCalledWith(message);
      expect(screen.getByText("💾 Zgraj dataset na USB")).toBeInTheDocument();
    });
  });

  describe("pobieranie ZIP", () => {
    it("pobiera plik z nazwą z nagłówka", async () => {
      const pending = deferred();
      setupApi({ "GET /api/feedback/download": () => pending.promise });
      const clicks = [];
      vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function () {
        clicks.push({ href: this.href, download: this.getAttribute("download") });
      });
      await openView("Feedback");
      fireEvent.click(await screen.findByText("🌐 Pobierz ZIP"));
      expect(screen.getByText("⏳ Pobieranie...")).toBeInTheDocument();
      await act(async () =>
        pending.resolve(jsonResponse({}, { headers: { "Content-Disposition": "attachment; filename=\"waste_dataset_1.zip\"" } }))
      );
      expect(clicks).toEqual([{ href: "blob:mock-url", download: "waste_dataset_1.zip" }]);
      expect(window.URL.revokeObjectURL).toHaveBeenCalledWith("blob:mock-url");
      expect(document.querySelector("a[download]")).toBeNull();
      expect(screen.getByText("🌐 Pobierz ZIP")).toBeInTheDocument();
    });

    it.each([
      [{}],
      [{ "Content-Disposition": "inline" }],
    ])("używa domyślnej nazwy, gdy brak filename (%j)", async (headers) => {
      setupApi({ "GET /api/feedback/download": jsonResponse({}, { headers }) });
      const downloads = [];
      vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function () {
        downloads.push(this.getAttribute("download"));
      });
      await openView("Feedback");
      fireEvent.click(await screen.findByText("🌐 Pobierz ZIP"));
      await waitFor(() => expect(downloads).toEqual(["waste_dataset.zip"]));
    });

    it.each([
      [jsonResponse({ detail: "Baza zdjęć jest pusta." }, { status: 404 }), "⚠️ Baza zdjęć jest pusta."],
      [jsonResponse({}, { status: 500 }), "⚠️ Nie udało się pobrać archiwum ZIP."],
      [jsonResponse(null, { status: 502, jsonError: true }), "⚠️ Nie udało się pobrać archiwum ZIP."],
      [new Error("offline"), "Błąd połączenia z serwerem podczas pobierania ZIP."],
    ])("obsługuje błąd %#", async (response, message) => {
      setupApi({ "GET /api/feedback/download": response });
      await openView("Feedback");
      fireEvent.click(await screen.findByText("🌐 Pobierz ZIP"));
      await waitFor(() => expect(window.alert).toHaveBeenCalledWith(message));
    });
  });

  describe("czyszczenie bazy", () => {
    it("nic nie robi bez potwierdzenia", async () => {
      window.confirm.mockReturnValue(false);
      await openView("Feedback");
      fireEvent.click(await screen.findByText("🗑️ Wyczyść"));
      expect(callsTo(api, "DELETE", "/api/feedback")).toHaveLength(0);
    });

    it("usuwa zdjęcia po potwierdzeniu", async () => {
      await openView("Feedback");
      await screen.findByAltText("a");
      fireEvent.click(screen.getByText("🗑️ Wyczyść"));
      await waitFor(() => expect(window.alert).toHaveBeenCalledWith("Baza wyczyszczona pomyślnie."));
      expect(screen.getByText("📭 Brak zdjęć dla wybranego filtru.")).toBeInTheDocument();
    });

    it("nie czyści listy, gdy backend zgłasza porażkę", async () => {
      setupApi({ "DELETE /api/feedback": { success: false } });
      await openView("Feedback");
      await screen.findByAltText("a");
      fireEvent.click(screen.getByText("🗑️ Wyczyść"));
      await waitFor(() => expect(callsTo(api, "DELETE", "/api/feedback")).toHaveLength(1));
      expect(screen.getByAltText("a")).toBeInTheDocument();
      expect(window.alert).not.toHaveBeenCalled();
    });

    it("informuje o błędzie sieci", async () => {
      setupApi({ "DELETE /api/feedback": new Error("offline") });
      await openView("Feedback");
      fireEvent.click(await screen.findByText("🗑️ Wyczyść"));
      await waitFor(() => expect(window.alert).toHaveBeenCalledWith("Błąd usuwania plików."));
    });
  });
});

describe("model AI", () => {
  it("pokazuje modele lokalne i aktywny model", async () => {
    await openView("Model AI");
    expect(await screen.findByText("🧠 best.pt")).toBeInTheDocument();
    const activeRow = screen.getByText("best.pt", { selector: "strong" }).closest("li");
    expect(within(activeRow).getByText("✓ W użyciu")).toBeInTheDocument();
    const otherRow = screen.getByText("nowy.pt", { selector: "strong" }).closest("li");
    expect(within(otherRow).getByText("Aktywuj")).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Zarządzanie siecią neuronową");

    // nazwa modelu na dashboardzie aktualizuje się
    fireEvent.click(screen.getByText("← Powrót"));
    expect(screen.getByText("best.pt", { selector: "strong" })).toBeInTheDocument();
  });

  it("brak modeli i brak aktywnego", async () => {
    setupApi({ "GET /api/models/local": {} });
    await openView("Model AI");
    expect(await screen.findByText(/Brak modeli na dysku/)).toBeInTheDocument();
    expect(screen.getByText("🧠 Brak")).toBeInTheDocument();
  });

  it("brak połączenia z API modeli", async () => {
    setupApi({ "GET /api/models/local": new Error("offline") });
    await openView("Model AI");
    await waitFor(() => expect(console.error).toHaveBeenCalledWith("Brak połączenia z API Modeli"));
    expect(screen.getByText("🧠 Brak")).toBeInTheDocument();
  });

  it("nie nadpisuje danych systemu, gdy /api/admin nie odpowiedział", async () => {
    setupApi({ "GET /api/admin": new Error("offline") });
    await openView("Model AI");
    await screen.findByText("🧠 best.pt");
    fireEvent.click(screen.getByText("← Powrót"));
    expect(screen.getAllByText("Brak danych")).toHaveLength(3);
  });

  it.each([
    [{ success: true, message: "Model zmieniony" }, "Sukces: Model zmieniony", 2],
    [{ success: false, message: "Błąd ładowania" }, "Błąd: Błąd ładowania", 1],
    [new Error("offline"), "Błąd komunikacji.", 1],
  ])("aktywacja modelu %#", async (response, message, localFetches) => {
    setupApi({ "POST /api/models/active": response });
    await openView("Model AI");
    fireEvent.click(await screen.findByText("Aktywuj"));
    await waitFor(() => expect(window.alert).toHaveBeenCalledWith(message));
    if (!(response instanceof Error)) {
      const [[, options]] = callsTo(api, "POST", "/api/models/active");
      expect(JSON.parse(options.body)).toEqual({ filename: "nowy.pt" });
    }
    await waitFor(() => expect(callsTo(api, "GET", "/api/models/local")).toHaveLength(localFetches));
  });

  describe("pendrive", () => {
    it("skanuje i importuje model", async () => {
      const scan = deferred();
      setupApi({ "GET /api/models/usb": () => scan.promise });
      await openView("Model AI");
      fireEvent.click(await screen.findByText("🔍 Skanuj Pendrive'a"));
      expect(screen.getByText("🔍 Przeszukiwanie USB...")).toBeDisabled();
      await act(async () => scan.resolve({ success: true, models: [{ filename: "usb.pt", path: "E:\\usb.pt" }] }));
      expect(screen.getByText("usb.pt")).toBeInTheDocument();

      fireEvent.click(screen.getByText("⬇️ Importuj"));
      expect(screen.getByText("⬇️ Importuj")).toBeDisabled();
      await waitFor(() => expect(window.alert).toHaveBeenCalledWith("Zaimportowano usb.pt"));
      const [[, options]] = callsTo(api, "POST", "/api/models/import");
      expect(JSON.parse(options.body)).toEqual({ source_path: "E:\\usb.pt", filename: "usb.pt" });
      await waitFor(() => expect(callsTo(api, "GET", "/api/models/local")).toHaveLength(2));
      expect(screen.getByText("⬇️ Importuj")).not.toBeDisabled();
    });

    it.each([
      [{ success: true, models: [] }, "Brak plików .pt na podpiętym pendrivie."],
      [{ success: false, message: "Nie wykryto pendrive'a." }, "Błąd: Nie wykryto pendrive'a."],
      [new Error("offline"), "Brak odpowiedzi od backendu. Podpięto pendrive?"],
    ])("skanowanie %#", async (response, message) => {
      setupApi({ "GET /api/models/usb": response });
      await openView("Model AI");
      fireEvent.click(await screen.findByText("🔍 Skanuj Pendrive'a"));
      await waitFor(() => expect(window.alert).toHaveBeenCalledWith(message));
      expect(screen.getByText("🔍 Skanuj Pendrive'a")).not.toBeDisabled();
    });

    it.each([
      [{ success: false, message: "złośliwy plik" }, "Błąd importu: złośliwy plik"],
      [new Error("offline"), "Błąd sieciowy."],
    ])("błąd importu %#", async (response, message) => {
      setupApi({ "POST /api/models/import": response });
      await openView("Model AI");
      fireEvent.click(await screen.findByText("🔍 Skanuj Pendrive'a"));
      fireEvent.click(await screen.findByText("⬇️ Importuj"));
      await waitFor(() => expect(window.alert).toHaveBeenCalledWith(message));
    });
  });

  describe("wgrywanie pliku", () => {
    const fileInput = () => document.querySelector('input[type="file"]');

    it("ignoruje brak pliku", async () => {
      await openView("Model AI");
      await screen.findByText("🧠 best.pt");
      fireEvent.change(fileInput(), { target: { files: [] } });
      fireEvent.change(fileInput(), { target: { files: null } });
      expect(callsTo(api, "POST", "/api/models/upload")).toHaveLength(0);
    });

    it.each([
      [{ success: true, message: "Model zapisany" }, "✅ Model zapisany", 2],
      [{ success: false, message: "Zły format" }, "⚠️ Zły format", 1],
      [new Error("offline"), "Błąd połączenia podczas przesyłania pliku modelu.", 1],
    ])("wysyła plik %#", async (response, message, localFetches) => {
      const pending = deferred();
      setupApi({ "POST /api/models/upload": () => pending.promise });
      await openView("Model AI");
      await screen.findByText("🧠 best.pt");
      const file = new File(["weights"], "model.pt", { type: "application/octet-stream" });
      fireEvent.change(fileInput(), { target: { files: [file] } });
      expect(screen.getByText("⏳ Wysyłanie pliku...")).toBeInTheDocument();
      expect(fileInput()).toBeDisabled();
      expect(screen.getByText("🔍 Skanuj Pendrive'a")).toBeDisabled();

      await act(async () => pending.resolve(response));
      expect(window.alert).toHaveBeenCalledWith(message);
      const [[, options]] = callsTo(api, "POST", "/api/models/upload");
      expect(options.body.get("file").name).toBe("model.pt");
      expect(fileInput().value).toBe("");
      await waitFor(() => expect(callsTo(api, "GET", "/api/models/local")).toHaveLength(localFetches));
    });
  });
});

describe("ustawienia zasilania", () => {
  it("wczytuje, edytuje i zapisuje harmonogram", async () => {
    await openView("Ustawienia");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Konfiguracja Systemu");
    expect(document.querySelector(".admin-settings-view")).not.toBeNull();
    const [sleep, wake] = document.querySelectorAll('input[type="time"]');
    await waitFor(() => expect(sleep).toHaveValue("22:30"));
    expect(wake).toHaveValue("07:15");

    fireEvent.change(sleep, { target: { value: "23:45" } });
    fireEvent.change(wake, { target: { value: "05:30" } });
    fireEvent.click(screen.getByText("💾 Zapisz harmonogram"));
    await waitFor(() => expect(window.alert).toHaveBeenCalledWith("Harmonogram zasilania zapisany!"));
    const [[, options]] = callsTo(api, "POST", "/api/settings/power");
    expect(JSON.parse(options.body)).toEqual({ sleep_time: "23:45", wake_time: "05:30" });
  });

  it("nie potwierdza zapisu, gdy serwer zwrócił błąd HTTP", async () => {
    setupApi({ "POST /api/settings/power": jsonResponse({}, { status: 500 }) });
    await openView("Ustawienia");
    fireEvent.click(screen.getByText("💾 Zapisz harmonogram"));
    await waitFor(() => expect(callsTo(api, "POST", "/api/settings/power")).toHaveLength(1));
    expect(window.alert).not.toHaveBeenCalled();
  });

  it("informuje o błędzie sieci i loguje błąd odczytu", async () => {
    setupApi({
      "GET /api/settings/power": new Error("offline"),
      "POST /api/settings/power": new Error("offline"),
    });
    await openView("Ustawienia");
    await waitFor(() => expect(console.error).toHaveBeenCalled());
    const [sleep] = document.querySelectorAll('input[type="time"]');
    expect(sleep).toHaveValue("23:00");
    fireEvent.click(screen.getByText("💾 Zapisz harmonogram"));
    await waitFor(() => expect(window.alert).toHaveBeenCalledWith("Błąd zapisu na dysku (Power)."));
  });

  it("Powrót z widoku wraca na dashboard", async () => {
    await openView("Ustawienia");
    fireEvent.click(screen.getByText("← Powrót"));
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Panel administratora");
  });
});
