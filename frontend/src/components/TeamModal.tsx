/**
 * TeamEditor / TeamModal - add, edit and remove the members of one squad.
 *
 * One editor, opened from every place where a squad's team shows up: the squad
 * page, the org chart and "Mes squads". Each field saves on blur/change and the
 * list reloads from the server afterwards. Errors are shown inside the editor:
 * a page banner sits behind the modal overlay, so a failed save used to look like
 * a click that did nothing. Server permissions (deps.can_edit_squad) stay
 * authoritative; callers only decide whether to show the button.
 *
 * A member is added by email, the key to the person's login account: an account
 * of the tribe is linked at once (the tribe's accounts are suggested while typing),
 * otherwise the server links it at the person's first sign-in (backend
 * memberlink). First and last name are optional. Each line says whether it is
 * linked, because that link is what sends the person's leaves to their squad
 * leader and the squad's reports to them.
 */
import { useEffect, useState } from "react";
import { api, errorText } from "../api";
import { useI18n } from "../i18n";
import { Member, SquadDetail } from "../types";
import { useConfig } from "../config";
import RolePicker, { fte } from "./RolePicker";
import { ErrorBanner, Modal, Spinner } from "./ui";
import DirectorySearch, { splitName } from "./DirectorySearch";

/** An account of the squad's tribe that can be picked (GET /api/members/candidates). */
interface Candidate { id: number; display_name: string; email: string; in_squad: boolean }

const looksLikeEmail = (v: string) => /^[^@\s]+@[^@\s]+$/.test(v.trim());
// The share of time stays the raw text typed (it can be cleared to retype it);
// it is read as a number only when the member is added.
const EMPTY_ADD = { email: "", first_name: "", last_name: "", role_title: "", allocation_pct: "100" };
/** A share of time typed in: a whole percentage between 0 and 100, else null. */
const pctOf = (v: string) => { const n = Math.round(Number(v)); return v.trim() !== "" && n >= 0 && n <= 100 ? n : null; };
/** The add row's share of time: left empty it is the full time (100). */
const addPctOf = (v: string) => (v.trim() === "" ? 100 : pctOf(v));

/** Member list with inline edit, "reports to" and an add row. Calls `onChange`
 *  after every successful write so the caller can refresh its own view. */
