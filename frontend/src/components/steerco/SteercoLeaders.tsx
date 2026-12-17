// Steerco > Parametres, sections "Acces au Steerco" and "Les mails".
//
// One table says who has access to the tribe's Steerco and to what: the Steerco
// leaders (all platforms), the contributors (the platforms they hold), and, under
// it, the personas that read. The tribe leader is a Steerco leader by default; the
// administrator and the tribe leader designate others (any role, a squad leader for
// instance). A Steerco leader cannot designate another leader, but names the
// contributors, platform by platform. Only the administrator may withdraw a tribe
// leader's default designation. The monthly reminder and the pack's recipients are
// set here too: they are the Steerco leaders' business.
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, errorText } from "../../api";
import { useAuth } from "../../auth";
import { useI18n } from "../../i18n";
import { Chip, ErrorBanner, Spinner } from "../ui";

type Leader = { user_id: number; display_name: string; email: string; role: string; by_default: boolean; active: boolean };
type Contributor = { user_id: number; display_name: string; email: string; role: string; platform_ids: number[] };
type PlatformRef = { id: number; name: string; steerco_enabled: boolean };
type AccessOut = {
  tribe_id: number; leaders: Leader[]; contributors: Contributor[]; platforms: PlatformRef[];
  readers: { key: string; label: string }[]; can_designate: boolean; can_name_contributors: boolean; can_exclude_default: boolean;
};
type Person = { id: number; name: string; email: string | null; tribe_id: number | null };
type MailCfg = { reminder_enabled: boolean; reminder_day: number; recipients: string[]; last_reminder: string | null };
type Kind = "leader" | "contributor";

/** The platforms of a contributor, as chips: on ones are theirs. Read-only when
 *  the viewer may not change them. */
function PlatformChips({ platforms, value, onChange, disabled }: {
  platforms: PlatformRef[]; value: number[]; onChange?: (ids: number[]) => void; disabled?: boolean;
}) {
  if (!onChange) {
    return <span className="small">{platforms.filter((p) => value.includes(p.id)).map((p) => p.name).join(", ") || "-"}</span>;
  }
  return (
    <div className="chips">
      {platforms.map((p) => (
        <Chip key={p.id} on={value.includes(p.id)} disabled={disabled}
              onToggle={() => onChange(value.includes(p.id) ? value.filter((x) => x !== p.id) : [...value, p.id])}>
          {p.name}
        </Chip>
      ))}
    </div>
  );
}

