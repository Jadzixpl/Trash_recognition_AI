import { act, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import { callsTo, mockApi } from "./test/mockApi";

const PLASTIC = { class: "plastic", confidence: 0.91 };
const GLASS = { class: "glass", confidence: 0.555 };

let api;
let state;

function renderApp() {
  return render(
    <MemoryRouter initialEntries={["/"]}>
      <Routes>
        <Route path="/" element={<App />} />
        <Route path="/admin" element={<div>STRONA ADMINA</div>} />
      </Routes>
    </MemoryRouter>
  );
}

async function tick(ms) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}

/** Renderuje kiosk i doprowadza go do stanu "active" (wykryty odpad). */
async function renderActive(detections = [PLASTIC]) {
  state.detections = detections;
  const view = renderApp();
  await tick(500);
  expect(screen.getByText("Wykryte materiały")).toBeInTheDocument();
  return view;
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date("2026-12-01T12:00:00"));
  vi.spyOn(console, "error").mockImplementation(() => {});
  state = { detections: [] };
  api = mockApi({
    "GET /api/camera/detections": () => ({ detections: state.detections }),
    "POST /api/camera/confirm": { success: true, message: "Zdjęcie zapisane." },
    "POST /api/camera/correct": { success: true, message: "Zdjęcie zapisane." },
    "POST /api/camera/unsure": { success: true, message: "Zdjęcie zapisane." },
  });
});

afterEach(() => {
  vi.useRealTimers();
});

describe("ekran oczekiwania", () => {
  it("pokazuje powitanie i nie pokazuje kamery", () => {
    renderApp();
    expect(screen.getByText("Oczekiwanie na odpad")).toBeInTheDocument();
    expect(screen.getByText("Jestem WasteVisionAI")).toBeInTheDocument();
    expect(screen.queryByAltText("Podgląd kamery")).not.toBeInTheDocument();
  });

  it("zegar tyka co sekundę", async () => {
    const { container, unmount } = renderApp();
    const clock = container.querySelector(".clock");
    const before = clock.textContent;
    await tick(1000);
    expect(clock.textContent).not.toBe(before);
    unmount();
  });

  it("pozostaje w trybie idle, gdy nic nie wykryto (także przy braku pola detections)", async () => {
    api.mockImplementationOnce(async () => ({ json: async () => ({}) }));
    renderApp();
    await tick(500);
    await tick(500);
    expect(screen.getByText("Oczekiwanie na odpad")).toBeInTheDocument();
    expect(callsTo(api, "GET", "/api/camera/detections").length).toBe(2);
  });

  it("loguje błąd sieci i nie wywraca się", async () => {
    api.mockImplementation(async () => {
      throw new Error("offline");
    });
    renderApp();
    await tick(500);
    expect(console.error).toHaveBeenCalledWith("Błąd pobierania detekcji:", expect.any(Error));
    expect(screen.getByText("Oczekiwanie na odpad")).toBeInTheDocument();
  });
});

describe("wykrycie odpadu", () => {
  it("przechodzi w tryb aktywny i pokazuje nazwę oraz pewność", async () => {
    await renderActive([PLASTIC]);
    expect(screen.getByAltText("Podgląd kamery")).toHaveAttribute("src", "http://127.0.0.1:8000/api/camera/stream");
    expect(screen.getByText("Plastik")).toBeInTheDocument();
    expect(screen.getByText("91.0%")).toBeInTheDocument();
    expect(screen.getByText("Czy wynik jest poprawny?")).toBeInTheDocument();
    expect(screen.queryByText("Wykryto kilka odpadów")).not.toBeInTheDocument();
  });

  it("pokazuje surową nazwę nieznanej klasy", async () => {
    await renderActive([{ class: "{1: 'karton'}", confidence: 0.5 }]);
    expect(screen.getByText("{1: 'karton'}")).toBeInTheDocument();
  });

  it("ostrzega, gdy wykryto kilka odpadów", async () => {
    await renderActive([PLASTIC, GLASS]);
    expect(screen.getByText("Wykryto kilka odpadów")).toBeInTheDocument();
    expect(screen.getByText("55.5%")).toBeInTheDocument();
  });

  it("kolejne detekcje w trybie aktywnym nie zmieniają stanu", async () => {
    await renderActive([PLASTIC]);
    await tick(500);
    expect(screen.getByText("Wykryte materiały")).toBeInTheDocument();
  });
});

