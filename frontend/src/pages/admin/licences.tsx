/**
 * Administration > Licences: one licence per tribe, issued to its name
 * (app/licensing.py). The table answers the only question the admin has here:
 * which tribes are open, until when. A tribe without a licence stays a name.
 */
import { useEffect, useState } from "react";
import { api, errorText } from "../../api";
import { useI18n } from "../../i18n";
import { Licence, LicenceState, LicenceStatus } from "../../types";
import { ErrorBanner } from "../../components/ui";
import { useLoadState } from "./shared";

const TONE: Record<LicenceState, string> = {
  valid: "badge-green", expiring: "badge-orange", grace: "badge-orange",
  expired: "badge-red", none: "badge-grey",
};

export function LicencesAdmin() {
  const { t, formatDate } = useI18n();
  const { fail, waiting } = useLoadState();
  const [st, setSt] = useState<LicenceStatus | null>(null);
  const [tok, setTok] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<string | null>(null);
  const load = () => api.get<LicenceStatus>("/api/admin/licence").then(setSt).catch(fail);
  useEffect(() => { load(); }, []);

  async function install() {
    setBusy(true); setErr(null); setDone(null);
    try {
      const next = await api.put<LicenceStatus>("/api/admin/licence", { token: tok.trim() });
      const before = new Set(st?.tribes.filter((x) => x.open).map((x) => x.id));
      const opened = next.tribes.find((x) => x.open && !before.has(x.id));
      setSt(next); setTok("");
      setDone(opened ? t("licences.opened", { tribe: opened.name }) : t("licences.installed"));
    } catch (e) { setErr(errorText(e)); }
    finally { setBusy(false); }
  }

  async function remove(tribe: string) {
    setErr(null);
    try { setSt(await api.del<LicenceStatus>(`/api/admin/licence?tribe=${encodeURIComponent(tribe)}`)); }
    catch (e) { setErr(errorText(e)); }
  }

  if (!st) return waiting(load);

  // What the state means for that tribe, in words: the date that matters.
  function stateText(s: LicenceState, l: Licence | null): string {
    if (!l) return t("licences.state.none");
    if (s === "expiring") return t("licences.state.expiring", { days: l.days_left ?? 0 });
    if (s === "grace") return t("licences.state.grace", { date: l.grace_until ? formatDate(l.grace_until) : "" });
    return t(`licences.state.${s}`);
  }
  const end = (l: Licence | null) => !l ? "" : l.expires ? formatDate(l.expires) : t("licences.no_end");

  return (
    <div className="stack" style={{ maxWidth: 860, gap: 16 }}>
      <p className="small muted" style={{ margin: 0 }}>
        {t("licences.summary", { open: st.open_count, total: st.tribes.length })}
      </p>

      <div className="card" style={{ padding: 0 }}>
        <table>
          <thead>
            <tr>
              <th>{t("licences.col.tribe")}</th>
              <th>{t("licences.col.state")}</th>
              <th>{t("licences.col.end")}</th>
              <th>{t("licences.col.ref")}</th>
            </tr>
          </thead>
          <tbody>
            {st.tribes.map((row) => (
              <tr key={row.id}>
                <td className={row.open ? "strong" : "muted"}>{row.name}</td>
                <td><span className={`badge ${TONE[row.state]}`}>{stateText(row.state, row.licence)}</span></td>
                <td className="muted">{end(row.licence)}</td>
                <td className="muted small" style={{ fontFamily: "monospace" }}>{row.licence?.id ?? ""}</td>
              </tr>
            ))}
            {st.tribes.length === 0 && (
              <tr><td className="muted" colSpan={4}>{t("licences.no_tribe")}</td></tr>
            )}
          </tbody>
        </table>
      </div>

      <div className="card stack" style={{ gap: 8 }}>
        <label className="strong" htmlFor="licence-token">{t("licences.add")}</label>
        <span className="small muted">{t("licences.add_help")}</span>
        <textarea id="licence-token" rows={3} value={tok} onChange={(e) => setTok(e.target.value)}
                  placeholder="TFU2...." spellCheck={false}
                  style={{ fontFamily: "monospace", fontSize: 12 }} />
        {err && <ErrorBanner message={err} />}
        {done && <div className="small" role="status">{done}</div>}
        <div><button disabled={busy || !tok.trim()} onClick={install}>{t("licences.install")}</button></div>
      </div>

      {st.unmatched.length > 0 && (
        <div className="stack" style={{ gap: 8 }}>
          <div>
            <div className="strong">{t("licences.unmatched_title")}</div>
            <div className="small muted">{t("licences.unmatched_help")}</div>
          </div>
          <div className="card" style={{ padding: 0 }}>
            <table>
              <thead>
                <tr>
                  <th>{t("licences.col.name")}</th>
                  <th>{t("licences.col.end")}</th>
                  <th>{t("licences.col.ref")}</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {st.unmatched.map((l) => (
                  <tr key={l.tribe}>
                    <td>{l.tribe}</td>
                    <td className="muted">{end(l)}</td>
                    <td className="muted small" style={{ fontFamily: "monospace" }}>{l.id ?? ""}</td>
                    <td style={{ textAlign: "right" }}>
                      <button className="btn-ghost btn-sm" onClick={() => remove(l.tribe)}>{t("licences.remove")}</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
