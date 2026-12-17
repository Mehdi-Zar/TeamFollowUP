import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { I18nProvider } from "../i18n";
import { api } from "../api";
import { LeaveForm } from "./LeavesPage";

/**
 * Editing a leave whose type no longer asks for a detail (retired, or changed in
 * the settings) must not erase the detail it was saved with.
 */

const LEAVE = {
  id: 9, user_id: 1, user_name: "Ann", type_id: 3, type_label: "Other", type_color: "#999",
  type_requires_detail: true, detail: "Moving house", start_date: "2026-12-01", end_date: "2026-12-02",
  start_half: false, end_half: false, days: 2, status: "approved", comment: null,
};
const ACTIVE = [{ id: 1, label: "Paid leave", color: "#0a0", display_order: 1, is_active: true, requires_detail: false }];

function renderForm(types: unknown[]) {
  localStorage.setItem("trt_lang", "fr");
  const put = vi.spyOn(api, "put").mockResolvedValue({} as never);
  render(
    <I18nProvider>
      <LeaveForm leave={LEAVE as never} types={types as never} people={[]} requireApproval={false}
                 selfId={1} onClose={() => {}} onSaved={() => {}} />
    </I18nProvider>,
  );
  return put;
}

afterEach(() => {
  vi.restoreAllMocks();
  localStorage.clear();
});

describe("LeaveForm edit", () => {
  it("keeps the detail of a leave whose type was retired", async () => {
    const put = renderForm(ACTIVE);
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    await waitFor(() => expect(put).toHaveBeenCalled());
    expect((put.mock.calls[0][1] as { detail: string | null }).detail).toBe("Moving house");
  });

  it("keeps the detail when the type no longer asks for one", async () => {
    const put = renderForm([...ACTIVE, { id: 3, label: "Other", color: "#999", display_order: 2, is_active: true, requires_detail: false }]);
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    await waitFor(() => expect(put).toHaveBeenCalled());
    expect((put.mock.calls[0][1] as { detail: string | null }).detail).toBe("Moving house");
  });
});
