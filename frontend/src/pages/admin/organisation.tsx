/**
 * Administration > Organisation: tribes, squads, users and personas.
 *
 * The panels that describe WHO is in the organisation and what they may do.
 * Several render editable rows inside tables, where the column header is the
 * visible label and the control carries it as `aria-label`.
 */
import { invalidatePeople } from "../../components/usePeople";
import DirectorySearch from "../../components/DirectorySearch";
import { Fragment, useEffect, useState } from "react";
import { api } from "../../api";
import { useI18n } from "../../i18n";
import { useModule } from "../../config";
import { Permissions, Persona, Role, Squad, Tribe, User } from "../../types";
import { ErrorBanner } from "../../components/ui";
import { ADMIN_TABS_BY_ROLE, ALL_ROLES } from "../../perms";
import { ADMIN_GROUPS, TAB_LABEL } from "./tabs";

import { useErr, useLoadState } from "./shared";
import { useAuth } from "../../auth";
import { Sorted, SortTh } from "../../components/tableView";

/** Admin > Squads: the table of the squads, one row each, to see and change at a
 *  glance who leads them. Name, tribe (admin), squad leader, co-leaders,
 *  contributors, order; create; delete, confirmed on the row. Everything else
 *  about a squad (team, budget, committees) is in "My squads". */
