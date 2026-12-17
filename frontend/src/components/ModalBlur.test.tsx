import { describe, it, expect, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { I18nProvider } from "../i18n";
import { Modal } from "./ui";

/**
 * A field saved on blur must be saved when the window closes.
 *
 * It was not: Escape (or the close cross) unmounted the window while the field
 * still had the focus, and an unmounted field fires no blur, so what was typed
 * was lost without a word.
 */
const wrap = (ui: React.ReactElement) => render(<I18nProvider>{ui}</I18nProvider>);

describe("Modal closing with a field still focused", () => {
  it("blurs the field (its save runs) before closing on Escape", () => {
    const calls: string[] = [];
    wrap(
      <Modal title="T" onClose={() => calls.push("close")}>
        <input aria-label="f" defaultValue="" onBlur={(e) => calls.push(`save:${e.target.value}`)} />
      </Modal>);
    const f = screen.getByLabelText("f") as HTMLInputElement;
    f.focus();
    fireEvent.change(f, { target: { value: "typed" } });
    fireEvent.keyDown(document, { key: "Escape" });
    expect(calls).toEqual(["save:typed", "close"]);
  });

  it("blurs the field before closing on the close cross", () => {
    const calls: string[] = [];
    wrap(
      <Modal title="T" onClose={() => calls.push("close")}>
        <input aria-label="f" onBlur={() => calls.push("save")} />
      </Modal>);
    (screen.getByLabelText("f") as HTMLInputElement).focus();
    fireEvent.click(document.querySelector(".modal-head button") as HTMLElement);
    expect(calls).toEqual(["save", "close"]);
  });

  it("still keeps a typed (dirty) window open on Escape", () => {
    const onClose = vi.fn();
    wrap(<Modal title="T" onClose={onClose} dirty><input aria-label="f" /></Modal>);
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).not.toHaveBeenCalled();
  });
});
