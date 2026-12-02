/**
 * Index for the search of the Administration menu: for each tab, the texts its
 * screen shows (section titles, field labels, options, hints), as i18n keys.
 *
 * Built by reading the source rather than by hand, so a field added to a screen
 * is found without anyone thinking of it. From the panel AdminPage renders for a
 * tab, it follows the components that panel uses (local or imported), and keeps
 * every `t("...")` key met on the way. A key built from a template
 * (`t(\`mod.${key}\`)`) stands for every dictionary key it can produce.
 *
 *   node scripts/adminSearchIndex.ts     rewrite src/pages/admin/searchIndex.json
 *
 * src/pages/admin/searchIndex.test.ts fails when the file is out of date.
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const SRC = path.join(ROOT, "src");
export const INDEX_FILE = path.join(SRC, "pages", "admin", "searchIndex.json");

// Generic words every screen has (buttons, loading, errors): they would match
// everywhere and point nowhere.
const NOISE = /^(common|action|nav|ui|a11y)\.|\.(saved|cancel|close|copied|loading|retry)$/;

type Def = { file: string; body: string };

function sourceFiles(dir: string): string[] {
  const out: string[] = [];
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, e.name);
    if (e.isDirectory()) out.push(...sourceFiles(p));
    else if (/\.tsx?$/.test(e.name) && !/\.test\.tsx?$/.test(e.name)) out.push(p);
  }
  return out;
}

/** Components a file defines: from `function Name(` (or `const Name = (`) at
 *  the start of a line to the next line that closes at column 0. */
function definitions(file: string, text: string): Map<string, Def> {
  const defs = new Map<string, Def>();
  const lines = text.split(/\r?\n/);
  const head = /^(?:export\s+)?(?:default\s+)?(?:function\s+([A-Z]\w*)\s*[(<]|const\s+([A-Z]\w*)\s*=)/;
  for (let i = 0; i < lines.length; i++) {
    const m = head.exec(lines[i]);
    if (!m) continue;
    let j = i + 1;
    while (j < lines.length && !/^[})]/.test(lines[j])) j++;
    defs.set(m[1] || m[2], { file, body: lines.slice(i, j + 1).join("\n") });
  }
  return defs;
}

/** Names a file imports from a relative module, resolved to that file. */
function imports(file: string, text: string): Map<string, string> {
  const out = new Map<string, string>();
  const re = /import\s+(?:(\w+)\s*,?\s*)?(?:\{([^}]*)\})?\s*from\s*["'](\.[^"']+)["']/g;
  for (const m of text.matchAll(re)) {
    const base = path.resolve(path.dirname(file), m[3]);
    const target = [base, `${base}.tsx`, `${base}.ts`, path.join(base, "index.tsx")]
      .find((p) => fs.existsSync(p) && fs.statSync(p).isFile());
    if (!target) continue;
    if (m[1]) out.set(m[1], target);
    for (const part of (m[2] || "").split(",")) {
      const [orig, alias] = part.trim().split(/\s+as\s+/);
      if (orig) out.set((alias || orig).trim(), target);
    }
  }
  return out;
}

function dictionaryKeys(): string[] {
  const text = fs.readFileSync(path.join(SRC, "i18n.tsx"), "utf8");
  return [...new Set([...text.matchAll(/^\s+"([\w.\-]+)":/gm)].map((m) => m[1]))];
}

export function buildIndex(): Record<string, string[]> {
  const files = sourceFiles(SRC);
  const texts = new Map(files.map((f) => [f, fs.readFileSync(f, "utf8")]));
  const defs = new Map(files.map((f) => [f, definitions(f, texts.get(f)!)]));
  const imps = new Map(files.map((f) => [f, imports(f, texts.get(f)!)]));
  const dict = dictionaryKeys();
  const known = new Set(dict);

  const resolve = (name: string, from: string): Def | undefined => {
    const local = defs.get(from)!.get(name);
    if (local) return local;
    const target = imps.get(from)!.get(name);
    return target ? defs.get(target)?.get(name) : undefined;
  };

  const keysOf = (body: string): string[] => {
    const out: string[] = [];
    for (const m of body.matchAll(/\bt\(\s*"([\w.\-]+)"/g)) out.push(m[1]);
    for (const m of body.matchAll(/\bt\(\s*`([^`]+)`/g)) {
      if (!m[1].includes("${")) { out.push(m[1]); continue; }
      const re = new RegExp("^" + m[1].split(/\$\{[^}]*\}/)
        .map((s) => s.replace(/[.*+?^$()|[\]\\]/g, "\\$&")).join("[\\w\\-]+") + "$");
      out.push(...dict.filter((k) => re.test(k)));
    }
    return out;
  };

  const admin = path.join(SRC, "pages", "AdminPage.tsx");
  const index: Record<string, string[]> = {};
  for (const m of texts.get(admin)!.matchAll(/tab === "(\w+)" && <([A-Z]\w*)/g)) {
    const [, tab, comp] = m;
    const keys = new Set(index[tab] || []);
    const seen = new Set<Def>();
    const walk = (def: Def | undefined) => {
      if (!def || seen.has(def)) return;
      seen.add(def);
      for (const k of keysOf(def.body)) if (known.has(k) && !NOISE.test(k)) keys.add(k);
      for (const c of def.body.matchAll(/<([A-Z]\w*)/g)) walk(resolve(c[1], def.file));
    };
    walk(resolve(comp, admin));
    index[tab] = [...keys].sort();
  }
  return index;
}

export const serialize = (index: Record<string, string[]>) => JSON.stringify(index, null, 1) + "\n";

if (process.argv[1] && fileURLToPath(import.meta.url) === path.resolve(process.argv[1])) {
  const index = buildIndex();
  fs.writeFileSync(INDEX_FILE, serialize(index));
  const total = Object.values(index).reduce((n, k) => n + k.length, 0);
  console.log(`wrote ${path.relative(ROOT, INDEX_FILE)}: ${Object.keys(index).length} tabs, ${total} texts`);
}