export function SquadsAdmin({ perms }: { perms: Permissions }) {
  const { t } = useI18n();
  const isAdmin = perms.role === "admin";
  const [squads, setSquads] = useState<Squad[]>([]);
  const [users, setUsers] = useState<User[]>([]);
  const [tribes, setTribes] = useState<Tribe[]>([]);
  const { error, wrap } = useErr();
  const [form, setForm] = useState({ name: "", leader_user_id: "", tribe_id: isAdmin ? "" : String(perms.tribe_id ?? "") });
  // The row whose deletion waits for a second click.
  const [deleting, setDeleting] = useState<number | null>(null);
  // No access to the accounts: people cannot be picked here (said above the table).
  const [noPeople, setNoPeople] = useState(false);

  async function load() {
    // Each list on its own: without the Accounts tab the user list is refused,
    // and the squads must still show.
    const [sq, us, tr] = await Promise.allSettled([
      api.get<Squad[]>("/api/squads"), api.get<User[]>("/api/admin/users"), api.get<Tribe[]>("/api/tribes"),
    ]);
    if (sq.status === "fulfilled") setSquads(sq.value);
    else await wrap(() => Promise.reject(sq.reason));
    if (us.status === "fulfilled") setUsers(us.value);
    setNoPeople(us.status === "rejected");
    if (tr.status === "fulfilled") setTribes(isAdmin ? tr.value : tr.value.filter((x) => x.id === perms.tribe_id));
  }
  useEffect(() => { load(); }, []);

  // Anyone active may be named leader (the server promotes a member or a contributor).
  const leaders = users.filter((u) => u.status !== "disabled");
  const tribeName = (id: number) => tribes.find((tr) => tr.id === id)?.name || "-";
  // People of the squad's tribe: the only ones a co-leader or contributor may be.
  const ofTribe = (s: Squad) => users.filter((u) => u.tribe_id === s.tribe_id && u.status !== "disabled");

  async function create() {
    await wrap(async () => {
      await api.post("/api/squads", {
        name: form.name,
        tribe_id: form.tribe_id ? Number(form.tribe_id) : null,
        leader_user_id: form.leader_user_id ? Number(form.leader_user_id) : null,
      });
      setForm({ name: "", leader_user_id: "", tribe_id: isAdmin ? "" : String(perms.tribe_id ?? "") });
      await load();
    });
  }
  /** True when the change was saved. */
  async function update(s: Squad, patch: Record<string, unknown>) {
    return !!(await wrap(async () => {
      await api.put(`/api/squads/${s.id}`, patch);
      await load();
      return true;
    }));
  }
  // A typed value the server refused goes back to the saved one, so the field
  // does not show a name or an order that was never kept.
  const saveField = (el: HTMLInputElement, saved: string, s: Squad, patch: Record<string, unknown>) =>
    update(s, patch).then((ok) => { if (!ok) el.value = saved; });
  async function remove(s: Squad) {
    await wrap(async () => {
      await api.del(`/api/squads/${s.id}`);
      setDeleting(null);
      await load();
    });
  }

  return (
    <div className="stack">
      {error && <ErrorBanner message={error} />}
      {noPeople && <div className="banner small">{t("admin.squads_no_accounts")}</div>}
      <div className="card" style={{ padding: 0, overflowX: "auto" }}>
        <Sorted storageKey="admin.squads" rows={squads} cols={[{ key: "name", value: (s: Squad) => s.name }, { key: "tribe", value: (s: Squad) => tribeName(s.tribe_id) }, { key: "leader", value: (s: Squad) => users.find((u) => u.id === s.leader_user_id)?.display_name ?? "" }, { key: "order", value: (s: Squad) => s.display_order }]} defaultSort="order">{(v) => (
        <table className="admin-squads-table">
          <thead>
            <tr>
              <SortTh view={v} col="name">{t("admin.squad")}</SortTh>
              <SortTh view={v} col="tribe">{t("admin.tribe")}</SortTh>
              <SortTh view={v} col="leader">{t("squad.squad_leader")}</SortTh>
              <th>{t("squad.co_leaders")}</th>
              <th>{t("squad.contributors")}</th>
              <SortTh view={v} col="order">{t("admin.order")}</SortTh>
              <th />
            </tr>
          </thead>
          <tbody>
            {v.rows.map((s) => (
              <tr key={s.id}>
                <td className="strong">
                  <input key={`name-${s.name}`} aria-label={t("admin.squad")} defaultValue={s.name}
                         onBlur={(e) => {
                           const v = e.target.value.trim();
                           if (!v) e.target.value = s.name;  // a squad keeps a name
                           else if (v !== s.name) saveField(e.target, s.name, s, { name: v });
                         }} />
                </td>
                <td>
                  {isAdmin ? (
                    <select className="w-auto" aria-label={t("admin.tribe")} value={s.tribe_id} onChange={(e) => update(s, { tribe_id: Number(e.target.value) })}>
                      {tribes.map((tr) => (<option key={tr.id} value={tr.id}>{tr.name}</option>))}
                    </select>
                  ) : (
                    <span className="muted">{tribeName(s.tribe_id)}</span>
                  )}
                </td>
                <td>
                  <select className="w-auto" aria-label={t("squad.squad_leader")} value={s.leader_user_id ?? ""}
                          onChange={(e) => update(s, { leader_user_id: e.target.value ? Number(e.target.value) : null })}>
                    <option value="">-</option>
                    {leaders.filter((u) => isAdmin || u.tribe_id === s.tribe_id || u.id === s.leader_user_id)
                      .map((u) => <option key={u.id} value={u.id}>{u.display_name}</option>)}
                  </select>
                </td>
                <td>
                  <PeopleCell label={t("squad.co_leaders")} all={users} people={ofTribe(s).filter((u) => u.id !== s.leader_user_id)}
                              value={s.co_leader_user_ids ?? []}
                              onChange={(v) => update(s, { co_leader_user_ids: v })} />
                </td>
                <td>
                  <PeopleCell label={t("squad.contributors")} all={users}
                              people={ofTribe(s).filter((u) => u.id !== s.leader_user_id && !(s.co_leader_user_ids ?? []).includes(u.id))}
                              value={s.contributor_user_ids ?? []}
                              onChange={(v) => update(s, { contributor_user_ids: v })} />
                </td>
                <td style={{ width: 90 }}>
                  <input key={`order-${s.display_order}`} type="number" aria-label={t("admin.order")} defaultValue={s.display_order}
                         onBlur={(e) => Number(e.target.value) !== s.display_order && saveField(e.target, String(s.display_order), s, { display_order: Number(e.target.value) })} />
                </td>
                <td style={{ textAlign: "right", whiteSpace: "nowrap" }}>
                  {deleting === s.id ? (
                    <span className="inline" style={{ gap: 6 }}>
                      <span className="small">{t("mysquads.del_confirm")}</span>
                      <button className="btn-danger btn-sm" onClick={() => remove(s)}>{t("action.delete")}</button>
                      <button className="btn-secondary btn-sm" onClick={() => setDeleting(null)}>{t("action.cancel")}</button>
                    </span>
                  ) : (
                    <button className="btn-danger btn-sm" onClick={() => setDeleting(s.id)}>{t("action.delete")}</button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        )}</Sorted>
      </div>

      <div className="card">
        <h3>{t("mysquads.new")}</h3>
        <div className="row" style={{ alignItems: "flex-end" }}>
          <div style={{ width: 200 }}>
            <label htmlFor="new-squad-name">{t("admin.name")}</label>
            <input id="new-squad-name" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
          </div>
          {isAdmin && (
            <div style={{ width: 200 }}>
              <label htmlFor="new-squad-tribe">{t("admin.tribe")}</label>
              <select id="new-squad-tribe" value={form.tribe_id} onChange={(e) => {
                const tid = e.target.value;
                // A leader of another tribe is no longer offered: keep them only if still in the list,
                // otherwise the squad was created with a leader the screen showed as "-".
                const stays = leaders.some((u) => String(u.id) === String(form.leader_user_id)
                  && (u.tribe_id == null || !tid || String(u.tribe_id) === tid));
                setForm({ ...form, tribe_id: tid, leader_user_id: stays ? form.leader_user_id : "" });
              }}>
                <option value="">-</option>
                {tribes.map((tr) => (<option key={tr.id} value={tr.id}>{tr.name}</option>))}
              </select>
            </div>
          )}
          <div style={{ width: 200 }}>
            <label htmlFor="new-squad-leader">{t("squad.squad_leader")}</label>
            <select id="new-squad-leader" value={form.leader_user_id} onChange={(e) => setForm({ ...form, leader_user_id: e.target.value })}>
              <option value="">-</option>
              {leaders.filter((u) => !form.tribe_id || u.tribe_id == null || String(u.tribe_id) === String(form.tribe_id)).map((u) => <option key={u.id} value={u.id}>{u.display_name}</option>)}
            </select>
          </div>
          <button onClick={create} disabled={!form.name.trim() || !form.tribe_id}>
            {t("admin.create")}
          </button>
        </div>
      </div>
    </div>
  );
}

/** People in a table cell: who is there (with a remove cross) and a list to add one. */
function PeopleCell({ label, people, all, value, onChange }: {
  label: string; people: User[]; value: number[]; onChange: (v: number[]) => void;
  /** Every account, to name someone already chosen who is no longer offered
   *  (moved to another tribe, disabled): they showed as "#42". */
  all?: User[];
}) {
  const { t } = useI18n();
  const name = (id: number) => (people.find((u) => u.id === id) ?? all?.find((u) => u.id === id))?.display_name ?? `#${id}`;
  const left = people.filter((u) => !value.includes(u.id));
  return (
    <div className="stack" style={{ gap: 4, minWidth: 0 }}>
      {value.length > 0 && (
        <div className="inline" style={{ gap: 4, flexWrap: "wrap" }}>
          {value.map((id) => (
            <span key={id} className="badge badge-navy">
              {name(id)}{" "}
              <button type="button" className="btn-ghost btn-sm" style={{ padding: 0, minHeight: 0 }}
                      aria-label={`${t("action.delete")} ${name(id)}`}
                      onClick={() => onChange(value.filter((x) => x !== id))}>×</button>
            </span>
          ))}
        </div>
      )}
      {left.length > 0 && (
        <select className="w-auto" aria-label={`${label} : ${t("admin.add")}`} value=""
                onChange={(e) => e.target.value && onChange([...value, Number(e.target.value)])}>
          <option value="">{t("admin.add")}…</option>
          {left.map((u) => <option key={u.id} value={u.id}>{u.display_name}</option>)}
        </select>
      )}
    </div>
  );
}


/** Admin > Users: list/create/update/delete users and reset passwords. A
 *  non-admin manager may only act on users whose role is within their grant
 *  (`assignable_roles`) and is scoped to their tribe; break-glass accounts are
 *  never editable here. Custom persona labels decorate the role dropdowns. */
export function UsersAdmin({ perms }: { perms: Permissions }) {
  const { t, role: roleLabel, formatDateTime } = useI18n();
  const isAdmin = perms.role === "admin";
  // Roles this manager may assign (falls back to all roles for a full admin).
  const roleOptions = perms.assignable_roles.length ? perms.assignable_roles : ALL_ROLES;
  const [users, setUsers] = useState<User[]>([]);
  const [tribes, setTribes] = useState<Tribe[]>([]);
  const [personaLabels, setPersonaLabels] = useState<Record<string, string>>({});
  const labelFor = (key: string) => personaLabels[key] ?? roleLabel(key);
  // Steerco leaders (ADR 0018), by user id: a designation shown as a badge, set in
  // the Steerco menu. Empty while the module is off.
  const steercoOn = useModule()("steerco");
  const [steercoLeads, setSteercoLeads] = useState<Record<string, string[]>>({});
  useEffect(() => {
    if (steercoOn) api.get<Record<string, string[]>>("/api/steerco/leaders/badges").then(setSteercoLeads).catch(() => {});
  }, [steercoOn]);
  const { error, wrap } = useErr();
  const [form, setForm] = useState({
    email: "", display_name: "", role: roleOptions[roleOptions.length - 1] as Role,
    password: "", tribe_id: isAdmin ? "" : String(perms.tribe_id ?? ""),
  });

  async function load() {
    setUsers(await api.get<User[]>("/api/admin/users"));
    const allTribes = await api.get<Tribe[]>("/api/tribes");
    setTribes(isAdmin ? allTribes : allTribes.filter((tr) => tr.id === perms.tribe_id));
    if (isAdmin) {
      // Custom persona labels for the role dropdowns.
      try {
        const out = await api.get<{ personas: Persona[] }>("/api/admin/personas");
        setPersonaLabels(Object.fromEntries(out.personas.filter((p) => !p.builtin).map((p) => [p.key, p.label])));
      } catch { /* ignore */ }
    }
  }
  useEffect(() => {
    load();
  }, []);

  // A non-admin manager may only act on users whose role is within their grant.
  const canManage = (u: User) => !u.is_break_glass && (isAdmin || roleOptions.includes(u.role));

  async function create() {
    await wrap(async () => {
      await api.post("/api/admin/users", {
        email: form.email, display_name: form.display_name, role: form.role,
        tribe_id: form.tribe_id ? Number(form.tribe_id) : (isAdmin ? null : perms.tribe_id),
        password: isAdmin ? form.password || null : null,
      });
      invalidatePeople();   // the new account is offered in the pickers at once
      setForm({ email: "", display_name: "", role: roleOptions[roleOptions.length - 1] as Role, password: "", tribe_id: isAdmin ? "" : String(perms.tribe_id ?? "") });
      await load();
    });
  }
  /** True when the change was saved. */
  async function update(u: User, patch: any) {
    return !!(await wrap(async () => {
      await api.put(`/api/admin/users/${u.id}`, patch);
      invalidatePeople();
      await load();
      return true;
    }));
  }
  async function remove(u: User) {
    await wrap(async () => {
      await api.del(`/api/admin/users/${u.id}`);
      invalidatePeople();
      setDeletingUser(null);
      await load();
    });
  }
  // The account whose deletion waits for a second click, with what it leads.
  const [deletingUser, setDeletingUser] = useState<number | null>(null);
  const [ledNames, setLedNames] = useState<Record<number, string[]>>({});
  useEffect(() => {
    api.get<Squad[]>("/api/squads").then((sq) => {
      const m: Record<number, string[]> = {};
      for (const s of sq) {
        for (const id of [s.leader_user_id, ...(s.co_leader_user_ids ?? [])]) {
          if (id) (m[id] = m[id] ?? []).push(s.name);
        }
      }
      setLedNames(m);
    }).catch(() => {});
  }, []);
  // Setting another account's password is the administrator's (the server refuses
  // anyone else); everyone may set their own.
  const { user: me } = useAuth();
  const canSetPassword = (u: User) => isAdmin || u.id === me?.id;
  // The row whose new password is being typed, in the row itself (no browser prompt).
  const [pwFor, setPwFor] = useState<number | null>(null);
  const [pw, setPw] = useState("");
  const openPassword = (u: User) => { setPwFor(u.id); setPw(""); };
  async function savePassword(u: User) {
    if (!pw) return;
    // An SSO account gets a local password only once that is confirmed: the
    // button then says so, and the server is told it was.
    const sso = !!(u as User & { auth_subject?: string | null }).auth_subject;
    const ok = await update(u, { password: pw, ...(sso ? { allow_local_password: true } : {}) });
    if (ok) { setPwFor(null); setPw(""); }
  }

  return (
    <div className="stack">
      {error && <ErrorBanner message={error} />}
      <div className="card" style={{ padding: 0, overflowX: "auto" }}>
<Sorted storageKey="admin.users" rows={users} cols={[{ key: "name", value: (u: any) => u.display_name }, { key: "email", value: (u: any) => u.email }, { key: "role", value: (u: any) => u.role }, { key: "tribe", value: (u: any) => tribes.find((x) => x.id === u.tribe_id)?.name ?? "" }, { key: "login", value: (u: any) => u.last_login_at || "" }]}>{(v) => (
        <table>
          <thead>
            <tr>
              <SortTh view={v} col="name">{t("admin.user")}</SortTh>
              <SortTh view={v} col="email">{t("admin.email")}</SortTh>
              <SortTh view={v} col="role">{t("admin.role")}</SortTh>
              <SortTh view={v} col="tribe">{t("admin.tribe")}</SortTh>
              <SortTh view={v} col="login">{t("admin.last_login")}</SortTh>
              <th />
            </tr>
          </thead>
          <tbody>
            {v.rows.map((u) => (
              <tr key={u.id}>
                <td className="strong">
                  {canManage(u) ? (
                    // The name every screen and document shows: corrected here
                    // when the identity provider gave none.
                    <input key={`${u.id}-${u.display_name}`} className="w-auto" aria-label={t("admin.user")}
                           defaultValue={u.display_name}
                           onBlur={(e) => {
                             const v = e.target.value.trim();
                             if (v && v !== u.display_name) update(u, { display_name: v });
                             else e.target.value = u.display_name;
                           }}
                           onKeyDown={(e) => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); }} />
                  ) : u.display_name}
                  {u.is_break_glass && <span className="badge badge-orange" style={{ marginLeft: 8 }}>{t("admin.breakglass")}</span>}
                  {steercoLeads[String(u.id)] && (
                    <span className="badge badge-navy" style={{ marginLeft: 8 }} title={steercoLeads[String(u.id)].join(", ")}>
                      {t("steerco.leaders.badge")}
                    </span>
                  )}
                </td>
                <td>{u.email}</td>
                <td>
                  <select className="w-auto" aria-label={t("admin.role")} value={u.role} disabled={!canManage(u)} onChange={(e) => update(u, { role: e.target.value as Role })}>
                    {(isAdmin ? roleOptions : Array.from(new Set([u.role, ...roleOptions]))).map((r) => (
                      <option key={r} value={r}>
                        {labelFor(r)}
                      </option>
                    ))}
                  </select>
                </td>
                <td>
                  {isAdmin ? (
                    <select className="w-auto" aria-label={t("admin.tribe")} value={u.tribe_id ?? ""} onChange={(e) => update(u, { tribe_id: e.target.value ? Number(e.target.value) : null })}>
                      <option value="">{t("admin.no_tribe")}</option>
                      {tribes.map((tr) => (<option key={tr.id} value={tr.id}>{tr.name}</option>))}
                    </select>
                  ) : (
                    <span className="muted">{tribes.find((tr) => tr.id === u.tribe_id)?.name ?? "-"}</span>
                  )}
                </td>
                <td className="muted">{formatDateTime(u.last_login_at)}</td>
                <td style={{ textAlign: "right", whiteSpace: "nowrap" }}>
                  {canManage(u) && canSetPassword(u) && (pwFor === u.id ? (
                    <span className="inline" style={{ gap: 6, flexWrap: "wrap", justifyContent: "flex-end", marginRight: 6 }}>
                      {(u as User & { auth_subject?: string | null }).auth_subject && (
                        <span className="small">{t("admin.password_sso_note")}</span>
                      )}
                      <input type="password" className="w-auto" autoFocus autoComplete="new-password"
                             aria-label={`${t("admin.password")}${t("common.colon")}${u.display_name}`}
                             value={pw} onChange={(e) => setPw(e.target.value)}
                             onKeyDown={(e) => { if (e.key === "Enter") savePassword(u); if (e.key === "Escape") setPwFor(null); }} />
                      <button className="btn-sm" disabled={!pw} onClick={() => savePassword(u)}>
                        {(u as User & { auth_subject?: string | null }).auth_subject ? t("admin.password_sso_confirm") : t("action.save")}
                      </button>
                      <button className="btn-ghost btn-sm" onClick={() => setPwFor(null)}>{t("action.cancel")}</button>
                    </span>
                  ) : (
                    <button className="btn-secondary btn-sm" onClick={() => openPassword(u)} style={{ marginRight: 6 }}>
                      {t("admin.password")}
                    </button>
                  ))}
                  {canManage(u) && (deletingUser === u.id ? (
                      <span className="inline" style={{ gap: 6, flexWrap: "wrap" }}>
                        <span className="small">{(ledNames[u.id]?.length ? t("admin.user_delete_leads", { squads: ledNames[u.id].join(", ") }) + " " : "") + t("admin.user_delete_confirm")}</span>
                        <button className="btn-danger btn-sm" onClick={() => remove(u)}>{t("action.delete")}</button>
                        <button className="btn-ghost btn-sm" onClick={() => setDeletingUser(null)}>{t("action.cancel")}</button>
                      </span>
                    ) : (
                      <button className="btn-danger btn-sm" onClick={() => setDeletingUser(u.id)}>
                      {t("action.delete")}
                    </button>
                  ))}
                </td>
              </tr>
            ))}
            {users.length === 0 && (
              <tr><td colSpan={6} className="muted" style={{ textAlign: "center", padding: 20 }}>{t("admin.no_users")}</td></tr>
            )}
          </tbody>
        </table>
)}</Sorted>
      </div>

      <div className="card">
        <h3>{t("admin.new_user")}</h3>
        {/* The corporate directory, when one is configured, fills name and email. */}
        <div style={{ maxWidth: 420, marginBottom: 8 }}>
          <DirectorySearch onPick={(p) => setForm({ ...form, display_name: p.name, email: p.email })} />
        </div>
        <div className="row" style={{ alignItems: "flex-end" }}>
          <div style={{ width: 180 }}>
            <label htmlFor="nu-name">{t("admin.name")}</label>
            <input id="nu-name" value={form.display_name} onChange={(e) => setForm({ ...form, display_name: e.target.value })} />
          </div>
          <div style={{ width: 200 }}>
            <label htmlFor="nu-email">{t("admin.email")}</label>
            <input id="nu-email" type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
          </div>
          <div style={{ width: 150 }}>
            <label htmlFor="nu-role">{t("admin.role")}</label>
            <select id="nu-role" value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value as Role })}>
              {roleOptions.map((r) => (
                <option key={r} value={r}>
                  {labelFor(r)}
                </option>
              ))}
            </select>
          </div>
          {isAdmin && (
            <div style={{ width: 160 }}>
              <label htmlFor="nu-tribe">{t("admin.tribe")}</label>
              <select id="nu-tribe" value={form.tribe_id} onChange={(e) => setForm({ ...form, tribe_id: e.target.value })}>
                <option value="">{t("admin.no_tribe")}</option>
                {tribes.map((tr) => (<option key={tr.id} value={tr.id}>{tr.name}</option>))}
              </select>
            </div>
          )}
          {/* A local password is the administrator's to give (the server refuses it from anyone else). */}
          {isAdmin && (
            <div style={{ width: 150 }}>
              <label htmlFor="nu-pass">{t("admin.password_local")}</label>
              <input id="nu-pass" type="password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} />
            </div>
          )}
          <button onClick={create} disabled={!form.email.trim() || !form.display_name.trim()}>
            {t("admin.create")}
          </button>
        </div>
      </div>
    </div>
  );
}


