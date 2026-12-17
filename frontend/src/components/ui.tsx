// ui: the shared design-system primitives used across the app. Selectable list
// items, the modal dialog, collapsible cards, RAG/health/freshness badges,
// progress indicators, spinner, and error/empty states. Keeping them here makes
// every screen look and behave consistently and accessibly.
import { ReactNode, useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { Freshness, Rag } from "../types";
import { dotClass, ragClass } from "../labels";
import { useI18n } from "../i18n";

/** A clean, consistent selectable item (checkbox row/chip). Use everywhere a user
 *  ticks items in a list (squad export picker, OTD milestones, ...) so selection
 *  always looks the same and tidy. */
export function PickItem({ selected, disabled, onToggle, title, meta, tag }: {
  selected: boolean; onToggle: () => void; disabled?: boolean;
  title: ReactNode; meta?: ReactNode; tag?: ReactNode;
}) {
  return (
    <div
      className={`pick-item${selected ? " on" : ""}${disabled ? " disabled" : ""}`}
      role="checkbox" aria-checked={selected} aria-disabled={disabled} tabIndex={disabled ? -1 : 0}
      onClick={() => !disabled && onToggle()}
      onKeyDown={(e) => { if (!disabled && (e.key === " " || e.key === "Enter")) { e.preventDefault(); onToggle(); } }}
    >
      <span className="pick-box">{selected ? "✓" : ""}</span>
      <span className="pick-main">
        <span className="pick-title">{title}</span>
        {meta != null && <span className="pick-meta">{meta}</span>}
      </span>
      {tag != null && <span className="pick-tag">{tag}</span>}
    </div>
  );
}

/** A yes/no setting with its label: always a switch, never a bare checkbox. */
export function Toggle({ checked, onChange, disabled, children, title }: {
  checked: boolean; onChange: (v: boolean) => void; disabled?: boolean; children: ReactNode; title?: string;
}) {
  return (
    <label className={`switch${disabled ? " disabled" : ""}`} title={title}>
      <input type="checkbox" checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />
      <span className="track"><span className="knob" /></span>
      <span className="switch-label">{children}</span>
    </label>
  );
}

/** One choice among several (squads, KPI, options): a pill that lights up, with a
 *  round tick, instead of a checkbox next to a word. */
export function Chip({ on, onToggle, disabled, children, title }: {
  on: boolean; onToggle: () => void; disabled?: boolean; children: ReactNode; title?: string;
}) {
  return (
    <button type="button" role="checkbox" aria-checked={on} disabled={disabled} title={title}
            className={`chip-opt${on ? " on" : ""}`} onClick={onToggle}>
      <span className="chip-tick" aria-hidden />
      <span>{children}</span>
    </button>
  );
}

/** Scales its content down (never up) so it always fits the available space -
 *  keeps the org chart readable on one page without scrollbars. With fitHeight
 *  it fits BOTH width and height of its container (for a fullscreen view). */
export function FitScale({ children, fitHeight }: { children: ReactNode; fitHeight?: boolean }) {
  const outerRef = useRef<HTMLDivElement>(null);
  const innerRef = useRef<HTMLDivElement>(null);
  const [scale, setScale] = useState(1);
  const [height, setHeight] = useState<number | undefined>(undefined);

  useLayoutEffect(() => {
    const measure = () => {
      const outer = outerRef.current, inner = innerRef.current;
      if (!outer || !inner) return;
      const cw = inner.scrollWidth, ch = inner.scrollHeight;
      let s = cw > 0 ? outer.clientWidth / cw : 1;
      if (fitHeight && ch > 0) s = Math.min(s, outer.clientHeight / ch);
      s = Math.max(0.45, Math.min(1, s));
      setScale(s);
      setHeight(fitHeight ? undefined : ch * s);
    };
    measure();
    const ro = new ResizeObserver(measure);
    if (outerRef.current) ro.observe(outerRef.current);
    if (innerRef.current) ro.observe(innerRef.current);
    return () => ro.disconnect();
  }, [fitHeight]);

  return (
    <div
      ref={outerRef}
      style={{
        width: "100%",
        height: fitHeight ? "100%" : height,
        overflow: "hidden",
        display: "flex",
        justifyContent: "center",
        alignItems: fitHeight ? "center" : "flex-start",
      }}
    >
      <div ref={innerRef} style={{ transform: `scale(${scale})`, transformOrigin: fitHeight ? "center" : "top center", flex: "0 0 auto" }}>
        {children}
      </div>
    </div>
  );
}

/** A milestone's stage as a tag: EA and GA in navy, "Autre" with the name typed
 *  for it and "Hors produit" in grey (they are not product releases). */
export function StageBadge({ stage, other }: { stage?: string | null; other?: string | null }) {
  const { t } = useI18n();
  if (stage === "EA" || stage === "GA") return <span className="badge badge-navy" style={{ fontSize: 10 }}>{stage}</span>;
  if (stage === "OT" && other) return <span className="badge badge-grey stage-other" title={other}>{other}</span>;
  if (stage === "NP") return <span className="badge badge-grey stage-other">{t("jalon.stage_np_short")}</span>;
  return null;
}

/** Small coloured RAG status dot. Pass `decorative` when an adjacent text label
 *  already names the status, so screen readers don't announce it twice. */
export function Dot({ status, decorative }: { status: Rag | "grey"; decorative?: boolean }) {
  const { rag, roadmap } = useI18n();
  // Status conveyed by colour needs a text alternative (colour-blind + SR), unless
  // an adjacent text label already says it (decorative → hidden from the a11y tree).
  if (decorative) return <span className={`dot ${dotClass(status)}`} aria-hidden />;
  const label = status === "grey" ? roadmap("not_started") : rag(status);
  return <span className={`dot ${dotClass(status)}`} role="img" aria-label={label} title={label} />;
}

/** Centered modal dialog with an overlay. */
/** The windows open, innermost last: only the one on top answers Escape and
 *  keeps Tab inside it, so a window opened from another one (a new initiative
 *  from a milestone) does not close or trap its parent. */
const modalStack: number[] = [];
let modalSeq = 0;

export function Modal({ title, onClose, children, footer, width = 560, dirty = false }: {
  title: ReactNode; onClose: () => void; children: ReactNode; footer?: ReactNode; width?: number;
  /** Something was typed: a click beside the window or Escape no longer closes it
   *  (and loses the typing); the explicit buttons still do. */
  dirty?: boolean;
}) {
  const { t } = useI18n();
  const cardRef = useRef<HTMLDivElement>(null);
  const titleId = useId();
  const [stackId] = useState(() => ++modalSeq);
  useEffect(() => {
    modalStack.push(stackId);
    return () => { const i = modalStack.indexOf(stackId); if (i >= 0) modalStack.splice(i, 1); };
  }, [stackId]);
  // Focus moves into the dialog once, when it opens (onto the window, unless a
  // field inside already took it with autoFocus), and goes back to what opened
  // it when it closes (the keyboard user stays where they were). The opener is
  // read during the first render, before any autoFocus moves the focus.
  const openerRef = useRef<HTMLElement | null>(null);
  if (openerRef.current === null && typeof document !== "undefined") openerRef.current = document.activeElement as HTMLElement | null;
  useEffect(() => {
    const opener = openerRef.current;
    if (!cardRef.current?.contains(document.activeElement)) cardRef.current?.focus();
    return () => { if (opener && document.contains(opener)) opener.focus(); };
  }, []);
  // A field that saves on blur loses its typing if the window unmounts while it
  // still has the focus (unmounting fires no blur). Blur it first so that save runs.
  const close = () => {
    const a = document.activeElement;
    if (a instanceof HTMLElement && cardRef.current?.contains(a)) a.blur();
    onClose();
  };
  // Escape closes (unless edited); Tab stays inside the window.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (modalStack[modalStack.length - 1] !== stackId) return;
      if (e.key === "Escape" && !dirty) close();
      if (e.key === "Tab" && cardRef.current) {
        const f = cardRef.current.querySelectorAll<HTMLElement>(
          'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])');
        if (!f.length) return;
        const first = f[0], last = f[f.length - 1];
        if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
        else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose, dirty, stackId]);
  // A click beside the window closes it only when the press also started there: a
  // text selection dragged out of a field and released on the overlay is not one.
  const pressedOnOverlay = useRef(false);
  return (
    <div className="modal-overlay"
         onMouseDown={(e) => { pressedOnOverlay.current = e.target === e.currentTarget; }}
         onClick={(e) => {
           const fromOverlay = pressedOnOverlay.current && e.target === e.currentTarget;
           pressedOnOverlay.current = false;
           if (fromOverlay && !dirty) close();
         }}>
      <div ref={cardRef} className="modal-card" role="dialog" aria-modal="true" aria-labelledby={titleId} tabIndex={-1}
           style={{ maxWidth: `min(${width}px, calc(100vw - 32px))` }} onClick={(e) => e.stopPropagation()}>
        <div className="modal-head">
          <h3 id={titleId} style={{ margin: 0 }}>{title}</h3>
          <button className="btn-ghost btn-sm" onClick={close} aria-label={t("action.close")}>✕</button>
        </div>
        <div className="modal-body">{children}</div>
        {footer && <div className="modal-foot">{footer}</div>}
      </div>
    </div>
  );
}

