// Admin > Data: the Customer Success backup to a Google Cloud Storage bucket
// (ADR 0022, docs/38). The state first (is it working, when did it last work,
// what did it write), then the settings: bucket, frequency, alert, Google
// identity. The identity fields are those of the audit log export.
import { useEffect, useState } from "react";
import { api, errorText } from "../../api";
import { useI18n } from "../../i18n";
import { ErrorBanner, Spinner } from "../../components/ui";

type Counts = { tribes: number; projects: number; in_bin: number; journal: number; items: number };
type Status = {
  enabled: boolean; bucket: string; prefix: string; late: boolean;
  enabled_at: string | null; last_attempt_at: string | null; last_success_at: string | null;
  last_upload_at: string | null; last_result: "uploaded" | "unchanged" | "error" | null;
  last_error: string | null; last_object: string | null; last_size: number | null;
  last_counts: Counts | null; failures: number; next_run_after: string | null;
  current_counts?: Counts;
};
type Config = {
  enabled: boolean; interval_hours: number; alert_hours: number; alert_to: string;
  gcs_bucket: string; gcs_prefix: string; universe_domain: string;
  auth_method: "adc" | "wif" | "impersonation" | "key"; impersonate_service_account: string;
  wif_config_json: string; gcp_credentials_json: string; gcp_credentials_json_set?: boolean;
};

const when = (s: string | null) => (s ? s.slice(0, 16).replace("T", " ") : "-");
const size = (n: number | null) => (n === null ? "-" : n < 1024 ? `${n} o` : n < 1048576 ? `${Math.round(n / 1024)} ko` : `${(n / 1048576).toFixed(1)} Mo`);

