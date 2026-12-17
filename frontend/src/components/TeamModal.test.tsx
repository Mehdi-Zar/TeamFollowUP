import { describe, it, expect, vi, afterEach } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { I18nProvider } from "../i18n";
import { api } from "../api";
import { TeamEditor } from "./TeamModal";

/**
 * The share of time of the add row could not be cleared: every keystroke turned
 * an empty field back into 100, so typing 50 over it gave 10050 or 100.
 */
afterEach(() => vi.restoreAllMocks());

describe("TeamEditor add row", () => {
  it("lets the share of time be cleared and retyped", async () => {
    vi.spyOn(api, "get").mockImplementation(((url: string) =>
      Promise.resolve(url.startsWith("/api/squads/") ? { members: [] } : [])) as never);
    const post = vi.spyOn(api, "post").mockResolvedValue({} as never);
    render(<I18nProvider><TeamEditor squadId={3} /></I18nProvider>);
    const inputs = await screen.findAllByRole("spinbutton");
    const pct = inputs[inputs.length - 1] as HTMLInputElement;
    fireEvent.change(pct, { target: { value: "" } });
    expect(pct.value).toBe("");
    fireEvent.change(pct, { target: { value: "50" } });
    expect(pct.value).toBe("50");
    fireEvent.change(document.querySelector("input[inputmode=email]")!, { target: { value: "a@b.c" } });
    fireEvent.submit(pct.closest("form")!);
    await vi.waitFor(() => expect(post).toHaveBeenCalled());
    expect((post.mock.calls[0][1] as any).allocation_pct).toBe(50);
  });
});