/** A card whose body collapses behind a clickable header. */
export function Collapsible({
  title,
  subtitle,
  right,
  defaultOpen = false,
  children,
}: {
  title: ReactNode;
  subtitle?: ReactNode;
  right?: ReactNode;
  defaultOpen?: boolean;
  children: ReactNode;
}) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <div className="card collapsible">
      <div
        className="between collapsible-head"
        role="button"
        tabIndex={0}
        aria-expanded={open}
        style={{ cursor: "pointer", alignItems: "center", gap: 10 }}
        onClick={() => setOpen((o) => !o)}
        onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); setOpen((o) => !o); } }}
      >
        <div className="inline" style={{ gap: 10, alignItems: "center" }}>
          <span className="collapsible-caret" style={{ transition: "transform .15s", transform: open ? "rotate(90deg)" : "none", color: "var(--accent)" }}>▸</span>
          <h2 style={{ margin: 0 }}>{title}</h2>
        </div>
        <div className="inline" style={{ gap: 10, alignItems: "center" }} onClick={(e) => e.stopPropagation()}>
          {right}
        </div>
      </div>
      {subtitle && !open && <div className="small muted" style={{ marginTop: 4 }}>{subtitle}</div>}
      {open && <div style={{ marginTop: 14 }}>{children}</div>}
    </div>
  );
}