export function CsBackupAdmin({ canEdit }: { canEdit: boolean }) {
  const { t } = useI18n();
  const [st, setSt] = useState<Status | null>(null);
  const [cfg, setCfg] = useState<Config | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function load() {
    try {
      const [s, c] = await Promise.all([
        api.get<Status>("/api/admin/cs-backup/status"),
        api.get<Config>("/api/admin/cs-backup/config"),
      ]);
      setSt(s); setCfg(c);
    } catch (e) { setErr(errorText(e)); }
  }
  useEffect(() => { load(); }, []);

  async function act(fn: () => Promise<unknown>, done: string) {
    setBusy(true); setErr(null); setMsg(null);
    try { await fn(); setMsg(done); await load(); } catch (e) { setErr(errorText(e)); } finally { setBusy(false); }
  }

  if (!st || !cfg) return err ? <ErrorBanner message={err} /> : <Spinner />;
  const set = <K extends keyof Config>(k: K, v: Config[K]) => setCfg({ ...cfg, [k]: v });
  const fld = (label: string, k: keyof Config, ph = "", type = "text") => (
    <div style={{ flex: "1 1 220px" }}>
      <label htmlFor={`csb-${k}`}>{label}</label>
      <input id={`csb-${k}`} type={type} placeholder={ph} disabled={!canEdit}
             value={String(cfg[k] ?? "")}
             onChange={(e) => set(k, (type === "number" ? Number(e.target.value) : e.target.value) as never)} />
    </div>
  );
  const counts = st.last_counts;
  const now = st.current_counts;

  return (
    <div className="card stack" style={{ gap: 12 }}>
      <div className="between" style={{ alignItems: "center", gap: 12, flexWrap: "wrap" }}>
        <div>
          <h2 style={{ margin: 0 }}>{t("csb.title")}</h2>
          <div className="small muted">{t("csb.hint")}</div>
        </div>
        <div className="inline" style={{ gap: 8 }}>
          {canEdit && <a className="btn-secondary btn-sm" href="/api/admin/cs-backup/download">{t("csb.download")}</a>}
          <button className="btn-sm" disabled={busy || !cfg.gcs_bucket}
                  onClick={() => act(() => api.post("/api/admin/cs-backup/run", {}), t("csb.ran"))}>
            {t("csb.run")}
          </button>
        </div>
      </div>

      {err && <ErrorBanner message={err} />}
      {msg && st.last_result !== "error" && <div className="banner banner-green">{msg}</div>}
      {st.late && <div className="banner" style={{ background: "var(--red-bg, #fdecec)", color: "var(--red)" }}>
        {t("csb.late", { h: cfg.alert_hours })}
      </div>}

      <table className="table">
        <tbody>
          <tr>
            <td style={{ width: "30%" }} className="muted">{t("csb.state")}</td>
            <td>{!st.enabled ? t("csb.off")
              : st.last_result === "error" ? <span style={{ color: "var(--red)" }}>{t("csb.failing", { n: st.failures })}</span>
              : st.last_success_at ? <span style={{ color: "var(--green)" }}>{t("csb.ok")}</span> : t("csb.waiting")}</td>
          </tr>
          <tr><td className="muted">{t("csb.last_success")}</td><td>{when(st.last_success_at)}
            {st.last_result === "unchanged" && <span className="small muted"> ({t("csb.unchanged")})</span>}</td></tr>
          <tr><td className="muted">{t("csb.last_object")}</td><td className="small" style={{ wordBreak: "break-all" }}>
            {st.last_object ?? "-"}{st.last_object && <span className="muted"> ({size(st.last_size)}, {when(st.last_upload_at)})</span>}</td></tr>
          {counts && <tr><td className="muted">{t("csb.content")}</td><td className="small">
            {t("csb.counts", { p: counts.projects, b: counts.in_bin, j: counts.journal, i: counts.items })}</td></tr>}
          {now && <tr><td className="muted">{t("csb.now")}</td><td className="small">
            {t("csb.counts", { p: now.projects, b: now.in_bin, j: now.journal, i: now.items })}</td></tr>}
          {st.last_error && <tr><td className="muted">{t("csb.last_error")}</td>
            <td className="small" style={{ color: "var(--red)", wordBreak: "break-word" }}>{st.last_error} ({when(st.last_attempt_at)})</td></tr>}
          {st.next_run_after && <tr><td className="muted">{t("csb.next")}</td><td className="small">{when(st.next_run_after)}</td></tr>}
        </tbody>
      </table>

      <h3 style={{ margin: "8px 0 0" }}>{t("csb.settings")}</h3>
      {!canEdit && <div className="small muted">{t("csb.admin_only")}</div>}
      <label className="switch">
        <input type="checkbox" checked={cfg.enabled} disabled={!canEdit} onChange={(e) => set("enabled", e.target.checked)} />
        <span className="track"><span className="knob" /></span>
        <span className="small">{t("csb.enabled")}</span>
      </label>
      <div className="row" style={{ gap: 14, flexWrap: "wrap" }}>
        {fld(t("logs.gcs_bucket"), "gcs_bucket", "mon-bucket-sauvegardes")}
        {fld(t("logs.gcs_prefix"), "gcs_prefix", "teamfollowup/customer-success")}
      </div>
      <div className="row" style={{ gap: 14, flexWrap: "wrap" }}>
        {fld(t("csb.interval"), "interval_hours", "24", "number")}
        {fld(t("csb.alert_hours"), "alert_hours", "48", "number")}
        {fld(t("csb.alert_to"), "alert_to", t("csb.alert_to_ph"))}
      </div>
      <div className="row" style={{ gap: 14, flexWrap: "wrap" }}>
        {fld(t("logs.universe"), "universe_domain", "googleapis.com")}
        <div style={{ flex: "1 1 220px" }}>
          <label htmlFor="csb-auth">{t("logs.auth_method")}</label>
          <select id="csb-auth" value={cfg.auth_method} disabled={!canEdit}
                  onChange={(e) => set("auth_method", e.target.value as Config["auth_method"])}>
            <option value="adc">{t("logs.auth.adc")}</option>
            <option value="wif">{t("logs.auth.wif")}</option>
            <option value="impersonation">{t("logs.auth.impersonation")}</option>
            <option value="key">{t("logs.auth.key")}</option>
          </select>
        </div>
      </div>
      {cfg.auth_method === "adc" && <div className="small muted">{t("logs.auth_adc_hint")}</div>}
      {cfg.auth_method === "wif" && (
        <div>
          <div className="small muted" style={{ marginBottom: 4 }}>{t("logs.auth_wif_hint")}</div>
          <label htmlFor="csb-wif">{t("logs.wif_config")}</label>
          <textarea id="csb-wif" rows={4} disabled={!canEdit} placeholder={t("logs.wif_config_ph")}
                    value={cfg.wif_config_json} onChange={(e) => set("wif_config_json", e.target.value)} />
        </div>
      )}
      {cfg.auth_method === "key" && (
        <div>
          <div className="banner" style={{ background: "var(--red-bg, #fdecec)", color: "var(--red)" }}>{t("logs.auth_key_warning")}</div>
          <label htmlFor="csb-key">
            {t("logs.gcp_creds")}
            {cfg.gcp_credentials_json_set && <span className="badge badge-green" style={{ marginLeft: 8 }}>{t("logs.creds_set")}</span>}
          </label>
          <textarea id="csb-key" rows={4} disabled={!canEdit} placeholder={t("logs.gcp_creds_ph")}
                    value={cfg.gcp_credentials_json} onChange={(e) => set("gcp_credentials_json", e.target.value)} />
        </div>
      )}
      <div className="row" style={{ gap: 14, flexWrap: "wrap" }}>
        {fld(cfg.auth_method === "impersonation" ? t("logs.impersonate_sa") : t("logs.impersonate_sa_optional"),
             "impersonate_service_account", t("logs.impersonate_sa_ph"))}
      </div>
      <div className="small muted">{t("csb.iam_hint")}</div>
      {canEdit && (
        <div className="inline" style={{ justifyContent: "flex-end" }}>
          <button className="btn-sm" disabled={busy}
                  onClick={() => act(() => api.put("/api/admin/cs-backup/config", cfg), t("admin.saved"))}>
            {t("action.save")}
          </button>
        </div>
      )}
    </div>
  );
}
