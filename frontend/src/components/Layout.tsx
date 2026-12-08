// Layout: the app chrome wrapping every authenticated route. Collapsible left
// sidebar (nav), top bar (page title, notifications, language, admin
// "view-as" impersonation, logout), an optional contextual sub-bar (tabs +
// actions pushed by the current page via pageChrome), the impersonation banner,
// the first-login welcome modal, and the command palette. The routed page renders
// through <Outlet/>. Nav visibility is filtered by role, enabled modules, and
// persona capabilities.
// React 19 removed the GLOBAL JSX namespace from @types/react; it is exported
// from the module instead. Type-only import, so it costs nothing at runtime.
import type { JSX } from "react";
import { useEffect, useRef, useState } from "react";
import ErrorBoundary from "./ErrorBoundary";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { api } from "../api";
import { opensCs } from "../cs";
import { useAuth } from "../auth";
import { useColorMode } from "../colorMode";
import { IdleLogout } from "./IdleLogout";
import { useI18n } from "../i18n";
import { useConfig, moduleOn } from "../config";
import { Capability, LicenceStatus, ModuleKey, Role } from "../types";
import { canSeeAdmin } from "../perms";
import NotificationBell from "./NotificationBell";
import { GettingStartedGuide } from "../pages/GettingStartedPage";
import CommandPalette from "./CommandPalette";
import { Modal, Toggle } from "./ui";
import { usePageChrome } from "./pageChrome";
import {
  IconAccess,
  IconAdmin,
  IconCollapse,
  IconDashboard,
  IconEntry,
  IconExpand,
  IconFeed,
  IconHelp,
  IconMoon,
  IconSun,
  IconLeave,
  IconOrg,
  IconOtd,
  IconRoadmap,
  IconSteerco,
  IconCs,
  IconStudio,
  IconTribes,
} from "./icons";

type NavItem = {
  to: string;
  end?: boolean;
  labelKey: string;
  titleKey: string;
  Icon: (p: { size?: number }) => JSX.Element;
  visible: (role: Role) => boolean;
  /** When set, the entry is hidden if that module is disabled in the admin. */
  module?: ModuleKey;
  /** Optional sub-feature of `module` (e.g. squad_content → roadmap). */
  feature?: string;
  /** When set, the entry needs that persona capability (Admin → Personas). */
  cap?: Capability;
};

// The ordered sidebar entries. Each row is filtered at render time by navVisible()
// against the effective role, enabled modules/features, and persona capabilities.
const NAV: NavItem[] = [
  { to: "/", end: true, labelKey: "nav.dashboard", titleKey: "nav.dashboard", Icon: IconDashboard, visible: () => true, module: "dashboard", cap: "dashboard" },
  { to: "/roadmap", labelKey: "nav.roadmap", titleKey: "nav.roadmap", Icon: IconRoadmap, visible: () => true, module: "squad_content", feature: "roadmap", cap: "roadmap" },
  { to: "/organigramme", labelKey: "nav.org", titleKey: "nav.org", Icon: IconOrg, visible: () => true, module: "org", cap: "org" },
  { to: "/saisie", labelKey: "nav.entry", titleKey: "nav.entry", Icon: IconEntry, visible: () => true, module: "reporting", cap: "reporting" },
  { to: "/fil", labelKey: "nav.feed", titleKey: "nav.feed", Icon: IconFeed, visible: () => true, module: "feed", cap: "feed" },
  { to: "/conges", labelKey: "nav.leaves", titleKey: "nav.leaves", Icon: IconLeave, visible: () => true, module: "leaves", cap: "leaves" },
  // Steerco: a menu of its own (ADR 0018), for its Steerco leaders and its readers.
  { to: "/steerco", labelKey: "nav.steerco", titleKey: "steerco.title", Icon: IconSteerco, visible: () => true, module: "steerco" },
  // Customer Success: the projects a CS team delivers (ADR 0020).
  { to: "/customer-success", labelKey: "nav.cs", titleKey: "cs.title", Icon: IconCs, visible: () => true, module: "customer_success" },
  // OTD: confidential (docs/41), shown only when /api/otds/access says so.
  { to: "/otd", labelKey: "otdmenu.nav", titleKey: "otdmenu.title", Icon: IconOtd, visible: () => true },
  { to: "/mes-squads", labelKey: "nav.mysquads", titleKey: "mysquads.title", Icon: IconTribes, visible: () => true, cap: "mysquads" },
  { to: "/acces", labelKey: "nav.access", titleKey: "access.title", Icon: IconAccess, visible: () => true },
  // Studio des exports: opened per persona (capability "exports", on by default for
  // the administrator and tribe leaders). The server says what each may change.
  { to: "/exports", labelKey: "nav.studio", titleKey: "studio.title", Icon: IconStudio,
    visible: () => true, cap: "exports" },
  { to: "/admin", labelKey: "nav.admin", titleKey: "nav.admin", Icon: IconAdmin, visible: canSeeAdmin },
];