/** Badge showing how recently something was updated; when `is_stale` it switches
 *  to a muted grey variant with a "stale" suffix to flag data needing a refresh. */
export function FreshnessBadge({ freshness }: { freshness: Freshness }) {
  const { freshness: ft, t } = useI18n();
  const text = ft(freshness);
  if (freshness.is_stale) {
    return (
      <span className="badge badge-grey">
        <span className="dot dot-grey" aria-hidden />
        {text}, {t("fresh.stale_suffix")}
      </span>
    );
  }
  return (
    <span className="badge badge-navy">
      <span className="dot" style={{ background: "var(--accent)" }} aria-hidden />
      {text}
    </span>
  );
}

/** Horizontal progress bar. `pct` is clamped to 0..100; optional `tone` colours
 *  the fill with a RAG class. */
export function ProgressBar({ pct, tone }: { pct: number; tone?: Rag }) {
  const cls = tone ? ragClass(tone) : "";
  return (
    <div className={`progress ${cls}`} role="progressbar" aria-valuemin={0} aria-valuemax={100}
         aria-valuenow={Math.round(Math.max(0, Math.min(100, pct)))}>
      <div style={{ width: `${Math.max(0, Math.min(100, pct))}%` }} />
    </div>
  );
}


/** Inline loading indicator with a polite live region; defaults to a translated
 *  "loading…" label when none is supplied. */
/** Section wrapper used by the reporting editors: title, optional hint + action slot.
 *  Lives here rather than in EntryPage so a section can be written in its own file
 *  without importing the page that renders it. */
export function SectionCard({ title, hint, action, children }: {
  title: ReactNode; hint?: ReactNode; action?: ReactNode; children: ReactNode;
}) {
  return (
    <div className="card">
      <div className="between">
        <h2 style={{ marginBottom: hint ? 2 : 12 }}>{title}</h2>
        {action}
      </div>
      {hint && <div className="small muted" style={{ marginBottom: 10 }}>{hint}</div>}
      {children}
    </div>
  );
}


export function Spinner({ label }: { label?: string }) {
  const { t } = useI18n();
  return <div className="spinner" role="status" aria-live="polite">{label ?? t("common.loading")}</div>;
}

/** Red alert banner for error messages (announced via role="alert"). */
export function ErrorBanner({ message }: { message: string }) {
  return <div className="banner banner-red" role="alert">{message}</div>;
}

/** Shared friendly empty-state card (replaces ad-hoc `.card muted` blocks). */
export function EmptyState({ message }: { message: ReactNode }) {
  return <div className="card muted" style={{ textAlign: "center", padding: 28 }}>{message}</div>;
}
