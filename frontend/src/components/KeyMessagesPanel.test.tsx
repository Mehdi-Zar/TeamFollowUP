import { describe, it, expect, vi, afterEach } from "vitest";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { I18nProvider } from "../i18n";
import { api } from "../api";
import KeyMessagesPanel from "./KeyMessagesPanel";

/**
 * A double click on Add wrote the key message twice: the button stayed active
 * while the first write was on its way.
 */
afterEach(() => vi.restoreAllMocks());

describe("KeyMessagesPanel", () => {
  it("writes a message once on a double click on Add", async () => {
    let resolve!: (v: unknown) => void;
    const post = vi.spyOn(api, "post").mockImplementation(() => new Promise((r) => { resolve = r; }) as never);
    const squad = { id: 1, year: 2026, key_messages: [] } as any;
    render(<MemoryRouter><I18nProvider><KeyMessagesPanel squad={squad} canEdit onChange={() => {}} /></I18nProvider></MemoryRouter>);
    fireEvent.click(screen.getByRole("button", { name: /\+/ }));
    fireEvent.change(document.querySelector("textarea")!, { target: { value: "Shipped" } });
    const add = screen.getAllByRole("button").find((b) => !b.className.includes("secondary") && b.className.includes("btn-sm"))!;
    fireEvent.click(add);
    fireEvent.click(add);
    expect(post).toHaveBeenCalledTimes(1);
    expect((add as HTMLButtonElement).disabled).toBe(true);
    await act(async () => { resolve({}); });
  });
});