describe("potwierdzenie", () => {
  it("robi zdjęcie, dziękuje i wraca do oczekiwania", async () => {
    await renderActive();
    state.detections = [];
    fireEvent.click(screen.getByText("✓ Tak, poprawnie"));
    expect(screen.getByText("Pozostaw odpad na miejscu")).toBeInTheDocument();
    expect(callsTo(api, "POST", "/api/camera/confirm")).toHaveLength(0);

    await tick(1000);
    expect(callsTo(api, "POST", "/api/camera/confirm")).toHaveLength(1);
    expect(screen.getByText("Dziękujemy!")).toBeInTheDocument();

    await tick(2500);
    expect(screen.getByText("Oczekiwanie na odpad")).toBeInTheDocument();
  });

  it.each([
    ["z komunikatem", { success: false, message: "Brak wykrytych obiektów." }, "Brak wykrytych obiektów."],
    ["bez komunikatu", { success: false }, "Nie udało się zapisać."],
  ])("pokazuje błąd, gdy backend odmawia (%s)", async (_name, response, message) => {
    api = mockApi({
      "GET /api/camera/detections": () => ({ detections: state.detections }),
      "POST /api/camera/confirm": response,
    });
    await renderActive();
    fireEvent.click(screen.getByText("✓ Tak, poprawnie"));
    await tick(1000);
    expect(screen.getByText("Coś poszło nie tak")).toBeInTheDocument();
    expect(console.error).toHaveBeenCalledWith("Błąd potwierdzania:", new Error(message));

    fireEvent.click(screen.getByText("Spróbuj ponownie"));
    expect(screen.getByText("Czy wynik jest poprawny?")).toBeInTheDocument();
  });
});

describe("korekta klasyfikacji", () => {
  it("pozwala anulować wybór", async () => {
    await renderActive();
    fireEvent.click(screen.getByText("✏️ Popraw klasyfikację"));
    expect(screen.getByText("Wybierz właściwą frakcję")).toBeInTheDocument();
    expect(screen.getAllByRole("img", { name: /Plastik|Szkło|Papier|Metal|Bio|Zmieszane|Bateria/ })).toHaveLength(7);
    fireEvent.click(screen.getByText("← Anuluj"));
    expect(screen.getByText("Czy wynik jest poprawny?")).toBeInTheDocument();
  });

  it("wysyła wybraną klasę i wraca do oczekiwania", async () => {
    await renderActive();
    state.detections = [];
    fireEvent.click(screen.getByText("✏️ Popraw klasyfikację"));
    fireEvent.click(screen.getByText("Szkło"));
    expect(screen.getByText("Pozostaw odpad na miejscu")).toBeInTheDocument();

    await tick(1000);
    const [[, options]] = callsTo(api, "POST", "/api/camera/correct");
    expect(JSON.parse(options.body)).toEqual({ selected_class: "glass" });
    expect(options.headers["Content-Type"]).toBe("application/json");
    expect(screen.getByText("Dziękujemy!")).toBeInTheDocument();

    await tick(2500);
    expect(screen.getByText("Oczekiwanie na odpad")).toBeInTheDocument();
  });

  it.each([
    ["z komunikatem", { success: false, message: "Nie wybrano klasy." }, "Nie wybrano klasy."],
    ["bez komunikatu", { success: false }, "Nie udało się zapisać."],
  ])("pokazuje błąd zapisu korekty (%s)", async (_name, response, message) => {
    api = mockApi({
      "GET /api/camera/detections": () => ({ detections: state.detections }),
      "POST /api/camera/correct": response,
    });
    await renderActive();
    fireEvent.click(screen.getByText("✏️ Popraw klasyfikację"));
    fireEvent.click(screen.getByText("Bateria"));
    await tick(1000);
    expect(screen.getByText("Coś poszło nie tak")).toBeInTheDocument();
    expect(console.error).toHaveBeenCalledWith("Błąd zapisu korekty:", new Error(message));
  });
});

describe("nie jestem pewien", () => {
  it("zapisuje zdjęcie i wraca do trybu aktywnego", async () => {
    await renderActive();
    fireEvent.click(screen.getByText("Nie jestem pewien"));
    await tick(1000);
    expect(callsTo(api, "POST", "/api/camera/unsure")).toHaveLength(1);
    expect(screen.getByText("Dziękujemy!")).toBeInTheDocument();
    await tick(2500);
    expect(screen.getByText("Czy wynik jest poprawny?")).toBeInTheDocument();
  });

  it.each([
    ["z komunikatem", { success: false, message: "Brak klatki" }, "Brak klatki"],
    ["bez komunikatu", { success: false }, "Nie udało się zapisać zdjęcia."],
  ])("pokazuje błąd (%s)", async (_name, response, message) => {
    api = mockApi({
      "GET /api/camera/detections": () => ({ detections: state.detections }),
      "POST /api/camera/unsure": response,
    });
    await renderActive();
    fireEvent.click(screen.getByText("Nie jestem pewien"));
    await tick(1000);
    expect(screen.getByText("Coś poszło nie tak")).toBeInTheDocument();
    expect(console.error).toHaveBeenCalledWith("Błąd zapisu zdjęcia:", new Error(message));
  });
});

