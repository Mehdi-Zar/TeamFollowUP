// AccessPending: full-screen gate shown after SSO when the account exists but is
// not yet usable: either awaiting a manager's validation or explicitly disabled.
// Rendered in place of the app shell by the router/auth guard.
import { useEffect, useState } from "react";
import { api, errorText } from "../api";
import { useAuth } from "../auth";
import { useI18n } from "../i18n";
import { AccessRequest } from "../types";

type Mine = { request: AccessRequest; tribes: { id: number; name: string }[];
  squads: { id: number; name: string; tribe_id: number }[] };

/** Where the request goes (docs/05): the organisation tells, else the person
 *  says which tribe (and squad) they belong to, so that only that tribe's
 *  leaders decide it. */
function MyTribe() {
  const { t } = useI18n();
  const [mine, setMine] = useState<Mine | null>(null);
  const [editing, setEditing] = useState(false);
  const [tribe, setTribe] = useState<number | "">("");
  const [squad, setSquad] = useState<number | "">("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { api.get<Mine>("/api/access-requests/mine").then(setMine).catch(() => setMine(null)); }, []);
  if (!mine) return null;
  const r = mine.request;
  const squadTxt = r.request_squad ? `, ${r.request_squad}` : "";
  async function send() {
    if (tribe === "") return;
    setBusy(true); setErr(null);
    try {
      const out = await api.put<{ request: AccessRequest }>("/api/access-requests/mine",
        { tribe_id: tribe, squad_id: squad === "" ? null : squad });
      setMine((m) => m && { ...m, request: out.request });
      setEditing(false);
    } catch (e) { setErr(errorText(e)); }
    finally { setBusy(false); }
  }
  if (r.request_tribe_id && !editing) {
    return (
      <div className="small" style={{ textAlign: "left" }}>
        {t(r.request_source === "org" ? "access.mine_known_org" : "access.mine_known", { tribe: r.request_tribe ?? "", squad: squadTxt })}
        {r.request_source === "declared" && (
          <> <button type="button" className="btn-ghost btn-sm" onClick={() => {
            setTribe(r.request_tribe_id ?? ""); setSquad(r.request_squad_id ?? ""); setEditing(true); }}>{t("access.mine_change")}</button></>
        )}
      </div>
    );
  }
  const squads = mine.squads.filter((s) => s.tribe_id === tribe);
  return (
    <div className="stack" style={{ gap: 8, textAlign: "left" }}>
      <div className="small">{t("access.mine_ask")}</div>
      <div>
        <label htmlFor="mine-tribe">{t("access.mine_tribe")}</label>
        <select id="mine-tribe" value={tribe} onChange={(e) => { setTribe(e.target.value ? Number(e.target.value) : ""); setSquad(""); }}>
          <option value="">{t("access.mine_pick")}</option>
          {mine.tribes.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
        </select>
      </div>
      {squads.length > 0 && (
        <div>
          <label htmlFor="mine-squad">{t("access.mine_squad")}</label>
          <select id="mine-squad" value={squad} onChange={(e) => setSquad(e.target.value ? Number(e.target.value) : "")}>
            <option value="">-</option>
            {squads.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
          </select>
        </div>
      )}
      <div className="small muted">{t("access.mine_unknown_hint")}</div>
      {err && <div className="small" style={{ color: "var(--red)" }}>{err}</div>}
      <button type="button" disabled={busy || tribe === ""} onClick={send}>{t("access.mine_send")}</button>
    </div>
  );
}

/** Shown to an authenticated-but-not-validated account. SSO proved who they are;
 *  a manager must still grant access. Disabled accounts see the revoked variant. */
export default function AccessPending() {
  const { user, logout } = useAuth();
  const { t } = useI18n();
  const disabled = user?.status === "disabled";
  // No licence opens this account's tribe (licensing.py).
  const key = user?.licence_blocked && !disabled ? "licence" : disabled ? "revoked" : "pending";

  return (
    <div style={{ minHeight: "100vh", display: "flex", alignItems: "center", justifyContent: "center", padding: 24 }}>
      <div className="card stack" style={{ gap: 14, maxWidth: 460, textAlign: "center", padding: 28 }}>
        <h2 style={{ margin: 0 }}>{t(`access.${key}_title`)}</h2>
        <p className="muted" style={{ margin: 0 }}>
          {t(`access.${key}_body`)}
        </p>
        {key === "pending" && <MyTribe />}
        {user && (
          <div className="small muted">
            {t("access.signed_in_as")} <span className="strong">{user.display_name || user.email}</span>
          </div>
        )}
        <div className="inline" style={{ justifyContent: "center", marginTop: 4 }}>
          <button className="btn-secondary" onClick={() => logout()}>{t("action.logout")}</button>
        </div>
      </div>
    </div>
  );
}
