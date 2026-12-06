import { act, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("./App", () => ({ default: () => <div>KIOSK</div> }));
vi.mock("./AdminPanel", () => ({ default: () => <div>ADMIN</div> }));

describe("main.jsx", () => {
  it("montuje router w #root i renderuje stronę główną", async () => {
    document.body.innerHTML = '<div id="root"></div>';
    window.history.pushState({}, "", "/");
    await act(async () => {
      await import("./main.jsx");
    });
    expect(screen.getByText("KIOSK")).toBeInTheDocument();
    expect(screen.queryByText("ADMIN")).not.toBeInTheDocument();
  });
});