describe("brak aktywności", () => {
  it("odlicza, pyta 'Czy nadal tutaj jesteś?' i wraca do oczekiwania", async () => {
    await renderActive();
    state.detections = [];

    await tick(5000);
    expect(screen.queryByText("Czy nadal tutaj jesteś?")).not.toBeInTheDocument();

    await tick(6000);
    expect(screen.getByText("Czy nadal tutaj jesteś?")).toBeInTheDocument();

    // kliknięcie przedłuża sesję
    fireEvent.click(screen.getByText("Kliknij, aby kontynuować"));
    expect(screen.queryByText("Czy nadal tutaj jesteś?")).not.toBeInTheDocument();
    await tick(5000);
    expect(screen.getByText("Wykryte materiały")).toBeInTheDocument();

    // brak reakcji -> po 10 s + 10 s powrót do ekranu oczekiwania
    await tick(6000);
    expect(screen.getByText("Czy nadal tutaj jesteś?")).toBeInTheDocument();
    await tick(10000);
    expect(screen.getByText("Oczekiwanie na odpad")).toBeInTheDocument();
    expect(screen.queryByText("Czy nadal tutaj jesteś?")).not.toBeInTheDocument();
  });

  it("nowa detekcja resetuje odliczanie", async () => {
    await renderActive();
    await tick(15000);
    expect(screen.queryByText("Czy nadal tutaj jesteś?")).not.toBeInTheDocument();
  });

  it("timer ignoruje tik po wyzerowaniu sesji", async () => {
    await renderActive();
    state.detections = [];
    // jeden długi skok: tik bezczynności zeruje sesję, kolejny tik trafia na lastDetectionTime === null
    await tick(25000);
    expect(screen.getByText("Oczekiwanie na odpad")).toBeInTheDocument();
  });
});

describe("logowanie administratora", () => {
  function openLogin() {
    fireEvent.keyDown(window, { key: "Q", code: "KeyQ", ctrlKey: true, shiftKey: true });
  }

  it("inne skróty nie otwierają okna", () => {
    renderApp();
    fireEvent.keyDown(window, { key: "q", code: "KeyQ", ctrlKey: true });
    fireEvent.keyDown(window, { key: "q", code: "KeyQ", shiftKey: true });
    fireEvent.keyDown(window, { key: "w", code: "KeyW", ctrlKey: true, shiftKey: true });
    expect(screen.queryByText("Panel administratora")).not.toBeInTheDocument();
  });

  it("Ctrl+Shift+Q otwiera okno, złe hasło pokazuje błąd, Anuluj zamyka", () => {
    renderApp();
    openLogin();
    expect(screen.getByText("Panel administratora")).toBeInTheDocument();
    const input = screen.getByPlaceholderText("Hasło");

    fireEvent.change(input, { target: { value: "zle" } });
    fireEvent.click(screen.getByText("Zaloguj"));
    expect(screen.getByText("Nieprawidłowe hasło.")).toBeInTheDocument();

    fireEvent.change(input, { target: { value: "zle2" } });
    expect(screen.queryByText("Nieprawidłowe hasło.")).not.toBeInTheDocument();

    fireEvent.keyDown(input, { key: "a" });
    expect(screen.getByText("Panel administratora")).toBeInTheDocument();

    fireEvent.click(screen.getByText("Anuluj"));
    expect(screen.queryByText("Panel administratora")).not.toBeInTheDocument();
  });

  it("poprawne hasło (Enter, ze spacjami) przenosi do /admin", () => {
    renderApp();
    openLogin();
    fireEvent.change(screen.getByPlaceholderText("Hasło"), { target: { value: "  admin123 " } });
    fireEvent.keyDown(screen.getByPlaceholderText("Hasło"), { key: "Enter" });
    expect(screen.getByText("STRONA ADMINA")).toBeInTheDocument();
  });

  it("ponowne otwarcie czyści hasło i błąd; odmontowanie usuwa nasłuch", () => {
    const addSpy = vi.spyOn(window, "addEventListener");
    const removeSpy = vi.spyOn(window, "removeEventListener");
    const { unmount } = renderApp();
    openLogin();
    fireEvent.change(screen.getByPlaceholderText("Hasło"), { target: { value: "x" } });
    fireEvent.click(screen.getByText("Zaloguj"));
    fireEvent.click(screen.getByText("Anuluj"));
    openLogin();
    expect(screen.getByPlaceholderText("Hasło")).toHaveValue("");
    expect(screen.queryByText("Nieprawidłowe hasło.")).not.toBeInTheDocument();

    const handler = addSpy.mock.calls.find(([type]) => type === "keydown")[1];
    unmount();
    expect(removeSpy).toHaveBeenCalledWith("keydown", handler);
  });
});
