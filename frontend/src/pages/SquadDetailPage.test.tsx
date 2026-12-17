import { describe, it, expect, vi, afterEach } from "vitest";
import { act, fireEvent, render } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { I18nProvider } from "../i18n";
import { api } from "../api";
import { CommitteesPanel } from "./SquadDetailPage";

/**
 * The committee window was a hand-made overlay: Escape (meant for the squad
 * window under it) or a stray click threw the typed form away, and a double
 * click on Save created the committee twice.
 */
afterEach(() => vi.restoreAllMocks());

const squad = { id: 5, committees: [] } as any;
const open = () => {
  render(<MemoryRouter><I18nProvider><CommitteesPanel squad={squad} canEdit onChange={() => {}} /></I18nProvider></MemoryRouter>);
  fireEvent.click(document.querySelector("button.btn-secondary.btn-sm") as HTMLElement);
};

describe("CommitteesPanel window", () => {
  it("keeps a typed form on Escape and on a click beside it", () => {
    vi.spyOn(api, "get").mockResolvedValue([] as never);
    open();
    const name = document.querySelector(".modal-card input") as HTMLInputElement;
    fireEvent.change(name, { target: { value: "Weekly sync" } });
    fireEvent.keyDown(document, { key: "Escape" });
    const overlay = document.querySelector(".modal-overlay") as HTMLElement;
    fireEvent.mouseDown(overlay);
    fireEvent.click(overlay);
    expect((document.querySelector(".modal-card input") as HTMLInputElement).value).toBe("Weekly sync");
  });

  it("creates the committee once on a double click on Save", async () => {
    vi.spyOn(api, "get").mockResolvedValue([] as never);
    let resolve!: (v: unknown) => void;
    const post = vi.spyOn(api, "post").mockImplementation(() => new Promise((r) => { resolve = r; }) as never);
    open();
    fireEvent.change(document.querySelector(".modal-card input") as HTMLInputElement, { target: { value: "Weekly sync" } });
    const save = document.querySelector(".modal-foot button:last-child") as HTMLButtonElement;
    fireEvent.click(save);
    fireEvent.click(save);
    expect(post).toHaveBeenCalledTimes(1);
    await act(async () => { resolve({}); });
  });
});
