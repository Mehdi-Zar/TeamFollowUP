/**
 * AdminPage - the administration console: a left-nav shell hosting many panels.
 *
 * This file is the SHELL only. It loads the current user's permissions, resolves
 * which tabs that role may open (honouring role preview and a `?section=` deep
 * link), and renders the navigation plus the active panel. The panels themselves
 * live in ./admin, one module per group of the navigation:
 *
 *   admin/organisation    tribes, squads, users, personas
 *   admin/imports         org import, Steerco import, PPTX template
 *   admin/configuration   modules, weekly report, leave, general settings
 *   admin/authentication  SSO, API keys, SMTP, TLS
 *   admin/oversight       moderation, log export, audit, ops
 *   admin/shared          the two hooks more than one panel needs
 *
 * The server is always authoritative: the SPA merely hides what a role cannot
 * use, and every panel's own API calls are re-checked server-side.
 */
import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api, errorText } from "../api";
import { useI18n } from "../i18n";
import { useModule } from "../config";
import { useAuth } from "../auth";
import { ModuleKey, Permissions } from "../types";
import { ErrorBanner, Spinner } from "../components/ui";
import { ADMIN_TABS_BY_ROLE } from "../perms";
import { useSetPageChrome } from "../components/pageChrome";

// Label key for each admin tab (server decides which a role may open).
import { ApiAdmin, AuthAdmin, SmtpAdmin, TrustAdmin } from "./admin/authentication";
import { DirectoryAdmin } from "./admin/directory";
import { LeavesAdmin, ModulesAdmin, SettingsAdmin } from "./admin/configuration";
import { ReportsMailPanel } from "../components/ReportsMail";
import { ImportOrgAdmin, PptxTemplateAdmin } from "./admin/imports";
import { PersonasAdmin, SquadsAdmin, TribeSelfAdmin, TribesAdmin, UsersAdmin } from "./admin/organisation";
import { DataAdmin } from "./admin/data";
import { BrandingAdmin } from "./admin/branding";
import { AuditAdmin, LogExportAdmin, ModerationAdmin, OpsAdmin } from "./admin/oversight";
import { LicencesAdmin } from "./admin/licences";
import { ADMIN_GROUPS, TAB_LABEL } from "./admin/tabs";
import { fold, searchScreens, snippet, useRevealHit, type Hit } from "./admin/menuSearch";



// L'onglet d'un service coupe n'a rien a montrer: ses routes sont gardees par le
// meme module et repondent 404. Le proposer quand meme donne un ecran vide et deux
// erreurs dans la console. Il revient des que le service est rallume, depuis
// « Services actifs », qui ne depend lui-meme d'aucun module.
const TAB_MODULE: Record<string, [ModuleKey] | [ModuleKey, string]> = {
  leaves: ["leaves"],
  moderation: ["feed"],
  report: ["review", "weekly_report"],
};



/**
 * Admin shell: fetches permissions, resolves the allowed tab set (honouring role
 * preview and a `?section=` deep link), and renders the nav + the active panel.
 */
