import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { I18nProvider } from "../i18n";
import { api } from "../api";
import { BackfillGrid } from "./SteercoEditor";

/**
 * The year grid saves whole months: the server replaces each month it receives.
 * What the grid does not show (events, sub-metric values) must go back as it was
 * loaded, or saving the grid erases it.
 */

const TEMPLATE = { kpis: [{ label: "Users", sub: [{ label: "New" }] }], sla: [{ label: "Login" }] };

const MARCH = {
  kpis: [{ label: "Users", value: "10", sub: [{ label: "New", value: "3" }] }],
  sla: { services: ["Login"], cells: [{ v: "99" }] },
  incidents: "2",
  last_events: [{ date: "2026-03-02", text: "Go live", tag: "", sev: "green" }],
  next_events: [{ date: "2026-04-01", text: "Audit", tag: "", sev: "amber" }],
};

afterEach(() => {
  vi.restoreAllMocks();
  localStorage.clear();
});

describe("BackfillGrid", () => {
  it("keeps the events and sub-metric values of a month when saving the grid", async () => {
    localStorage.setItem("trt_lang", "fr");
    vi.spyOn(api, "get").mockResolvedValue({
      months: [{ period: "2026-03", data: MARCH, status: "draft" }],
    } as never);
    const put = vi.spyOn(api, "put").mockResolvedValue({} as never);
    render(
      <I18nProvider>
        <BackfillGrid platformId={7} period="2026-06" template={TEMPLATE as never} />
      </I18nProvider>,
    );
    fireEvent.click(screen.getByRole("button", { name: /Ouvrir la grille/ }));
    const cell = await screen.findByDisplayValue("10");
    fireEvent.change(cell, { target: { value: "12" } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer l'historique" }));

    await waitFor(() => expect(put).toHaveBeenCalled());
    const body = put.mock.calls[0][1] as { months: Record<string, any> };
    const march = body.months["2026-03"];
    expect(march.kpis[0].value).toBe("12");
    expect(march.kpis[0].sub).toEqual([{ label: "New", value: "3" }]);
    expect(march.last_events).toEqual(MARCH.last_events);
    expect(march.next_events).toEqual(MARCH.next_events);
    expect(march.sla.cells[0].v).toBe("99");
    expect(march.incidents).toBe("2");
  });
});
