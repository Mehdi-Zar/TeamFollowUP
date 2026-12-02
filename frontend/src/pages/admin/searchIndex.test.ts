/**
 * The Administration search reads searchIndex.json. A screen that gains a field
 * must be findable without anyone remembering to rebuild the index, so the index
 * is rebuilt here from the source and must match the committed file.
 *
 * On failure: `node scripts/adminSearchIndex.ts`, then commit the JSON.
 */
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { buildIndex, INDEX_FILE, serialize } from "../../../scripts/adminSearchIndex.ts";
import { fold, searchScreens, snippet } from "./menuSearch";

describe("Administration search index", () => {
  it("is up to date with the screens", () => {
    const committed = readFileSync(INDEX_FILE, "utf8").replace(/\r\n/g, "\n");
    expect(committed).toBe(serialize(buildIndex()));
  });

  it("covers every tab of the menu", () => {
    const index = buildIndex();
    for (const tab of ["tribes", "users", "settings", "smtp", "auth", "licences", "ops"]) {
      expect(index[tab]?.length, tab).toBeGreaterThan(0);
    }
  });
});

describe("searchScreens", () => {
  const dict: Record<string, string> = {
    "smtp.from_addr": "Adresse d'expédition",
    "smtp.from_name": "Nom de l'expéditeur",
    "licences.add": "Ajouter une licence",
    "licences.summary": "{open} tribe(s) ouverte(s) sur {total}.",
  };
  const t = (k: string) => dict[k] ?? k;

  it("finds a field label inside a screen, accents and case aside", () => {
    const hits = searchScreens(["smtp", "licences"], fold("EXPEDITION"), t);
    expect(hits.map((h) => h.key)).toContain("smtp.from_addr");
    expect(hits.every((h) => h.tab === "smtp")).toBe(true);
  });

  it("ranks a text that starts with the search first", () => {
    const hits = searchScreens(["smtp"], fold("nom"), t);
    expect(hits[0].key).toBe("smtp.from_name");
  });

  it("looks on screen for the part of a text that has no value in it", () => {
    const [hit] = searchScreens(["licences"], fold("ouverte"), t);
    expect(hit.text).toBe("... tribe(s) ouverte(s) sur ....");
    expect(hit.anchor).toBe("tribe(s) ouverte(s) sur");
  });

  it("ignores a one-letter search and screens the role cannot open", () => {
    expect(searchScreens(["smtp"], "a", t)).toEqual([]);
    expect(searchScreens(["licences"], fold("expedition"), t)).toEqual([]);
  });

  it("cuts a long text around the match", () => {
    const long = "Une phrase assez longue avant le mot cherché, puis une suite qui continue encore longtemps";
    const s = snippet(long, fold("cherche"));
    expect(s.match).toBe("cherché");
    expect(s.before.startsWith("...")).toBe(true);
  });
});
