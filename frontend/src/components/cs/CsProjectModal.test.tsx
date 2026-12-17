import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor, act } from "@testing-library/react";
import { I18nProvider } from "../../i18n";
import { api } from "../../api";
import CsProjectModal from "./CsProjectModal";

/**
 * The card saves itself when the user changes step. What is typed while that save
 * is on its way must not be replaced by the server's copy when it comes back.
 */

const PROJECT = {
  id: 5, tribe_id: 1, title: "Alpha", client: "Acme", requesters: null, stage: "new", health: null,
  planned_delivery: null, actual_delivery: null, build_amount: null, billing: "none", cost_code: null,
  discount_value: null, discount_kind: "pct", net_amount: null, lines_count: 0, links: [], notes: null,
  updated_at: null, can_edit: true, can_run: false, can_manage: false, closed: false, blocked: false,
  blocker: null, next_action: null, last_contact: null, days_since_contact: 0, stale: false,
  overdue_items: 0, journal: [], items: [],
};
const SETTINGS = { tribe_id: 1, stages: [{ key: "new", label: "New" }], stale_days: 30,
  recap_intro: "", recap_marked_at: null, can_run: false };

afterEach(() => {
  vi.restoreAllMocks();
  localStorage.clear();
});

describe("CsProjectModal autosave", () => {
  it("keeps what was typed during the save", async () => {
    localStorage.setItem("trt_lang", "fr");
    const get = vi.spyOn(api, "get").mockResolvedValue(PROJECT as never);
    let finish: (v: unknown) => void = () => {};
    vi.spyOn(api, "put").mockImplementation(() => new Promise((r) => { finish = r; }) as never);
    render(
      <I18nProvider>
        <CsProjectModal projectId={5} settings={SETTINGS as never} onClose={() => {}} onChanged={() => {}} />
      </I18nProvider>,
    );
    const title = await screen.findByDisplayValue("Alpha");
    fireEvent.change(title, { target: { value: "Alpha 2" } });
    fireEvent.click(screen.getByRole("button", { name: /Suivant/ }));
    // The save is on its way: the user keeps typing.
    fireEvent.change(screen.getByDisplayValue("Alpha 2"), { target: { value: "Alpha 23" } });
    get.mockResolvedValue({ ...PROJECT, title: "Alpha 2" } as never);
    await act(async () => { finish({ ...PROJECT, title: "Alpha 2" }); });
    await waitFor(() => expect(get).toHaveBeenCalledTimes(2));
    // The step moved on; the window title shows the card as it stands in the form.
    await waitFor(() => expect(screen.queryByText("Alpha 23")).not.toBeNull());
    expect(screen.queryByText("Alpha 2")).toBeNull();
  });
});