export default function AdminPage() {
  const { t } = useI18n();
  const { effectiveRole } = useAuth();
  const [perms, setPerms] = useState<Permissions | null>(null);
  const [tab, setTab] = useState<string>("");
  const [params] = useSearchParams();
  // Recherche dans le menu (admin/menuSearch): les noms des onglets et leur
  // description, puis ce que chaque ecran affiche. Sans accents ni majuscules.
  const [q, setQ] = useState("");
  // Le resultat choisi dans les ecrans: l'ecran s'ouvre et le texte est montre.
  const [reveal, setReveal] = useState<{ anchor: string; stamp: number } | null>(null);
  // Ligne choisie au clavier (fleches) parmi les resultats.
  const [cursor, setCursor] = useState(0);
  const contentRef = useRef<HTMLDivElement>(null);
  useRevealHit(contentRef, reveal?.anchor ?? null, reveal?.stamp ?? 0, () => setReveal(null));
  useEffect(() => setCursor(0), [q]);

  const [loadError, setLoadError] = useState<string | null>(null);
  useEffect(() => {
    api.get<Permissions>("/api/auth/me/permissions")
      .then((p) => setPerms(p))
      .catch((e) => setLoadError(errorText(e)));
  }, []);

  // When an admin previews another role, reflect that role's scoped tab set
  // (the backend still enforces the real account's permissions on every call).
  const granted =
    perms && effectiveRole && effectiveRole !== perms.role
      ? ADMIN_TABS_BY_ROLE[effectiveRole] ?? []
      : perms?.admin_tabs ?? [];
  // Puis retirer ceux dont le service est coupe: leurs routes repondraient 404.
  const moduleOn = useModule();
  const tabKeys = granted.filter((k) => {
    const m = TAB_MODULE[k];
    return !m || moduleOn(m[0], m[1]);
  });

  // Pick the active tab: honour a valid `?section=` deep link, else keep the
  // current tab if still allowed, else fall back to the first allowed tab.
  useEffect(() => {
    const want = params.get("section");
    setTab((cur) => {
      if (want && tabKeys.includes(want)) return want;
      return cur && tabKeys.includes(cur) ? cur : tabKeys[0] ?? "";
    });
  }, [tabKeys.join(","), params]);
  useSetPageChrome({ title: t("admin.title") }, [perms, t]);

  if (loadError) return <ErrorBanner message={loadError} />;
  if (!perms) return <Spinner />;

  // Keep only groups/items the current role may open (and that match the
  // search); drop empty groups.
  const needle = fold(q.trim());
  const matches = (k: string) => !needle
    || fold(`${t(TAB_LABEL[k] ?? k)} ${t(`admin.desc.${k}`)}`).includes(needle);
  const groups = ADMIN_GROUPS
    .map((g) => ({ ...g, items: g.items.filter((k) => tabKeys.includes(k) && matches(k)) }))
    .filter((g) => g.items.length > 0);
  const menuHits = needle ? groups.flatMap((g) => g.items) : [];
  const allHits = searchScreens(tabKeys, needle, t);
  const hits = allHits.slice(0, 40);
  // Every line the arrows walk through: the menus found, then the texts.
  const lines: Array<{ tab: string; hit?: Hit }> = [
    ...menuHits.map((k) => ({ tab: k })),
    ...hits.map((h) => ({ tab: h.tab, hit: h })),
  ];
  const open = (line: { tab: string; hit?: Hit } | undefined) => {
    if (!line) return;
    setTab(line.tab);
    if (line.hit) setReveal({ anchor: line.hit.anchor, stamp: Date.now() });
  };

  return (
    <div className="admin-layout">
      <nav className="admin-nav" aria-label={t("admin.title")}>
        <div className="admin-nav-head">{t("admin.title")}</div>
        <input type="search" className="admin-nav-search" value={q} onChange={(e) => setQ(e.target.value)}
               placeholder={t("admin.search")} aria-label={t("admin.search")}
               onKeyDown={(e) => {
                 if (e.key === "ArrowDown") { e.preventDefault(); setCursor((c) => Math.min(c + 1, lines.length - 1)); }
                 if (e.key === "ArrowUp") { e.preventDefault(); setCursor((c) => Math.max(c - 1, 0)); }
                 if (e.key === "Enter") open(lines[cursor]);
                 if (e.key === "Escape") setQ("");
               }} />
        {needle && lines.length === 0 && <div className="small muted admin-nav-empty">{t("admin.search_none")}</div>}
        {groups.map((g) => (
          <div key={g.titleKey} className="admin-nav-group">
            <div className="admin-nav-title">{t(g.titleKey)}</div>
            {g.items.map((k) => {
              const at = needle ? menuHits.indexOf(k) : -1;
              return (
                <button key={k} className={`admin-nav-item ${tab === k ? "active" : ""}${at >= 0 && at === cursor ? " cursor" : ""}`}
                        onClick={() => setTab(k)} aria-current={tab === k ? "page" : undefined}>
                  {t(TAB_LABEL[k] ?? k)}
                </button>
              );
            })}
          </div>
        ))}
        {hits.length > 0 && (
          <div className="admin-nav-group">
            <div className="admin-nav-title">{t("admin.search_in_screens")}</div>
            {hits.map((h, i) => {
              const sn = snippet(h.text, needle);
              const at = menuHits.length + i;
              return (
                <button key={`${h.tab}:${h.key}`} className={`admin-nav-hit${at === cursor ? " cursor" : ""}`}
                        onClick={() => open({ tab: h.tab, hit: h })}>
                  <span className="admin-nav-hit-text">{sn.before}<mark>{sn.match}</mark>{sn.after}</span>
                  <span className="admin-nav-hit-tab">{t(TAB_LABEL[h.tab] ?? h.tab)}</span>
                </button>
              );
            })}
            {allHits.length > hits.length && (
              <div className="small muted admin-nav-empty">
                {t("admin.search_more", { n: allHits.length - hits.length })}
              </div>
            )}
          </div>
        )}
      </nav>
      <div className="admin-content stack" style={{ gap: 16 }} ref={contentRef}>
        {/* Chaque ecran dit ce qu'il est et a quoi il sert, comme les etapes des
            fenetres de squad et d'annuaire: le contenu ne commence plus a froid. */}
        {tab && (
          <div className="admin-page-head">
            <h2>{t(TAB_LABEL[tab] ?? tab)}</h2>
            <p>{t(`admin.desc.${tab}`)}</p>
          </div>
        )}
        {tab === "tribes" && <TribesAdmin />}
        {tab === "import" && <ImportOrgAdmin />}
        {tab === "tribe" && <TribeSelfAdmin perms={perms} />}
        {tab === "squads" && <SquadsAdmin perms={perms} />}
        {tab === "users" && <UsersAdmin perms={perms} />}
        {tab === "personas" && <PersonasAdmin />}
        {tab === "modules" && <ModulesAdmin />}
        {tab === "report" && <ReportsMailPanel />}
        {tab === "leaves" && <LeavesAdmin perms={perms} />}
        {tab === "moderation" && <ModerationAdmin />}
        {tab === "auth" && <AuthAdmin />}
        {tab === "directory" && <DirectoryAdmin />}
        {tab === "api" && <ApiAdmin />}
        {tab === "smtp" && <SmtpAdmin />}
        {tab === "trust" && <TrustAdmin />}
        {tab === "logs" && <LogExportAdmin />}
        {tab === "settings" && <SettingsAdmin />}
        {tab === "data" && <DataAdmin />}
        {tab === "branding" && <BrandingAdmin />}
        {/* The export template is appearance: same tab as the server checks (tabaccess). */}
        {tab === "branding" && <PptxTemplateAdmin />}
        {tab === "audit" && <AuditAdmin />}
        {tab === "ops" && <OpsAdmin />}
        {tab === "licences" && <LicencesAdmin />}
      </div>
    </div>
  );
}