export function TeamEditor({ squadId, onChange }: { squadId: number; onChange?: () => void }) {
  const { t, lang } = useI18n();
  const roles = useConfig().member_roles ?? [];
  const [members, setMembers] = useState<Member[] | null>(null);
  const [candidates, setCandidates] = useState<Candidate[]>([]);
  const [add, setAdd] = useState(EMPTY_ADD);
  const [error, setError] = useState<string | null>(null);
  const fail = (e: unknown) => setError(errorText(e));

  async function reload() {
    try { setMembers((await api.get<SquadDetail>(`/api/squads/${squadId}`)).members); }
    catch (e) { fail(e); }
    // Suggestions only: without them the email still works.
    api.get<Candidate[]>(`/api/members/candidates?squad_id=${squadId}`).then(setCandidates).catch(() => setCandidates([]));
  }
  useEffect(() => { reload(); }, [squadId]);

  /** True when the write went through. A field whose write failed puts its saved
   *  value back: the list reloads, but an input keeps what was typed. */
  async function run(fn: () => Promise<unknown>): Promise<boolean> {
    setError(null);
    try { await fn(); await reload(); onChange?.(); return true; } catch (e) { fail(e); return false; }
  }
  async function saveField(input: HTMLInputElement, saved: string, fn: () => Promise<unknown>) {
    if (!(await run(fn))) input.value = saved;
  }
  // The member whose removal waits for a second click.
  const [removingMember, setRemovingMember] = useState<number | null>(null);
  async function addMember(userId?: number) {
    // An email links the account; a name alone is enough for someone without one.
    const hasName = !!(add.first_name.trim() || add.last_name.trim());
    if (!userId && !looksLikeEmail(add.email) && !(hasName && !add.email.trim())) return;
    const pct = addPctOf(add.allocation_pct);
    if (pct === null) return;
    await run(async () => {
      await api.post("/api/members", {
        squad_id: squadId,
        ...(userId ? { user_id: userId } : {
          email: add.email.trim() || null,
          first_name: add.first_name.trim() || null,
          last_name: add.last_name.trim() || null,
        }),
        role_title: add.role_title.trim() || null,
        allocation_pct: pct,
      });
      setAdd(EMPTY_ADD);
    });
  }

  if (!members) return error ? <ErrorBanner message={error} /> : <Spinner />;
  // Nobody reports to themselves.
  const managerOptions = (mid: number) => members.filter((m) => m.id !== mid);
  // Accounts matching what is typed (name or email), not already in the team.
  const q = add.email.trim().toLowerCase();
  const suggestions = q.length < 2 ? [] : candidates
    .filter((c) => !c.in_squad && (c.email.toLowerCase().includes(q) || c.display_name.toLowerCase().includes(q)))
    .slice(0, 6);
  const linkState = (m: Member) =>
    m.user_id ? { cls: "badge-green", label: t("team.linked") }
      : m.email ? { cls: "badge-orange", label: t("team.pending") }
        : { cls: "badge-grey", label: t("team.no_email") };

  return (
    <div className="stack" style={{ gap: 8 }}>
      {error && <ErrorBanner message={error} />}
      <div className="small muted">
        {t("admin.members")} ({members.length}){members.length > 0 && <>, {t("team.fte", { n: fte(members, lang) })}</>}
      </div>
      {members.length === 0 && <div className="small muted">{t("squad.no_members")}</div>}
      {members.map((m) => {
        const link = linkState(m);
        return (
          <div key={m.id} className="stack" style={{ gap: 4, paddingBottom: 6, borderBottom: "1px solid var(--line)" }}>
            <div className="row" style={{ gap: 8, alignItems: "flex-end" }}>
              <div style={{ flex: 1, minWidth: 120 }}>
                <label className="small muted">{t("admin.member_name")}</label>
                <input defaultValue={m.full_name}
                       onBlur={(e) => {
                         const input = e.target, v = input.value.trim();
                         if (!v) { input.value = m.full_name; return; }  // a member keeps a name
                         if (v !== m.full_name) saveField(input, m.full_name, () => api.put(`/api/members/${m.id}`, { full_name: v }));
                       }} />
              </div>
              <div style={{ flex: 1, minWidth: 150 }}>
                <label className="small muted">{t("team.email")}</label>
                <input type="email" defaultValue={m.email ?? ""} placeholder={t("team.email_ph")}
                       onBlur={(e) => {
                         const input = e.target, v = input.value.trim().toLowerCase();
                         if (v === (m.email ?? "")) return;
                         if (v && !looksLikeEmail(v)) { input.value = m.email ?? ""; return; }
                         saveField(input, m.email ?? "", () => api.put(`/api/members/${m.id}`, { email: v || null }));
                       }} />
              </div>
              <div style={{ flex: 1, minWidth: 130 }}>
                <label className="small muted">{t("admin.member_role")}</label>
                <RolePicker value={m.role_title} ariaLabel={t("admin.member_role")}
                            onCommit={(v) => run(() => api.put(`/api/members/${m.id}`, { role_title: v }))} />
              </div>
              <div style={{ width: 80 }}>
                <label className="small muted" title={t("team.allocation_hint")}>{t("team.allocation")}</label>
                <input type="number" min={0} max={100} step={5} defaultValue={m.allocation_pct ?? 100}
                       aria-label={t("team.allocation")}
                       onBlur={(e) => {
                         const input = e.target, saved = String(m.allocation_pct ?? 100), v = pctOf(input.value);
                         if (v === null) { input.value = saved; return; }
                         if (String(v) !== saved) saveField(input, saved, () => api.put(`/api/members/${m.id}`, { allocation_pct: v }));
                       }} />
              </div>
              <div style={{ width: 130 }}>
                <label className="small muted">{t("mysquad.reports_to")}</label>
                <select className="w-auto" value={m.manager_id ?? ""}
                        onChange={(e) => run(() => api.put(`/api/members/${m.id}`, { manager_id: e.target.value ? Number(e.target.value) : null }))}>
                  <option value="">-</option>
                  {managerOptions(m.id).map((mm) => <option key={mm.id} value={mm.id}>{mm.full_name}</option>)}
                </select>
              </div>
              {removingMember === m.id ? (
                <span className="inline" style={{ gap: 4 }}>
                  <button className="btn-danger btn-sm" onClick={() => { setRemovingMember(null); run(() => api.del(`/api/members/${m.id}`)); }}>{t("action.delete")}</button>
                  <button className="btn-ghost btn-sm" onClick={() => setRemovingMember(null)}>{t("action.cancel")}</button>
                </span>
              ) : (
                <button className="btn-ghost btn-sm" aria-label={t("action.delete")} onClick={() => setRemovingMember(m.id)}>✕</button>
              )}
            </div>
            <div><span className={`badge ${link.cls}`}>{link.label}</span></div>
          </div>
        );
      })}

      <form className="stack" style={{ gap: 6, marginTop: 6, paddingTop: 4 }}
            onSubmit={(e) => { e.preventDefault(); addMember(); }}>
        <label className="small strong">{t("mysquad.add_member")}</label>
        <div className="small muted">{t("team.add_hint")}</div>
        {/* The corporate directory, when one is configured, fills the row below. */}
        <DirectorySearch onPick={(p) => {
          const { first, last } = splitName(p);
          // The directory's job title only pre-fills a role of the list: free titles
          // would undo the point of the list.
          const listed = roles.find((r) => r.toLowerCase() === (p.title ?? "").trim().toLowerCase());
          setAdd({ ...add, email: p.email, first_name: first, last_name: last, role_title: add.role_title || listed || "" });
        }} />
        <div className="row" style={{ gap: 8, alignItems: "flex-end" }}>
          <div style={{ flex: 2, minWidth: 180, position: "relative" }}>
            <input type="text" inputMode="email" autoComplete="off" placeholder={t("team.email_ph")}
                   aria-label={t("team.email")} value={add.email}
                   onChange={(e) => setAdd({ ...add, email: e.target.value })} />
            {suggestions.length > 0 && (
              <div className="card" style={{ position: "absolute", zIndex: 5, left: 0, right: 0, marginTop: 2, padding: 4 }}>
                <div className="small muted" style={{ padding: "2px 6px" }}>{t("team.suggestions")}</div>
                {suggestions.map((c) => (
                  <button type="button" key={c.id} className="btn-ghost btn-sm"
                          style={{ display: "block", width: "100%", textAlign: "left" }}
                          onClick={() => addMember(c.id)}>
                    {c.display_name} <span className="muted">({c.email})</span>
                  </button>
                ))}
              </div>
            )}
          </div>
          <div style={{ flex: 1, minWidth: 100 }}>
            <input placeholder={t("team.first_name")} aria-label={t("team.first_name")} value={add.first_name}
                   onChange={(e) => setAdd({ ...add, first_name: e.target.value })} />
          </div>
          <div style={{ flex: 1, minWidth: 100 }}>
            <input placeholder={t("team.last_name")} aria-label={t("team.last_name")} value={add.last_name}
                   onChange={(e) => setAdd({ ...add, last_name: e.target.value })} />
          </div>
          <div style={{ flex: 1, minWidth: 130 }}>
            <RolePicker value={add.role_title} ariaLabel={t("admin.member_role")}
                        onCommit={(v) => setAdd((a) => ({ ...a, role_title: v ?? "" }))} />
          </div>
          {/* Un nombre seul, sans libelle, ne disait pas ce qu'il mesurait. */}
          <label className="inline small" style={{ gap: 4, whiteSpace: "nowrap" }} title={t("team.allocation_hint")}>
            {t("team.allocation_add")}
            <input type="number" min={0} max={100} step={5} value={add.allocation_pct} style={{ width: 64 }}
                   aria-label={t("team.allocation")}
                   onChange={(e) => setAdd({ ...add, allocation_pct: e.target.value })} />
            %
          </label>
          <button type="submit" className="btn-sm"
                  disabled={addPctOf(add.allocation_pct) === null
                    || !(looksLikeEmail(add.email) || (!add.email.trim() && (add.first_name.trim() || add.last_name.trim())))}>
            {t("admin.add")}
          </button>
        </div>
      </form>
    </div>
  );
}

/** The squad's team, in a window of its own: the same presentation as the squad's
 *  set-up window (name in the header, a titled block, the autosave said in the
 *  footer). Opened from My squads and from the org chart. */
export function TeamModal({ squadId, squadName, onClose, onChange }: {
  squadId: number; squadName: string; onClose: () => void; onChange?: () => void;
}) {
  const { t } = useI18n();
  return (
    <Modal width={1100} onClose={onClose}
           title={
             <span className="sq-title">
               <span>{squadName}</span>
               <span className="sq-title-sub">{t("mysquad.manage_team")}</span>
             </span>
           }
           footer={
             <div className="between" style={{ width: "100%", alignItems: "center" }}>
               <span className="small muted">{t("mysquads.autosave")}</span>
               <button className="btn-sm" onClick={onClose}>{t("action.close")}</button>
             </div>
           }>
      <div className="sq-panel">
        <div className="sq-panel-head">
          <h3>{t("mysquads.step.team")}</h3>
          <p>{t("mysquads.stepd.team")}</p>
        </div>
        <div className="sq-section"><TeamEditor squadId={squadId} onChange={onChange} /></div>
      </div>
    </Modal>
  );
}
