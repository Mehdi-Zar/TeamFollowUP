// Un champ texte qui porte une liste (« GitLab, Artifactory », des domaines).
import { useEffect, useState } from "react";

const same = (a: string[], b: string[]) => a.length === b.length && a.every((x, i) => x === b[i]);

/**
 * A text field holding a list. What is typed stays as typed (a comma, a space, a
 * new line on the way to the next item), and the caller receives the parsed list
 * at each keystroke. Rebuilding the text from the list at each keystroke ate the
 * separator: a second item could not be typed.
 */
export default function ListField({ value, onChange, split = /,/, join = ", ", multiline = false, ...rest }: {
  value: string[] | null | undefined;
  onChange: (list: string[]) => void;
  split?: RegExp;
  join?: string;
  multiline?: boolean;
  rows?: number;
  placeholder?: string;
  "aria-label"?: string;
  style?: React.CSSProperties;
}) {
  const list = value ?? [];
  const parse = (s: string) => s.split(split).map((x) => x.trim()).filter(Boolean);
  const [text, setText] = useState(list.join(join));
  // A list changed from outside (reload, another row) replaces the text; the
  // list that the text itself gives does not.
  useEffect(() => { if (!same(parse(text), list)) setText(list.join(join)); }, [list.join("\u0001")]);
  const change = (s: string) => { setText(s); onChange(parse(s)); };
  return multiline
    ? <textarea {...rest} value={text} onChange={(e) => change(e.target.value)} />
    : <input {...rest} value={text} onChange={(e) => change(e.target.value)} />;
}