// localStorage key persisting the sidebar collapsed/expanded preference.
const COLLAPSE_KEY = "sidebar.collapsed";

/** Root layout for authenticated routes: renders the sidebar + top bar chrome and
 *  hosts the current page through <Outlet/>. Owns cross-page UI state (sidebar
 *  collapse, mobile drawer, admin impersonation picker, first-login welcome). */
export default function Layout() {
  const { user, logout, effectiveRole, isPreview, impersonate, stopImpersonation, impersonationMode, can, pendingAccessCount, adminTabs, canReviewAccess, steerco, customerSuccess } = useAuth();
  const { t, role: roleLabel, lang, setLang } = useI18n();
  // A save that failed after its field was left (see api.reportSaveError).
  const [saveError, setSaveError] = useState<string | null>(null);
  useEffect(() => {
    const on = (e: Event) => setSaveError(String((e as CustomEvent).detail || ""));
    window.addEventListener("app:save-error", on);
    return () => window.removeEventListener("app:save-error", on);
  }, []);
  const { app_name, modules, branding, lang_switch, version } = useConfig();
  // Les licences (licensing.py): l'administrateur est prevenu de ce qui demande
  // son action (aucune tribe ouverte, fin proche, grace, expiration). Les autres
  // n'arrivent ici qu'avec une tribe ouverte.
  const realAdmin = user?.role === "admin" && !isPreview;
  const [licence, setLicence] = useState<LicenceStatus | null>(null);
  useEffect(() => {
    if (!realAdmin) { setLicence(null); return; }
    api.poll<LicenceStatus>("/api/admin/licence")
      .then(setLicence).catch(() => setLicence(null));
  }, [realAdmin]);
  const [people, setPeople] = useState<{ id: number; display_name: string; role: string }[]>([]);
  // Only a real admin (not already impersonating) may pick someone to view as.
  const canImpersonate = user?.role === "admin" && !isPreview;
  // The mode the next simulation starts in: read only unless asked otherwise.
  const [impMode, setImpMode] = useState<"read" | "act">("read");
  useEffect(() => {
    if (canImpersonate) api.get<any[]>("/api/admin/users").then(setPeople).catch(() => {});
  }, [canImpersonate]);

  // The top bar is sticky and its height varies (sub-bar of tabs or not): publish
  // it as --topbar-h so a table header can stick right under it while scrolling.
  const topbarRef = useRef<HTMLElement | null>(null);
  useEffect(() => {
    const el = topbarRef.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const set = () => document.documentElement.style.setProperty("--topbar-h", `${el.offsetHeight}px`);
    set();
    const ro = new ResizeObserver(set);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  // The getting-started guide: a window when the app opens (once per session),
  // unless the person ticked "don't show at startup", and at any time from the
  // "?" button of the top bar. "Don't show at startup" is kept on the account
  // (a browser that clears its storage would bring the guide back); only "already
  // shown in this session" stays in the browser.
  const guideOn = moduleOn(modules, "getting_started");
  const legacyHideKey = user ? `gs_hide_on_start_${user.id}` : "";
  const [guide, setGuide] = useState(false);
  const [hideOnStart, setHideOnStart] = useState(false);
  useEffect(() => {
    if (!user || isPreview || !guideOn) return;
    let hidden = !!user.hide_getting_started, shown = false;
    try {
      // The choice used to live in this browser: carry it over to the account once.
      if (localStorage.getItem(legacyHideKey) === "1") {
        localStorage.removeItem(legacyHideKey);
        if (!hidden) { hidden = true; saveHideOnStart(true); }
      }
      shown = sessionStorage.getItem(`gs_shown_${user.id}`) === "1";
      sessionStorage.setItem(`gs_shown_${user.id}`, "1");
    } catch { /* storage blocked: rely on the account alone */ }
    setHideOnStart(hidden);
    if (!hidden && !shown) setGuide(true);
  }, [user?.id, isPreview, guideOn]);
  function saveHideOnStart(v: boolean) {
    api.put("/api/me/preferences", { hide_getting_started: v }).catch(() => {});
  }
  function toggleHideOnStart(v: boolean) {
    setHideOnStart(v);
    saveHideOnStart(v);
  }
  // The OTD menu (docs/41) exists only for the admin, the tribe leader and the
  // leaders and co-leaders of a squad: the server says so, for the effective user.
  const [otdVisible, setOtdVisible] = useState(false);
  useEffect(() => {
    if (!user) { setOtdVisible(false); return; }
    let alive = true;
    api.get<{ visible: boolean }>("/api/otds/access")
      .then((r) => { if (alive) setOtdVisible(!!r.visible); })
      .catch(() => { if (alive) setOtdVisible(false); });
    return () => { alive = false; };
  }, [user?.id, effectiveRole, isPreview]);
  // Administration shows for whoever holds at least one tab (Admin > Personas),
  // whatever their role; the role table only drives the admin's "preview as".
  const navVisible = (n: NavItem) =>
    (n.to === "/admin" && !isPreview ? adminTabs.length > 0
      : n.to === "/acces" ? canReviewAccess
      : n.to === "/steerco" ? (steerco.read || steerco.run || steerco.contribute || steerco.designate_tribe_ids.length > 0)
      : n.to === "/customer-success" ? opensCs(customerSuccess)
      : n.to === "/exports" ? (can("exports") || steerco.run)
      : n.to === "/otd" ? otdVisible
      : n.visible(role)) &&
    (!n.module || moduleOn(modules, n.module, n.feature)) &&
    (!n.cap || n.to === "/exports" || can(n.cap));
  const navigate = useNavigate();
  const location = useLocation();
  const chrome = usePageChrome();
  const role = (effectiveRole ?? "member") as Role;

  const [collapsed, setCollapsed] = useState<boolean>(() => localStorage.getItem(COLLAPSE_KEY) === "1");
  const [mobileOpen, setMobileOpen] = useState(false);
  // Close the mobile drawer whenever the route changes.
  useEffect(() => { setMobileOpen(false); }, [location.pathname]);
  function toggleCollapsed() {
    setCollapsed((c) => {
      const next = !c;
      localStorage.setItem(COLLAPSE_KEY, next ? "1" : "0");
      return next;
    });
  }

  async function onLogout() {
    await logout();
    navigate("/login");
  }

  // Titre de la page : priorité au chrome poussé par la page, sinon dérivé de la route.
  const routeItem = NAV.find((n) => (n.end ? location.pathname === n.to : location.pathname.startsWith(n.to)));
  const pageTitle =
    chrome.title ??
    (location.pathname.startsWith("/preferences")
      ? t("prefs.title")
      : routeItem
      ? t(routeItem.titleKey)
      : app_name);
  // The browser tab and the history say which page it is, not only the app name.
  useEffect(() => {
    document.title = typeof pageTitle === "string" && pageTitle !== app_name ? `${pageTitle} | ${app_name}` : app_name;
  }, [pageTitle, app_name]);
  // Escape closes the mobile menu.
  useEffect(() => {
    if (!mobileOpen) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setMobileOpen(false); };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [mobileOpen]);

  return (
    <div className={`app-shell${collapsed ? " collapsed" : ""}${mobileOpen ? " mobile-open" : ""}`}>
      {mobileOpen && <div className="sidebar-overlay no-print" onClick={() => setMobileOpen(false)} />}
      <aside className={`sidebar no-print${mobileOpen ? " mobile-open" : ""}`}>
        <div className="sidebar-brand" role="link" onClick={() => navigate("/")} tabIndex={0} onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); navigate("/"); } }} title={app_name}>
          {/* Le logo televerse remplace le signe de l'application. Le signe par
              defaut est celui du favicon: trois barres qui montent, la progression
              qu'on suit chaque semaine. */}
          {branding?.logo
            ? <img className="sidebar-logo-img" src={branding.logo} alt="" />
            : (
              <svg className="sidebar-mark" viewBox="0 0 24 24" width="24" height="24" aria-hidden="true">
                <rect x="3" y="13" width="4" height="8" rx="1" fill="#CADCFC" />
                <rect x="10" y="8.5" width="4" height="12.5" rx="1" fill="#E8F0FE" />
                <rect x="17" y="3" width="4" height="18" rx="1" fill="#FFFFFF" />
              </svg>
            )}
          {!collapsed && <span className="sidebar-brand-text">{app_name}</span>}
        </div>

        <nav className="sidebar-nav">
          {NAV.filter((n) => n.to !== "/admin" && navVisible(n)).map(({ to, end, labelKey, Icon }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              // The Initiatives tab lives under the dashboard: keep its entry lit.
              className={({ isActive }) => `sidebar-link${isActive || (to === "/" && location.pathname.startsWith("/initiatives")) ? " active" : ""}`}
              title={collapsed ? t(labelKey) : undefined}
              onClick={() => setMobileOpen(false)}
            >
              <Icon size={19} />
              {!collapsed && <span className="sidebar-link-text">{t(labelKey)}</span>}
              {to === "/acces" && pendingAccessCount > 0 && (
                <span className="nav-count" style={{ marginLeft: "auto", background: "var(--red)", color: "#fff",
                  borderRadius: 10, padding: "0 7px", fontSize: 11, fontWeight: 700, lineHeight: "17px" }}>
                  {pendingAccessCount}
                </span>
              )}
            </NavLink>
          ))}
        </nav>

        {/* L'administration en bas, a part, sous un trait: ce n'est pas un ecran de
            travail parmi les autres, c'est le reglage de l'instance. */}
        {NAV.filter((n) => n.to === "/admin" && navVisible(n)).map(({ to, labelKey, Icon }) => (
          <div key={to} className="sidebar-admin">
            <NavLink to={to} className={({ isActive }) => `sidebar-link${isActive ? " active" : ""}`}
                     title={collapsed ? t(labelKey) : undefined} onClick={() => setMobileOpen(false)}>
              <Icon size={19} />
              {!collapsed && <span className="sidebar-link-text">{t(labelKey)}</span>}
            </NavLink>
          </div>
        ))}

        <button className="sidebar-collapse-btn" onClick={toggleCollapsed} title={collapsed ? t("nav.expand") : t("nav.collapse")}>
          {collapsed ? <IconExpand size={18} /> : <IconCollapse size={18} />}
          {!collapsed && <span>{t("nav.collapse")}</span>}
        </button>
        {version && (
          <div className="small" title={t("app.version", { v: version })}
               style={{ opacity: 0.6, textAlign: "center", padding: "0 8px 10px", fontSize: 11 }}>
            {collapsed ? version : t("app.version", { v: version })}
          </div>
        )}
      </aside>

      <div className="app-main">
        <header className="topbar no-print" ref={topbarRef}>
          <div className="topbar-row">
            <button className="topbar-hamburger" aria-label={t("nav.menu")} aria-expanded={mobileOpen} onClick={() => setMobileOpen(true)}>☰</button>
            <h1 className="topbar-title">{pageTitle}</h1>

            <div className="topbar-actions">
              {canImpersonate && (
                <div className="inline" style={{ gap: 6 }}>
                  <span style={{ fontSize: 12, color: "var(--grey)" }}>{t("preview.as")}</span>
                  <select
                    value=""
                    onChange={(e) => e.target.value && impersonate(Number(e.target.value), impMode)}
                    className="w-auto" aria-label={t("preview.as")}
                  >
                    <option value="">{t("preview.pick")}</option>
                    {people
                      .filter((p) => p.id !== user?.id)
                      .map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.display_name} ({roleLabel(p.role as Role)})
                        </option>
                      ))}
                  </select>
                  <div className="seg imp-mode" role="radiogroup" aria-label={t("preview.mode")}>
                    {(["read", "act"] as const).map((m) => (
                      <button key={m} type="button" role="radio" aria-checked={impMode === m}
                              className={impMode === m ? "active" : ""} title={t(`preview.mode_${m}_hint`)}
                              onClick={() => setImpMode(m)}>
                        {t(`preview.mode_${m}`)}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {guideOn && (
                <button className="btn-ghost btn-sm topbar-help" onClick={() => setGuide(true)}
                        title={t("gs.help")} aria-label={t("gs.help")}>
                  <IconHelp size={18} />
                </button>
              )}
              <ModeToggle />
              <NotificationBell />

              {lang_switch !== false && (
                <select value={lang} onChange={(e) => setLang(e.target.value as any)} className="w-auto"
                        aria-label={t("set.lang_pick")}>
                  <option value="fr">FR</option>
                  <option value="en">EN</option>
                </select>
              )}

              <Link className="topbar-user" to="/preferences" title={t("prefs.title")}>
                <div className="topbar-user-name">{user?.display_name}</div>
                <div className="topbar-user-role">{user ? roleLabel(user.role) : ""}</div>
              </Link>
              <button className="btn-ghost btn-sm" onClick={onLogout}>
                {t("action.logout")}
              </button>
            </div>
          </div>

          {((chrome.tabs && chrome.tabs.length > 0) || chrome.actions) && (
            <div className="topbar-subbar">
              {chrome.tabs && chrome.tabs.length > 0 ? (
                <div className="tabs topbar-tabs">
                  {chrome.tabs.map((tab) => (
                    <button
                      key={tab.key}
                      className={chrome.activeTab === tab.key ? "active" : ""}
                      onClick={() => chrome.onTab?.(tab.key)}
                    >
                      {tab.label}
                    </button>
                  ))}
                </div>
              ) : (
                <span />
              )}
              {chrome.actions && <div className="topbar-page-actions">{chrome.actions}</div>}
            </div>
          )}
        </header>

        {saveError && (
          <div className="no-print banner banner-red between" role="alert" style={{ margin: "8px 16px", alignItems: "center" }}>
            <span className="small">{t("common.save_failed", { msg: saveError })}</span>
            <button className="btn-ghost btn-sm" onClick={() => setSaveError(null)} aria-label={t("action.close")}>✕</button>
          </div>
        )}
        {realAdmin && licence?.alert && (
          <div className={`no-print banner${licence.open_count === 0 ? " banner-red" : ""}`} role="status"
               style={{ margin: "8px 16px" }}>
            <span className="small">
              {t(licence.open_count === 0 ? "licences.banner_none" : "licences.banner")}{" "}
              <Link to="/admin?section=licences">{t("licences.banner_link")}</Link>
            </span>
          </div>
        )}
        <IdleLogout />
        {isPreview && (
          <div className={`no-print preview-banner${impersonationMode === "read" ? " preview-read" : ""}`}>
            <span>
              <span className="preview-mode-tag">{t(`preview.mode_${impersonationMode ?? "act"}`)}</span>{" "}
              {t("preview.viewing_as")} <strong>{user?.display_name}</strong>
              {" "}({user ? roleLabel(user.role) : ""}).{" "}
              {t(impersonationMode === "read" ? "preview.banner_read" : "preview.banner")}
            </span>
            <span className="inline" style={{ gap: 6 }}>
              {user && (
                <button className="btn-secondary btn-sm"
                        onClick={() => impersonate(user.id, impersonationMode === "read" ? "act" : "read")}>
                  {t(impersonationMode === "read" ? "preview.switch_act" : "preview.switch_read")}
                </button>
              )}
              <button className="btn-secondary btn-sm" onClick={() => stopImpersonation()}>
                {t("preview.back")}
              </button>
            </span>
          </div>
        )}

        <main className="app-content">
          {/* A page that fails shows a message here, the menu stays; a new page
              starts afresh (keyed on the path). */}
          <ErrorBoundary key={location.pathname}>
            <Outlet />
          </ErrorBoundary>
        </main>

        {guide && (
          <Modal
            title={t("gs.welcome_title")}
            onClose={() => setGuide(false)}
            width={760}
            footer={
              <div className="between" style={{ width: "100%", alignItems: "center" }}>
                <Toggle checked={hideOnStart} onChange={toggleHideOnStart}><span className="small">{t("gs.dont_show")}</span></Toggle>
                <button className="btn-sm" onClick={() => setGuide(false)}>{t("action.close")}</button>
              </div>
            }
          >
            <GettingStartedGuide onGo={() => setGuide(false)} />
            <div className="small muted" style={{ marginTop: 12 }}>{t("gs.reopen_hint")}</div>
          </Modal>
        )}
      </div>

      <CommandPalette pages={[
        ...NAV.filter(navVisible).map((n) => ({ to: n.to, label: t(n.labelKey) })),
        // Reached from a tab or a button, not from the menu: the palette finds them too.
        ...(can("dashboard") && moduleOn(modules, "dashboard") ? [{ to: "/initiatives", label: t("nav.initiatives") }] : []),
        { to: "/prise-en-main", label: t("gs.title") },
        { to: "/preferences", label: t("prefs.title") },
      ]} />
    </div>
  );
}

/** Light or dark, one click from anywhere (Preferences also offers "follow the
 *  system"). The icon shows what a click gives. */
function ModeToggle() {
  const { t } = useI18n();
  const { resolved, set } = useColorMode();
  const next = resolved === "dark" ? "light" : "dark";
  return (
    <button type="button" className="btn-ghost btn-sm topbar-help mode-toggle" onClick={() => set(next)}
            title={t(`mode.to_${next}`)} aria-label={t(`mode.to_${next}`)}>
      {resolved === "dark" ? <IconSun size={18} /> : <IconMoon size={18} />}
    </button>
  );
}