export function AccessSection({ tribeId, onChanged }: { tribeId: number; onChanged?: () => void }) {
  const { t, role } = useI18n();
  const { adminTabs } = useAuth();
  const [data, setData] = useState<AccessOut | null>(null);
  const [people, setPeople] = useState<Person[]>([]);
  const [pick, setPick] = useState("");
  const [kind, setKind] = useState<Kind>("contributor");
  const [plats, setPlats] = useState<number[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const update = (d: AccessOut) => { setData(d); onChanged?.(); };

  useEffect(() => {
    // A late answer for the tribe shown before is dropped, and the person and the
    // platforms picked for that tribe do not carry over to this one.
    let alive = true;
    setData(null); setErr(null); setPick(""); setPlats([]); setPeople([]);
    api.get<AccessOut>(`/api/steerco/leaders?tribe_id=${tribeId}`).then((d) => {
      if (!alive) return;
      setData(d);
      setKind(d.can_name_contributors ? "contributor" : "leader");
    }).catch((e) => { if (alive) setErr(errorText(e)); });
    api.get<Person[]>("/api/tribes/people").then((ps) => { if (alive) setPeople(ps.filter((p) => p.tribe_id === tribeId)); }).catch(() => {});
    return () => { alive = false; };
  }, [tribeId]);

  async function run(call: () => Promise<AccessOut>) {
    setBusy(true); setErr(null);
    try { update(await call()); return true; }
    catch (e) { setErr(errorText(e)); return false; }
    finally { setBusy(false); }
  }
  const setContrib = (uid: number, ids: number[]) =>
    run(() => api.put<AccessOut>(`/api/steerco/contributors/${uid}`, { tribe_id: tribeId, platform_ids: ids }));

  async function add() {
    if (!pick) return;
    const uid = Number(pick);
    const ok = kind === "leader"
      ? await run(() => api.post<AccessOut>("/api/steerco/leaders", { tribe_id: tribeId, user_id: uid }))
      : await setContrib(uid, plats);
    if (ok) { setPick(""); setPlats([]); }
  }
  async function removeLeader(l: Leader) {
    const msg = l.by_default ? t("steerco.leaders.exclude_confirm", { name: l.display_name })
      : t("steerco.leaders.remove_confirm", { name: l.display_name });
    if (!window.confirm(msg)) return;
    await run(() => api.del<AccessOut>(`/api/steerco/leaders/${l.user_id}?tribe_id=${tribeId}`));
  }
  async function removeContrib(c: Contributor) {
    if (!window.confirm(t("steerco.access.contributor_remove_confirm", { name: c.display_name }))) return;
    await setContrib(c.user_id, []);
  }
  // Giving a tribe leader their default designation back is the same call as adding.
  const restore = (l: Leader) =>
    run(() => api.post<AccessOut>("/api/steerco/leaders", { tribe_id: tribeId, user_id: l.user_id }));

  if (data === null) return err ? <ErrorBanner message={err} /> : <Spinner />;

  const leaderIds = new Set(data.leaders.filter((l) => l.active).map((l) => l.user_id));
  const contribIds = new Set(data.contributors.map((c) => c.user_id));
  const kinds: Kind[] = [...(data.can_designate ? ["leader" as Kind] : []), ...(data.can_name_contributors ? ["contributor" as Kind] : [])];
  const candidates = people.filter((p) => !leaderIds.has(p.id) && (kind === "leader" || !contribIds.has(p.id)));
  const canAdd = !!pick && !busy && (kind === "leader" || plats.length > 0);

  return (
    <div className="stack" style={{ gap: 12 }}>
      <div className="small muted">{t("steerco.access.hint")}</div>
      {err && <ErrorBanner message={err} />}
      <table className="table">
        <thead>
          <tr>
            <th style={{ width: "24%" }}>{t("steerco.leaders.name")}</th>
            <th style={{ width: "14%" }}>{t("steerco.leaders.role")}</th>
            <th style={{ width: "20%" }}>{t("steerco.access.steerco_role")}</th>
            <th>{t("steerco.access.platforms")}</th>
            <th style={{ width: 110 }}></th>
          </tr>
        </thead>
        <tbody>
          {data.leaders.length + data.contributors.length === 0 && (
            <tr><td colSpan={5} className="small muted">{t("steerco.access.none")}</td></tr>
          )}
          {data.leaders.map((l) => (
            <tr key={`l${l.user_id}`} style={l.active ? undefined : { opacity: 0.6 }}>
              <td className="strong">{l.display_name}</td>
              <td className="small">{role(l.role as any)}</td>
              <td className="small">
                {t("steerco.access.leader")}
                {l.by_default && <div className="muted">{l.active ? t("steerco.leaders.by_default") : t("steerco.leaders.excluded")}</div>}
              </td>
              <td className="small">{l.active ? t("steerco.access.all") : "-"}</td>
              <td style={{ textAlign: "right" }}>
                {l.by_default ? (
                  data.can_exclude_default && (l.active
                    ? <button className="btn-ghost btn-sm" disabled={busy} onClick={() => removeLeader(l)}>{t("steerco.leaders.exclude")}</button>
                    : <button className="btn-secondary btn-sm" disabled={busy} onClick={() => restore(l)}>{t("steerco.leaders.restore")}</button>)
                ) : (
                  data.can_designate && <button className="btn-ghost btn-sm" disabled={busy} onClick={() => removeLeader(l)}>{t("action.remove")}</button>
                )}
              </td>
            </tr>
          ))}
          {data.contributors.map((c) => (
            <tr key={`c${c.user_id}`}>
              <td className="strong">{c.display_name}</td>
              <td className="small">{role(c.role as any)}</td>
              <td className="small">{t("steerco.access.contributor")}</td>
              <td>
                <PlatformChips platforms={data.platforms} value={c.platform_ids} disabled={busy}
                  onChange={data.can_name_contributors
                    ? (ids) => { if (ids.length) setContrib(c.user_id, ids); else removeContrib(c); }
                    : undefined} />
              </td>
              <td style={{ textAlign: "right" }}>
                {data.can_name_contributors && (
                  <button className="btn-ghost btn-sm" disabled={busy} onClick={() => removeContrib(c)}>{t("action.remove")}</button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      {kinds.length > 0 && (
        <div className="stack" style={{ gap: 8 }}>
          <div className="inline" style={{ gap: 8, flexWrap: "wrap" }}>
            <select aria-label={t("steerco.leaders.pick")} value={pick} onChange={(e) => setPick(e.target.value)} style={{ minWidth: 240 }}>
              <option value="">{t("steerco.leaders.pick")}</option>
              {candidates.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
            {kinds.length > 1 ? (
              <select aria-label={t("steerco.access.steerco_role")} value={kind} onChange={(e) => setKind(e.target.value as Kind)}>
                {kinds.map((k) => <option key={k} value={k}>{t(`steerco.access.${k}`)}</option>)}
              </select>
            ) : <span className="small">{t(`steerco.access.${kinds[0]}`)}</span>}
            <button className="btn-sm" disabled={!canAdd} onClick={add}>{t("steerco.access.add")}</button>
          </div>
          {kind === "contributor" && (data.platforms.length === 0
            ? <div className="small muted">{t("steerco.access.no_platform")}</div>
            : (
              <div className="stack" style={{ gap: 4 }}>
                <span className="small muted">{t("steerco.access.pick_platforms")}</span>
                <PlatformChips platforms={data.platforms} value={plats} onChange={setPlats} disabled={busy} />
              </div>
            ))}
        </div>
      )}
      {!data.can_designate && <div className="small muted">{t("steerco.leaders.only_tl")}</div>}

      <div className="small" style={{ borderTop: "1px solid var(--border)", paddingTop: 10 }}>
        <span className="strong">{t("steerco.access.readers_title")}</span>{t("common.colon")}
        {data.readers.length ? t("steerco.access.readers", { list: data.readers.map((r) => (r.label !== r.key ? r.label : role(r.key as any))).join(", ") }) : t("steerco.access.readers_none")}
        {" "}
        {adminTabs.includes("personas")
          ? <Link to="/admin?section=personas">{t("steerco.setup.open_personas")}</Link>
          : <span className="muted">{t("steerco.setup.readers_ask_admin")}</span>}
      </div>
    </div>
  );
}

/** The monthly reminder (day, on or off) and the recipients of the pack. */
export function MailSettings({ tribeId, onSaved }: { tribeId: number; onSaved?: () => void }) {
  const { t } = useI18n();
  const [cfg, setCfg] = useState<MailCfg | null>(null);
  const [text, setText] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    // A late answer for the tribe shown before must not land here: saving would
    // then write that tribe's recipients to this one.
    let alive = true;
    setCfg(null); setErr(null); setMsg(null); setText("");
    api.get<MailCfg>(`/api/steerco/mail?tribe_id=${tribeId}`)
      .then((c) => { if (!alive) return; setCfg(c); setText((c.recipients ?? []).join("\n")); })
      .catch((e) => { if (alive) setErr(errorText(e)); });
    return () => { alive = false; };
  }, [tribeId]);

  async function save() {
    if (!cfg) return;
    setBusy(true); setErr(null); setMsg(null);
    try {
      const recipients = text.split(/[\s,;]+/).map((x) => x.trim()).filter(Boolean);
      const c = await api.put<MailCfg>(`/api/steerco/mail?tribe_id=${tribeId}`, {
        reminder_enabled: cfg.reminder_enabled, reminder_day: cfg.reminder_day, recipients,
      });
      setCfg(c); setText(c.recipients.join("\n")); setMsg(t("admin.saved"));
      onSaved?.();
    } catch (e) { setErr(errorText(e)); }
    finally { setBusy(false); }
  }

  return (
    <div className="stack" style={{ gap: 12 }}>
      <div className="small muted">{t("steerco.mail.hint")}</div>
      {err && <ErrorBanner message={err} />}
      {cfg === null ? (!err && <Spinner />) : (
        <>
          <div className="inline" style={{ gap: 12, flexWrap: "wrap", alignItems: "center" }}>
            <label className="switch" style={{ fontWeight: 400, fontSize: 13 }}>
              <input type="checkbox" checked={cfg.reminder_enabled}
                     onChange={(e) => setCfg({ ...cfg, reminder_enabled: e.target.checked })} />
              <span className="track"><span className="knob" /></span>
              <span>{t("steerco.mail.reminder")}</span>
            </label>
            <label className="inline small" style={{ gap: 6 }}>
              {t("steerco.mail.day")}
              <input type="number" min={1} max={28} value={cfg.reminder_day} style={{ width: 70 }}
                     disabled={!cfg.reminder_enabled}
                     onChange={(e) => setCfg({ ...cfg, reminder_day: Math.min(28, Math.max(1, Number(e.target.value) || 1)) })} />
            </label>
          </div>
          <div className="small muted">{t("steerco.mail.reminder_hint", { day: cfg.reminder_day })}</div>
          <div>
            <label htmlFor="sc-recipients">{t("steerco.mail.recipients")}</label>
            <textarea id="sc-recipients" rows={4} value={text} onChange={(e) => setText(e.target.value)}
                      placeholder="comite@example.com" />
            <div className="small muted">{t("steerco.mail.recipients_hint")}</div>
          </div>
          <div className="inline" style={{ gap: 10 }}>
            <button className="btn-sm" disabled={busy} onClick={save}>{t("action.save")}</button>
            {msg && <span className="small" style={{ color: "var(--green)" }}>{msg}</span>}
          </div>
        </>
      )}
    </div>
  );
}
