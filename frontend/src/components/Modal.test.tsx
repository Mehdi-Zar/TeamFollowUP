import { describe, it, expect, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { I18nProvider } from "../i18n";
import { Modal } from "./ui";
import { InitiativeEditor } from "../pages/InitiativesPage";

/**
 * A window must not close on its own.
 *
 * It did: selecting the text of a field with the mouse and releasing the button
 * just outside the window produces a click whose target is the overlay, and the
 * overlay closed the window (and lost the typing). The initiative editor did not
 * guard its typing either.
 */
const wrap = (ui: React.ReactElement) => render(<I18nProvider>{ui}</I18nProvider>);
const overlay = () => document.querySelector(".modal-overlay") as HTMLElement;
const card = () => document.querySelector(".modal-card") as HTMLElement;

describe("Modal", () => {
  it("does not close when a press inside ends on the overlay (text selection)", () => {
    const onClose = vi.fn();
    wrap(<Modal title="T" onClose={onClose}><input aria-label="f" /></Modal>);
    fireEvent.mouseDown(screen.getByLabelText("f"));
    fireEvent.mouseUp(overlay());
    fireEvent.click(overlay());
    expect(onClose).not.toHaveBeenCalled();
  });

  it("does not close on a click inside", () => {
    const onClose = vi.fn();
    wrap(<Modal title="T" onClose={onClose}><input aria-label="f" /></Modal>);
    fireEvent.mouseDown(screen.getByLabelText("f"));
    fireEvent.click(screen.getByLabelText("f"));
    fireEvent.mouseDown(card());
    fireEvent.click(card());
    expect(onClose).not.toHaveBeenCalled();
  });

  it("still closes on a real click beside the window", () => {
    const onClose = vi.fn();
    wrap(<Modal title="T" onClose={onClose}><p>x</p></Modal>);
    fireEvent.mouseDown(overlay());
    fireEvent.click(overlay());
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("does not close beside the window or on Escape once edited", () => {
    const onClose = vi.fn();
    wrap(<Modal title="T" onClose={onClose} dirty><p>x</p></Modal>);
    fireEvent.mouseDown(overlay());
    fireEvent.click(overlay());
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).not.toHaveBeenCalled();
  });
});

describe("InitiativeEditor", () => {
  const init = { id: 3, tribe_id: 1, year: 2026, tag: "INIT-1", title: "Old title", description: "" };

  it("keeps the window open after a change, whatever happens beside it", () => {
    const onClose = vi.fn();
    wrap(<InitiativeEditor init={init} tribeId={1} onClose={onClose} onSaved={() => {}} />);
    const title = screen.getByDisplayValue("Old title");
    fireEvent.change(title, { target: { value: "New title" } });
    fireEvent.mouseDown(title);
    fireEvent.click(overlay());
    fireEvent.mouseDown(overlay());
    fireEvent.click(overlay());
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).not.toHaveBeenCalled();
    expect(screen.getByDisplayValue("New title")).toBeTruthy();
  });

  it("closes beside the window when nothing was changed", () => {
    const onClose = vi.fn();
    wrap(<InitiativeEditor init={init} tribeId={1} onClose={onClose} onSaved={() => {}} />);
    fireEvent.mouseDown(overlay());
    fireEvent.click(overlay());
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});
