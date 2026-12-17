// Customer Success > Parametrage: who runs Customer Success in the tribe
// (docs/37), then, for the CS leaders, the bin and the backup file (docs/38).
// The administrator and the tribe leader designate the CS leaders.
// The stages and the thresholds of the badges keep their defaults: nothing to set.
import { useEffect, useState } from "react";
import { api, errorText } from "../../api";
import { useI18n } from "../../i18n";
import { ErrorBanner, Spinner } from "../ui";
import { CsBackupFile, CsTrash } from "./CsBackup";

export default function CsSettingsTab({ tribeId, canRun, canManage, canDesignate }: {
  tribeId: number; canRun: boolean; canManage: boolean; canDesignate: boolean;
}) {
  const { t } = useI18n();
  return (
    <div className="stack" style={{ gap: 16 }}>
      {canDesignate && (
        <div className="card stack" style={{ gap: 12 }}>
          <h2 style={{ margin: 0 }}>{t("cs.leaders.title")}</h2>
          <CsLeaders tribeId={tribeId} />
        </div>
      )}
      {canManage && (
        <div className="card stack" style={{ gap: 12 }}>
          <h2 style={{ margin: 0 }}>{t("cs.trash.title")}</h2>
          <CsTrash tribeId={tribeId} canPurge={canRun} />
        </div>
      )}
      {canRun && (
        <div className="card stack" style={{ gap: 12 }}>
          <h2 style={{ margin: 0 }}>{t("cs.backup.title")}</h2>
          <CsBackupFile tribeId={tribeId} />
        </div>
      )}
    </div>
  );
}

type Kind = "leader" | "editor";
type Leader = {
  user_id: number; display_name: string; email: string; role: string; kind: Kind;
  by_default: boolean; active: boolean;
};
type LeadersOut = { tribe_id: number; leaders: Leader[]; can_designate: boolean; can_exclude_default: boolean };
type Person = { id: number; name: string; email: string | null; tribe_id: number | null };

/** Who runs Customer Success in the tribe (CS leaders) and who creates, updates
 *  and deletes its projects without the settings (CS contributors). Shown to whoever
 *  designates: the administrator, the tribe leader and the CS leaders. */
function CsLeaders({ tribeId }: { tribeId: number }) {
  const { t, role } = useI18n();
  const [data, setData] = useState<LeadersOut | null>(null);
  const [people, setPeople] = useState<Person[]>([]);
  const [pick, setPick] = useState("");
  const [kind, setKind] = useState<Kind>("editor");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    // A late answer for the tribe shown before is dropped, and the person picked
    // for that tribe does not carry over to this one.
    let alive = true;
    setData(null); setErr(null); setPick(""); setPeople([]);
    api.get<LeadersOut>(`/api/cs/leaders?tribe_id=${tribeId}`)
      .then((d) => { if (alive) setData(d); })
      .catch((e) => { if (alive) setErr(errorText(e)); });
    api.get<Person[]>("/api/tribes/people").then((ps) => { if (alive) setPeople(ps.filter((p) => p.tribe_id === tribeId)); }).catch(() => {});
    return () => { alive = false; };
  }, [tribeId]);

  async function run(fn: () => Promise<LeadersOut>) {
    setBusy(true); setErr(null);
    try { setData(await fn()); setPick(""); } catch (e) { setErr(errorText(e)); } finally { setBusy(false); }
  }
  const add = (uid: number, k: Kind) =>
    run(() => api.post<LeadersOut>("/api/cs/leaders", { tribe_id: tribeId, user_id: uid, kind: k }));
  const remove = (l: Leader) => {
    const msg = l.by_default ? t("cs.leaders.exclude_confirm", { name: l.display_name }) : t("cs.leaders.remove_confirm", { name: l.display_name });
    if (window.confirm(msg)) run(() => api.del<LeadersOut>(`/api/cs/leaders/${l.user_id}?tribe_id=${tribeId}`));
  };

  const taken = new Set((data?.leaders ?? []).filter((l) => l.active).map((l) => l.user_id));
  return (
    <div className="stack" style={{ gap: 12 }}>
      <div className="small muted">{t("cs.leaders.hint")}</div>
      {err && <ErrorBanner message={err} />}
      {data === null ? (!err && <Spinner />) : (
        <>
          <table className="table">
            <thead>
              <tr>
                <th>{t("cs.leaders.name")}</th>
                <th style={{ width: "18%" }}>{t("cs.leaders.role")}</th>
                <th style={{ width: "24%" }}>{t("cs.leaders.kind")}</th>
                <th style={{ width: "18%" }}>{t("cs.leaders.how")}</th>
                <th style={{ width: "14%" }}></th>
              </tr>
            </thead>
            <tbody>
              {data.leaders.length === 0 && <tr><td colSpan={5} className="small muted">{t("cs.leaders.none")}</td></tr>}
              {data.leaders.map((l) => (
                <tr key={l.user_id} style={l.active ? undefined : { opacity: 0.6 }}>
                  <td className="strong">{l.display_name}</td>
                  <td className="small">{role(l.role as any)}</td>
                  <td className="small">
                    {l.by_default || !data.can_designate ? t(`cs.leaders.k.${l.kind}`) : (
                      <select aria-label={t("cs.leaders.kind")} value={l.kind} disabled={busy}
                              onChange={(e) => add(l.user_id, e.target.value as Kind)}>
                        <option value="leader">{t("cs.leaders.k.leader")}</option>
                        <option value="editor">{t("cs.leaders.k.editor")}</option>
                      </select>
                    )}
                  </td>
                  <td>{l.by_default
                    ? <span className={`small ${l.active ? "" : "muted"}`}>{l.active ? t("cs.leaders.by_default") : t("cs.leaders.excluded")}</span>
                    : <span className="small">{t("cs.leaders.designated")}</span>}</td>
                  <td style={{ textAlign: "right" }}>
                    {l.by_default ? (data.can_exclude_default && (l.active
                      ? <button className="btn-ghost btn-sm" disabled={busy} onClick={() => remove(l)}>{t("cs.leaders.exclude")}</button>
                      : <button className="btn-secondary btn-sm" disabled={busy} onClick={() => add(l.user_id, "leader")}>{t("cs.leaders.restore")}</button>))
                      : data.can_designate && <button className="btn-ghost btn-sm" disabled={busy} onClick={() => remove(l)}>{t("action.remove")}</button>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {data.can_designate && (
            <div className="inline" style={{ gap: 8, flexWrap: "wrap" }}>
              <select aria-label={t("cs.leaders.pick")} value={pick} onChange={(e) => setPick(e.target.value)} style={{ minWidth: 240 }}>
                <option value="">{t("cs.leaders.pick")}</option>
                {people.filter((p) => !taken.has(p.id)).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>
              <select aria-label={t("cs.leaders.kind")} value={kind} onChange={(e) => setKind(e.target.value as Kind)}>
                <option value="editor">{t("cs.leaders.k.editor")}</option>
                <option value="leader">{t("cs.leaders.k.leader")}</option>
              </select>
              <button className="btn-sm" disabled={!pick || busy} onClick={() => add(Number(pick), kind)}>{t("cs.leaders.add")}</button>
            </div>
          )}
          <div className="small muted">{t("cs.leaders.kinds_hint")}</div>
        </>
      )}
    </div>
  );
}
