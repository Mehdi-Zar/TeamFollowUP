// Customer Success > Parametrage: the bin and the backup file (ADR 0022, docs/38).
//
//   Corbeille        the projects deleted less than 30 days ago: put one back, or
//                    erase it for good without waiting.
//   Sauvegarde       download the tribe's file (every project, the bin included);
//                    read a file back: the window lists what it would do, project
//                    by project, and restores only the projects ticked.
//
// CS leaders only; the server checks the same.
import { useEffect, useState } from "react";
import { api, errorText } from "../../api";
import { useI18n } from "../../i18n";
import { fmtDate } from "../../cs";
import { EmptyState, ErrorBanner, Modal, Spinner } from "../ui";

type Trashed = {
  id: number; uid: string; title: string; client: string | null; deleted_at: string | null;
  deleted_by: string | null; purge_on: string | null; journal: number; items: number;
};

export function CsTrash({ tribeId, canPurge, onChange }: { tribeId: number; canPurge: boolean; onChange?: () => void }) {
  const { t, lang } = useI18n();
  const [rows, setRows] = useState<Trashed[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = () => {
    setErr(null);
    api.get<Trashed[]>(`/api/cs/trash?tribe_id=${tribeId}`).then(setRows).catch((e) => setErr(errorText(e)));
  };
  useEffect(() => { setRows(null); load(); }, [tribeId]);

  async function run(fn: () => Promise<unknown>) {
    setBusy(true); setErr(null);
    try { await fn(); load(); onChange?.(); } catch (e) { setErr(errorText(e)); } finally { setBusy(false); }
  }

  return (
    <div className="stack" style={{ gap: 10 }}>
      <div className="small muted">{t("cs.trash.hint")}</div>
      {err && <ErrorBanner message={err} />}
      {rows === null ? (!err && <Spinner />) : rows.length === 0 ? <EmptyState message={t("cs.trash.empty")} /> : (
        <table className="table">
          <thead>
            <tr>
              <th>{t("cs.h.project")}</th>
              <th style={{ width: "22%" }}>{t("cs.trash.deleted")}</th>
              <th style={{ width: "14%" }}>{t("cs.trash.purge_on")}</th>
              <th style={{ width: "26%" }}></th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id}>
                <td>
                  <div className="strong">{r.title}</div>
                  <div className="small muted">
                    {[r.client, t("cs.trash.content", { j: r.journal, i: r.items })].filter(Boolean).join(", ")}
                  </div>
                </td>
                <td className="small">
                  {fmtDate(r.deleted_at, lang)}{r.deleted_by ? <div className="muted">{r.deleted_by}</div> : null}
                </td>
                <td className="small">{fmtDate(r.purge_on, lang)}</td>
                <td style={{ textAlign: "right", whiteSpace: "nowrap" }}>
                  <button className="btn-sm" disabled={busy}
                          onClick={() => run(() => api.post(`/api/cs/trash/${r.id}/restore`, {}))}>
                    {t("cs.trash.restore")}
                  </button>{" "}
                  {canPurge && (
                    <button className="btn-ghost btn-sm" disabled={busy}
                            onClick={() => window.confirm(t("cs.trash.purge_confirm", { title: r.title }))
                              && run(() => api.del(`/api/cs/trash/${r.id}`))}>
                      {t("cs.trash.purge")}
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

type PlanRow = {
  uid: string; title: string | null; client: string | null; stage: string | null; updated_at: string | null;
  journal: number; items: number; in_bin_in_file: boolean;
  action: "create" | "restore" | "replace" | "same" | "conflict";
  changes: string[]; current: { id: number; updated_at: string | null; journal: number; items: number } | null;
  default: boolean;
};
type Plan = {
  tribe: { id: number; name: string };
  source: { tribe: string | null; exported_at: string | null; app_version: string | null; integrity: "ok" | "altered" | "missing" };
  projects: PlanRow[]; stages_missing: string[];
};
type Report = {
  created: string[]; replaced: string[]; restored: string[];
  skipped: { title: string; reason: string }[]; warnings: string[]; stages_added: string[];
  safety_snapshot_id: number | null;
};

export function CsBackupFile({ tribeId, onChange }: { tribeId: number; onChange?: () => void }) {
  const { t } = useI18n();
  const [file, setFile] = useState<File | null>(null);
  const [plan, setPlan] = useState<Plan | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [report, setReport] = useState<Report | null>(null);

  async function read(f: File) {
    setBusy(true); setErr(null); setReport(null);
    const form = new FormData();
    form.append("file", f);
    try { setPlan(await api.postForm<Plan>(`/api/cs/backup/preview?tribe_id=${tribeId}`, form)); setFile(f); }
    catch (e) { setErr(errorText(e)); }
    finally { setBusy(false); }
  }

  async function restore(uids: string[]) {
    if (!file) return;
    setBusy(true); setErr(null);
    const form = new FormData();
    form.append("file", file);
    form.append("uids", uids.join(","));
    form.append("confirm", "true");
    try {
      setReport(await api.postForm<Report>(`/api/cs/backup/restore?tribe_id=${tribeId}`, form));
      setPlan(null); setFile(null); onChange?.();
    } catch (e) { setErr(errorText(e)); }
    finally { setBusy(false); }
  }

  return (
    <div className="stack" style={{ gap: 10 }}>
      <div className="small muted">{t("cs.backup.hint")}</div>
      {err && <ErrorBanner message={err} />}
      {report && <RestoreReport report={report} onClose={() => setReport(null)} />}
      <div className="inline" style={{ gap: 8, flexWrap: "wrap" }}>
        <a className="btn-secondary btn-sm" href={`/api/cs/backup.json.gz?tribe_id=${tribeId}`}>{t("cs.backup.download")}</a>
        <label className="btn-secondary btn-sm" style={{ cursor: "pointer" }} aria-disabled={busy}>
          {t("cs.backup.import")}
          <input type="file" accept=".gz,.json,.json.gz" style={{ display: "none" }} disabled={busy}
                 onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) read(f); }} />
        </label>
        {busy && <Spinner />}
      </div>
      {plan && <PlanModal plan={plan} busy={busy} onClose={() => { setPlan(null); setFile(null); }} onRestore={restore} />}
    </div>
  );
}

function RestoreReport({ report, onClose }: { report: Report; onClose: () => void }) {
  const { t } = useI18n();
  const done = report.created.length + report.replaced.length + report.restored.length;
  return (
    <div className={`banner ${report.skipped.length ? "" : "banner-green"} stack`} role="status" style={{ gap: 4 }}>
      <div className="between" style={{ alignItems: "center" }}>
        <span className="strong">{t("cs.backup.done", { n: done })}</span>
        <button className="btn-ghost btn-sm" aria-label={t("action.close")} onClick={onClose}>×</button>
      </div>
      {report.created.length > 0 && <div className="small">{t("cs.backup.r_created", { list: report.created.join(", ") })}</div>}
      {report.restored.length > 0 && <div className="small">{t("cs.backup.r_restored", { list: report.restored.join(", ") })}</div>}
      {report.replaced.length > 0 && <div className="small">{t("cs.backup.r_replaced", { list: report.replaced.join(", ") })}</div>}
      {report.stages_added.length > 0 && <div className="small">{t("cs.backup.r_stages", { list: report.stages_added.join(", ") })}</div>}
      {report.skipped.map((s) => <div key={s.title} className="small" style={{ color: "var(--red)" }}>{t("cs.backup.r_skipped", { title: s.title, reason: s.reason })}</div>)}
      {report.warnings.map((w) => <div key={w} className="small muted">{w}</div>)}
      {report.safety_snapshot_id && <div className="small muted">{t("cs.backup.r_safety")}</div>}
    </div>
  );
}

const ACTION_ORDER: PlanRow["action"][] = ["create", "restore", "replace", "same", "conflict"];

function PlanModal({ plan, busy, onClose, onRestore }: {
  plan: Plan; busy: boolean; onClose: () => void; onRestore: (uids: string[]) => void;
}) {
  const { t, lang } = useI18n();
  const [picked, setPicked] = useState<string[]>(() => plan.projects.filter((p) => p.default).map((p) => p.uid));
  const rows = [...plan.projects].sort((a, b) =>
    ACTION_ORDER.indexOf(a.action) - ACTION_ORDER.indexOf(b.action) || (a.title ?? "").localeCompare(b.title ?? ""));
  const pickable = (r: PlanRow) => r.action !== "conflict" && r.action !== "same";
  const overwrites = plan.projects.filter((p) => picked.includes(p.uid) && (p.action === "replace" || p.action === "restore")).length;
  const toggle = (uid: string) => setPicked((x) => x.includes(uid) ? x.filter((u) => u !== uid) : [...x, uid]);
  const fieldName = (k: string) => t(`cs.backup.field.${k}`);

  return (
    <Modal width={1000} title={t("cs.backup.plan_title")} onClose={onClose} footer={
      <div className="between" style={{ width: "100%", alignItems: "center" }}>
        <span className="small muted">{overwrites > 0 ? t("cs.backup.overwrite_note", { n: overwrites }) : ""}</span>
        <span className="inline" style={{ gap: 8 }}>
          <button className="btn-secondary btn-sm" onClick={onClose}>{t("action.cancel")}</button>
          <button className="btn-sm" disabled={busy || picked.length === 0}
                  onClick={() => (overwrites === 0 || window.confirm(t("cs.backup.overwrite_confirm", { n: overwrites })))
                    && onRestore(picked)}>
            {t("cs.backup.restore_n", { n: picked.length })}
          </button>
        </span>
      </div>
    }>
      <div className="stack" style={{ gap: 10 }}>
        <div className="small">
          {t("cs.backup.source", {
            tribe: plan.source.tribe ?? "?", date: fmtDate(plan.source.exported_at, lang),
            version: plan.source.app_version ?? "?",
          })}
        </div>
        {plan.source.integrity !== "ok" && (
          <div className="banner" style={{ background: "var(--amber-bg, #FBF0D9)" }}>{t(`cs.backup.integrity.${plan.source.integrity}`)}</div>
        )}
        {plan.stages_missing.length > 0 && (
          <div className="small muted">{t("cs.backup.stages_missing", { list: plan.stages_missing.join(", ") })}</div>
        )}
        {rows.length === 0 ? <EmptyState message={t("cs.backup.no_project")} /> : (
          <table className="table">
            <thead>
              <tr>
                <th style={{ width: 36 }}></th>
                <th>{t("cs.h.project")}</th>
                <th style={{ width: "24%" }}>{t("cs.backup.action")}</th>
                <th style={{ width: "30%" }}>{t("cs.backup.detail")}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.uid} style={pickable(r) ? undefined : { opacity: 0.6 }}>
                  <td>
                    <input type="checkbox" aria-label={r.title ?? r.uid} disabled={!pickable(r)}
                           checked={picked.includes(r.uid)} onChange={() => toggle(r.uid)} />
                  </td>
                  <td>
                    <div className="strong">{r.title}</div>
                    <div className="small muted">
                      {[r.client, t("cs.trash.content", { j: r.journal, i: r.items })].filter(Boolean).join(", ")}
                    </div>
                  </td>
                  <td className="small">
                    <div className={r.action === "replace" ? "strong" : undefined}>{t(`cs.backup.a.${r.action}`)}</div>
                    {r.in_bin_in_file && <div className="muted">{t("cs.backup.in_bin_in_file")}</div>}
                  </td>
                  <td className="small muted">
                    {r.action === "replace" && r.current && (
                      <>
                        <div>{t("cs.backup.now_vs_file", {
                          now: t("cs.trash.content", { j: r.current.journal, i: r.current.items }),
                          file: t("cs.trash.content", { j: r.journal, i: r.items }),
                        })}</div>
                        <div>{t("cs.backup.changed", { list: r.changes.map(fieldName).join(", ") })}</div>
                      </>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </Modal>
  );
}
