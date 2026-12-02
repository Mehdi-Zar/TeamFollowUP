/**
 * Search of the Administration menu: the tab names and descriptions, and what
 * each screen shows (section titles, field labels, options, hints), from the
 * index scripts/adminSearchIndex.ts builds out of the source.
 */
import { useEffect, type RefObject } from "react";
import INDEX from "./searchIndex.json";

/** Lowercase, without accents: "Sécurité" and "securite" match. */
export const fold = (s: string) => s.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase();

/** A text found inside a screen. */
export interface Hit {
  tab: string;
  key: string;
  /** The text as shown, values left out ("{n}" becomes "..."). */
  text: string;
  /** The piece of it to look for on the screen once it is open. */
  anchor: string;
}

const PLACEHOLDER = /\{\w+\}/g;

/** The longest piece of a text with no value in it: what the screen shows as is. */
function anchorOf(raw: string): string {
  return raw.split(PLACEHOLDER).map((s) => s.trim()).sort((a, b) => b.length - a.length)[0] ?? "";
}

/** Texts of the screens in ``tabs`` matching ``needle`` (already folded), best
 *  first: a text that starts with it, then a word that does, then the rest,
 *  shorter texts first within each. One per text and screen. */
export function searchScreens(tabs: string[], needle: string, t: (k: string) => string): Hit[] {
  if (needle.length < 2) return [];
  const index = INDEX as Record<string, string[]>;
  const scored: Array<Hit & { score: number }> = [];
  for (const tab of tabs) {
    const seen = new Set<string>();
    for (const key of index[tab] ?? []) {
      const raw = t(key);
      if (!raw || raw === key) continue;
      const text = raw.replace(PLACEHOLDER, "...").trim();
      const f = fold(text);
      const at = f.indexOf(needle);
      if (at < 0 || seen.has(f)) continue;
      seen.add(f);
      const score = at === 0 ? 0 : /[\s'(«"-]/.test(f[at - 1]) ? 1 : 2;
      scored.push({ tab, key, text, anchor: anchorOf(raw), score });
    }
  }
  return scored
    .sort((a, b) => a.score - b.score || a.text.length - b.text.length)
    .map(({ score: _s, ...h }) => h);
}

/** ``text`` cut around the match, for a line of the menu. */
export function snippet(text: string, needle: string, room = 64): { before: string; match: string; after: string } {
  const at = fold(text).indexOf(needle);
  if (at < 0) return { before: text.slice(0, room), match: "", after: "" };
  let start = 0;
  if (text.length > room && at > 20) start = at - 20;
  const end = Math.min(text.length, start + room);
  return {
    before: (start > 0 ? "..." : "") + text.slice(start, at),
    match: text.slice(at, at + needle.length),
    after: text.slice(at + needle.length, end) + (end < text.length ? "..." : ""),
  };
}

/**
 * Once the screen is open, bring the text that was searched into view and mark
 * it for a moment. Screens load their data first, so the text may appear later:
 * the page is watched until it does, for a few seconds at most. A text inside a
 * closed section opens it; one behind a button (a form not yet opened) is not
 * reachable, and the screen simply stays at its top.
 */
export function useRevealHit(container: RefObject<HTMLElement | null>, anchor: string | null,
                             stamp: number, done: () => void) {
  useEffect(() => {
    const root = container.current;
    if (!root || !anchor) return;
    const want = fold(anchor);

    const find = (): HTMLElement | null => {
      const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
      for (let n = walker.nextNode(); n; n = walker.nextNode()) {
        if (n.nodeValue && fold(n.nodeValue).includes(want)) return n.parentElement;
      }
      for (const el of Array.from(root.querySelectorAll<HTMLElement>("[placeholder],[title],[aria-label]"))) {
        const v = el.getAttribute("placeholder") || el.getAttribute("title") || el.getAttribute("aria-label") || "";
        if (fold(v).includes(want)) return el;
      }
      return null;
    };

    const reveal = (el: HTMLElement) => {
      el.closest("details")?.setAttribute("open", "");
      el.scrollIntoView({ block: "center", behavior: "smooth" });
      el.classList.add("admin-hit");
      // Not cleared on cleanup: the mark must fade even once the search is done.
      window.setTimeout(() => el.classList.remove("admin-hit"), 2600);
      done();
    };

    const now = find();
    if (now) { reveal(now); return; }
    const obs = new MutationObserver(() => {
      const el = find();
      if (el) { obs.disconnect(); reveal(el); }
    });
    obs.observe(root, { childList: true, subtree: true, characterData: true });
    const giveUp = window.setTimeout(() => { obs.disconnect(); done(); }, 4000);
    return () => { obs.disconnect(); window.clearTimeout(giveUp); };
  }, [anchor, stamp]);
}