const PERSONA_OPEN_KEY = "personas.open_groups";

// Personas & permissions: a single matrix of persona × section-access toggles,
// plus custom persona creation. Mirrors Admin → Modules wiring.
/** Admin > Personas: the persona x capability matrix. Built-in roles show a fixed
 *  label; custom personas are renameable and deletable. The "admin" persona is
 *  locked all-on (superuser). Saving persists the whole set. Admin only. */
export function PersonasAdmin() {
  const { t, role: roleLabel } = useI18n();
  const [caps, setCaps] = useState<string[]>([]);
  const [tabs, setTabs] = useState<string[]>([]);
  // Tabs that are the whole administration by nature (SSO, trusted authorities):
  // shown, but only the administrator's.
  const [adminOnly, setAdminOnly] = useState<Set<string>>(new Set());
  const [personas, setPersonas] = useState<Persona[]>([]);
  const [newLabel, setNewLabel] = useState("");
  const [saved, setSaved] = useState(false);
  const { error, wrap } = useErr();
  // Les familles d'administration ouvertes. Repliees par defaut: la partie
  // administration est la plus longue du tableau et la moins souvent touchee.
  const [open, setOpen] = useState<Set<string>>(() => {
    try { return new Set(JSON.parse(localStorage.getItem(PERSONA_OPEN_KEY) || "[]")); } catch { return new Set(); }
  });
  const remember = (next: Set<string>) => {
    setOpen(next);
    try { localStorage.setItem(PERSONA_OPEN_KEY, JSON.stringify([...next])); } catch { /* private mode */ }
  };
  const toggleGroup = (k: string) => {
    const next = new Set(open);
    if (next.has(k)) next.delete(k); else next.add(k);
    remember(next);
  };

  type Out = { capabilities: string[]; admin_tab_options: string[]; admin_only_tabs?: string[]; personas: Persona[] };
  function apply(out: Out) {
    setCaps(out.capabilities); setTabs(out.admin_tab_options ?? []); setPersonas(out.personas);
    setAdminOnly(new Set(out.admin_only_tabs ?? []));
  }
  async function load() {
    const out = await wrap(() => api.get<Out>("/api/admin/personas"));
    if (out) apply(out);
  }
  useEffect(() => { load(); }, []);

  const setCap = (key: string, cap: string, val: boolean) =>
    setPersonas((ps) => ps.map((p) => (p.key === key ? { ...p, caps: { ...p.caps, [cap]: val } } : p)));
  const setTab = (key: string, tab: string, val: boolean) =>
    setPersonas((ps) => ps.map((p) => (p.key === key
      ? { ...p, admin_tabs: val ? [...(p.admin_tabs ?? []), tab] : (p.admin_tabs ?? []).filter((x) => x !== tab) } : p)));
  const setLabel = (key: string, label: string) =>
    setPersonas((ps) => ps.map((p) => (p.key === key ? { ...p, label } : p)));
  const removePersona = (key: string) => setPersonas((ps) => ps.filter((p) => p.key !== key));
  function addPersona() {
    if (!newLabel.trim()) return;
    setPersonas((ps) => [...ps, { key: newLabel.trim(), label: newLabel.trim(), builtin: false,
      caps: Object.fromEntries(caps.map((c) => [c, false])), admin_tabs: [] }]);
    setNewLabel("");
  }
  async function save() {
    const out = await wrap(() => api.put<Out>("/api/admin/personas", { personas }));
    if (out) { apply(out); setSaved(true); setTimeout(() => setSaved(false), 1500); }
  }

  // One table: a row per option, grouped like the menus (the app sections, then
  // the four families of Administration), a column per persona. Everything is the
  // admin's choice; only the administrator's own column is locked, so nobody can
  // lock the application out of its own settings.
  const who = (p: Persona) => (p.builtin ? roleLabel(p.key) : p.label);
  const adminHas = new Set(ADMIN_TABS_BY_ROLE.admin);
  const groups = ADMIN_GROUPS
    .map((g) => ({ titleKey: g.titleKey, items: g.items.filter((k) => tabs.includes(k)) }))
    .filter((g) => g.items.length > 0);
  const cols = personas.length + 1;

  const cell = (p: Persona, checked: boolean, onChange: (v: boolean) => void, label: string, lockedValue?: boolean) =>
    lockedValue === undefined ? (
      <input type="checkbox" checked={checked} aria-label={`${who(p)}, ${label}`}
             onChange={(e) => onChange(e.target.checked)} />
    ) : lockedValue ? (
      <input type="checkbox" checked disabled aria-label={`${who(p)}, ${label}`} />
    ) : <span className="muted" title={t("personas.not_applicable")}>-</span>;

  // What a persona holds in a family, shown on the folded row: "3/6".
  const held = (p: Persona, items: string[]) => {
    if (p.key === "admin") return items.filter((k) => adminHas.has(k)).length;
    return items.filter((k) => !adminOnly.has(k) && (p.admin_tabs ?? []).includes(k)).length;
  };

  return (
    <div className="stack" style={{ gap: 14, maxWidth: 980 }}>
      {error && <ErrorBanner message={error} />}
      <div className="banner">{t("personas.intro")}</div>
      {/* No overflow wrapper here: it would become the scroll box and the header
          would stop sticking under the top bar while the page scrolls. */}
      <div className="persona-card">
        <table className="persona-matrix persona-matrix--rows">
          <thead>
            <tr>
              <th style={{ textAlign: "left" }}>{t("personas.col_option")}</th>
              {personas.map((p) => (
                <th key={p.key}>
                  {p.builtin ? <span className="persona-head">{who(p)}</span> : (
                    <span className="inline" style={{ gap: 4, justifyContent: "center" }}>
                      <input style={{ width: 110 }} aria-label={t("a11y.persona_label")} value={p.label}
                             onChange={(e) => setLabel(p.key, e.target.value)} />
                      <button className="btn-ghost btn-sm" title={t("action.delete")}
                              aria-label={`${t("action.delete")} ${p.label}`}
                              onClick={() => removePersona(p.key)}>✕</button>
                    </span>
                  )}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {/* Premiere partie: ce que chacun voit dans l'application. */}
            <tr className="persona-section-row persona-section-app">
              <th colSpan={cols}>
                <span className="persona-section-title">{t("personas.group_sections")}</span>
                <span className="persona-section-sub">{t("personas.section_app_hint")}</span>
              </th>
            </tr>
            {caps.map((c) => (
              <tr key={c}>
                <td className="persona-option">{t(`cap.${c}`)}</td>
                {personas.map((p) => (
                  <td key={p.key}>
                    {cell(p, !!p.caps[c], (v) => setCap(p.key, c, v), t(`cap.${c}`), p.key === "admin" ? true : undefined)}
                  </td>
                ))}
              </tr>
            ))}

            {/* Seconde partie, nettement a part: les ecrans de reglage de l'instance. */}
            <tr className="persona-section-row persona-section-admin">
              <th colSpan={cols}>
                <span className="between" style={{ gap: 10, flexWrap: "wrap" }}>
                  <span className="inline" style={{ gap: 10 }}>
                    <span className="persona-section-icon" aria-hidden>
                      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"
                           strokeLinecap="round" strokeLinejoin="round"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10Z" /></svg>
                    </span>
                    <span className="stack" style={{ gap: 0 }}>
                      <span className="persona-section-title">{t("personas.group_admin")}</span>
                      <span className="persona-section-sub">{t("personas.section_admin_hint")}</span>
                    </span>
                  </span>
                  <span className="inline" style={{ gap: 4 }}>
                    <button type="button" className="persona-tool" onClick={() => remember(new Set(groups.map((g) => g.titleKey)))}>
                      {t("personas.expand_all")}</button>
                    <button type="button" className="persona-tool" onClick={() => remember(new Set())}>
                      {t("personas.collapse_all")}</button>
                  </span>
                </span>
              </th>
            </tr>
            {groups.map((g) => {
              const isOpen = open.has(g.titleKey);
              return (
                <Fragment key={g.titleKey}>
                  <tr className={`persona-family-row${isOpen ? " open" : ""}`} onClick={() => toggleGroup(g.titleKey)}>
                    <td className="persona-option">
                      <button type="button" className="persona-family-btn" aria-expanded={isOpen}
                              onClick={(e) => { e.stopPropagation(); toggleGroup(g.titleKey); }}>
                        <span className="persona-chevron" aria-hidden>›</span>
                        {t(g.titleKey)}
                        <span className="persona-count">{g.items.length}</span>
                      </button>
                    </td>
                    {personas.map((p) => {
                      const n = held(p, g.items);
                      return (
                        <td key={p.key}>
                          <span className={`persona-held${n === 0 ? " none" : n === g.items.length ? " all" : ""}`}>
                            {n}/{g.items.length}
                          </span>
                        </td>
                      );
                    })}
                  </tr>
                  {isOpen && g.items.map((tab) => {
                    const label = t(TAB_LABEL[tab] ?? `admin.tab.${tab}`);
                    return (
                      <tr key={tab} className="persona-sub-row">
                        <td className="persona-option">{label}</td>
                        {personas.map((p) => (
                          <td key={p.key}>
                            {adminOnly.has(tab) && p.key !== "admin" ? (
                              <span className="muted" title={t("personas.admin_only")}>{t("personas.admin_only_short")}</span>
                            ) : cell(p, (p.admin_tabs ?? []).includes(tab), (v) => setTab(p.key, tab, v), label,
                                     p.key === "admin" ? adminHas.has(tab) : undefined)}
                          </td>
                        ))}
                      </tr>
                    );
                  })}
                </Fragment>
              );
            })}
          </tbody>
        </table>
      </div>
      <div className="small muted">{t("personas.scope_hint")}</div>
      <div className="inline" style={{ gap: 8 }}>
        <input aria-label={t("personas.new_ph")} placeholder={t("personas.new_ph")} value={newLabel}
               onChange={(e) => setNewLabel(e.target.value)} onKeyDown={(e) => e.key === "Enter" && addPersona()} />
        <button className="btn-secondary btn-sm" onClick={addPersona} disabled={!newLabel.trim()}>{t("personas.add")}</button>
      </div>
      <div className="inline">
        <button onClick={save}>{t("action.save")}</button>
        {saved && <span style={{ color: "var(--green)" }}>{t("admin.saved")}</span>}
      </div>
    </div>
  );
}


/** Admin > Tribes: full CRUD over tribes (name, description, tribe leader).
 *  Inline edits save on blur; a form at the bottom creates new tribes. Admin only. */
export function TribesAdmin() {
  const { t } = useI18n();
  const [tribes, setTribes] = useState<Tribe[]>([]);
  const [users, setUsers] = useState<User[]>([]);
  const { error, wrap } = useErr();
  const [form, setForm] = useState({ name: "", description: "", leader_user_id: "" });

  async function load() {
    setTribes(await api.get<Tribe[]>("/api/tribes"));
    setUsers(await api.get<User[]>("/api/admin/users"));
  }
  useEffect(() => { load(); }, []);

  async function create() {
    await wrap(async () => {
      await api.post("/api/tribes", {
        name: form.name, description: form.description || null,
        leader_user_id: form.leader_user_id ? Number(form.leader_user_id) : null,
      });
      setForm({ name: "", description: "", leader_user_id: "" });
      await load();
    });
  }
  async function update(tr: Tribe, patch: Partial<Tribe>) {
    await wrap(async () => { await api.put(`/api/tribes/${tr.id}`, patch); await load(); });
  }
  async function remove(tr: Tribe) {
    await wrap(async () => { await api.del(`/api/tribes/${tr.id}`); await load(); });
  }
  const [deletingTribe, setDeletingTribe] = useState<number | null>(null);

  return (
    <div className="stack">
      {error && <ErrorBanner message={error} />}
      <div className="card" style={{ padding: 0, overflowX: "auto" }}>
        <table>
          <thead><tr><th>{t("admin.tribe")}</th><th>{t("admin.tribe_desc")}</th><th>{t("admin.tribe_leaders")}</th><th /></tr></thead>
          <tbody>
            {tribes.map((tr) => (
              <tr key={tr.id}>
                <td><input aria-label={t("admin.tribe")} defaultValue={tr.name} onBlur={(e) => {
                  // A tribe keeps a name: an emptied field is put back, not sent.
                  const v = e.target.value.trim();
                  if (!v) { e.target.value = tr.name; return; }
                  if (v !== tr.name) update(tr, { name: v });
                }} /></td>
                <td><input aria-label={t("admin.tribe_desc")} defaultValue={tr.description ?? ""} onBlur={(e) => e.target.value !== (tr.description ?? "") && update(tr, { description: e.target.value })} /></td>
                <td className="small">
                  {(tr as any).leaders?.length ? (tr as any).leaders.join(", ") : <span className="muted">{t("admin.tribe_no_leader")}</span>}
                </td>
                <td style={{ textAlign: "right", whiteSpace: "nowrap" }}>
                  {deletingTribe === tr.id ? (
                    <span className="inline" style={{ gap: 6 }}>
                      <span className="small">{t("admin.tribe_delete_confirm")}</span>
                      <button className="btn-danger btn-sm" onClick={() => { setDeletingTribe(null); remove(tr); }}>{t("action.delete")}</button>
                      <button className="btn-ghost btn-sm" onClick={() => setDeletingTribe(null)}>{t("action.cancel")}</button>
                    </span>
                  ) : (
                    <button className="btn-danger btn-sm" onClick={() => setDeletingTribe(tr.id)}>{t("action.delete")}</button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="card">
        <h3>{t("admin.new_tribe")}</h3>
        <div className="row" style={{ alignItems: "flex-end" }}>
          <div style={{ width: 220 }}><label>{t("admin.name")}</label><input aria-label={t("admin.name")} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></div>
          <div className="col"><label>{t("admin.tribe_desc")}</label><input aria-label={t("admin.tribe_desc")} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></div>
          <div style={{ width: 200 }}>
            <label>{t("admin.tribe_leader")}</label>
            <select aria-label={t("admin.tribe_leader")} value={form.leader_user_id} onChange={(e) => setForm({ ...form, leader_user_id: e.target.value })}>
              <option value="">{t("admin.tribe_leader_none")}</option>
              {users.filter((u) => !u.is_break_glass).map((u) => (
                <option key={u.id} value={u.id}>{u.display_name}</option>
              ))}
            </select>
          </div>
          <button onClick={create} disabled={!form.name.trim()}>{t("admin.create")}</button>
        </div>
        <div className="small muted" style={{ marginTop: 6 }}>{t("admin.tribe_leader_hint")}</div>
      </div>
    </div>
  );
}


// Tribe leader: edit their own tribe (name / description). No create/delete.
export function TribeSelfAdmin({ perms }: { perms: Permissions }) {
  const { t } = useI18n();
  const [tribe, setTribe] = useState<Tribe | null>(null);
  const [saved, setSaved] = useState(false);
  const { error, wrap } = useErr();

  const ls = useLoadState();
  const loadTribe = () => {
    api.get<Tribe[]>("/api/tribes").then((list) => setTribe(list.find((tr) => tr.id === perms.tribe_id) ?? null)).catch(ls.fail);
  };
  useEffect(loadTribe, []);

  if (!perms.tribe_id) return <div className="banner">{t("admin.no_tribe_assigned")}</div>;
  if (!tribe) return ls.waiting(loadTribe);

  async function save(patch: Partial<Tribe>) {
    await wrap(async () => {
      const out = await api.put<Tribe>(`/api/tribes/${tribe!.id}`, patch);
      setTribe(out);
      setSaved(true);
      setTimeout(() => setSaved(false), 1500);
    });
  }

  return (
    <div className="stack" style={{ maxWidth: 560 }}>
      {error && <ErrorBanner message={error} />}
      <div className="banner">{t("admin.my_tribe_intro")}</div>
      <div className="card stack" style={{ gap: 12 }}>
        <div><label>{t("admin.name")}</label>
          <input aria-label={t("admin.name")} defaultValue={tribe.name} onBlur={(e) => e.target.value !== tribe.name && save({ name: e.target.value })} /></div>
        <div><label>{t("admin.tribe_desc")}</label>
          <input aria-label={t("admin.tribe_desc")} defaultValue={tribe.description ?? ""} onBlur={(e) => e.target.value !== (tribe.description ?? "") && save({ description: e.target.value })} /></div>
      </div>
      {saved && <div className="small" style={{ color: "var(--green)" }}>{t("admin.saved")}</div>}
    </div>
  );
}


