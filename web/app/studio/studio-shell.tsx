import type { RefObject } from "react";
import { NAV_ITEMS } from "./sample-catalog";
import { BrandLogo, cn, Icon } from "./shared-ui";
import type { ConnectionState, DataDomain, View } from "./types";

export function StudioSidebar({
  navigationRef,
  mobileMenuOpen,
  setMobileMenuOpen,
  activeView,
  setActiveView,
  activeDomain,
  openSettings,
}: {
  navigationRef: RefObject<HTMLElement | null>;
  mobileMenuOpen: boolean;
  setMobileMenuOpen: (open: boolean) => void;
  activeView: View;
  setActiveView: (view: View) => void;
  activeDomain: DataDomain;
  openSettings: () => void;
}) {
  return (
    <>
      <aside
        id="workspace-navigation"
        ref={navigationRef}
        className={cn("sidebar", mobileMenuOpen && "sidebar-open")}
      >
        <div className="brand-block">
          <button
            className="brand-mark"
            onClick={() => {
              setActiveView("domains");
              setMobileMenuOpen(false);
            }}
            aria-label="QueryForge home"
          >
            <BrandLogo size={26} />
          </button>
          <div>
            <div className="brand-name">QueryForge</div>
            <div className="brand-caption">Semantic AI workspace</div>
          </div>
          <span className="beta-badge">BETA</span>
          <button
            className="mobile-nav-close icon-button"
            onClick={() => setMobileMenuOpen(false)}
            aria-label="Close navigation"
          >
            <Icon value="×" />
          </button>
        </div>

        <div className="sidebar-section-label">Workspace</div>
        <nav className="primary-nav" aria-label="Primary navigation">
          {NAV_ITEMS.map((item) => (
            <button
              key={item.id}
              className={cn("nav-item", activeView === item.id && "active")}
              onClick={() => {
                setActiveView(item.id);
                setMobileMenuOpen(false);
              }}
              aria-current={activeView === item.id ? "page" : undefined}
            >
              <Icon value={item.icon} />
              <span>
                <strong>{item.label}</strong>
                <small>{item.caption}</small>
              </span>
            </button>
          ))}
        </nav>

        <div className="sidebar-spacer" />
        <div className="workspace-card">
          <div className="workspace-card-top">
            <span className="workspace-avatar">
              {activeDomain.name
                .split(/\s+/)
                .slice(0, 2)
                .map((word) => word[0])
                .join("")
                .toUpperCase()}
            </span>
            <div>
              <strong>{activeDomain.name}</strong>
              <span>
                {activeDomain.isSample
                  ? "Sample data domain"
                  : "Workspace data domain"}
              </span>
            </div>
          </div>
          <div className="workspace-progress-row">
            <span>
              {activeDomain.isSample ? "Semantic coverage" : "Publication"}
            </span>
            <strong>
              {activeDomain.isSample
                ? "100%"
                : activeDomain.status === "ready"
                  ? "Ready"
                  : "Draft"}
            </strong>
          </div>
          <div className="workspace-progress">
            <span
              style={{
                width: activeDomain.isSample
                  ? "100%"
                  : activeDomain.status === "ready"
                    ? "100%"
                    : "0%",
              }}
            />
          </div>
        </div>

        <button className="profile-row" onClick={openSettings}>
          <span className="profile-avatar">
            <BrandLogo size={18} />
          </span>
          <span>
            <strong>Runtime preferences</strong>
            <small>Local single user</small>
          </span>
          <Icon value="···" />
        </button>
      </aside>

      {mobileMenuOpen && (
        <button
          className="mobile-overlay"
          aria-label="Close navigation"
          onClick={() => setMobileMenuOpen(false)}
        />
      )}
    </>
  );
}

export function StudioTopbar({
  mobileMenuOpen,
  setMobileMenuOpen,
  menuButtonRef,
  activeView,
  connection,
  activeDomain,
  domains,
  domainMenuOpen,
  setDomainMenuOpen,
  domainButtonRef,
  domainMenuRef,
  selectDomain,
  openCreateDomain,
  openDomainsView,
  theme,
  toggleTheme,
  openSettings,
}: {
  mobileMenuOpen: boolean;
  setMobileMenuOpen: (open: boolean) => void;
  menuButtonRef: RefObject<HTMLButtonElement | null>;
  activeView: View;
  connection: ConnectionState;
  activeDomain: DataDomain;
  domains: DataDomain[];
  domainMenuOpen: boolean;
  setDomainMenuOpen: (value: boolean | ((current: boolean) => boolean)) => void;
  domainButtonRef: RefObject<HTMLButtonElement | null>;
  domainMenuRef: RefObject<HTMLDivElement | null>;
  selectDomain: (domain: DataDomain, view?: View) => void;
  openCreateDomain: () => void;
  openDomainsView: () => void;
  theme: "dark" | "light";
  toggleTheme: () => void;
  openSettings: () => void;
}) {
  return (
    <header className="topbar">
      <button
        className="mobile-menu-button"
        ref={menuButtonRef}
        aria-label={mobileMenuOpen ? "Close navigation" : "Open navigation"}
        aria-expanded={mobileMenuOpen}
        aria-controls="workspace-navigation"
        onClick={() => setMobileMenuOpen(!mobileMenuOpen)}
      >
        <Icon value={mobileMenuOpen ? "×" : "☰"} />
      </button>
      <div className="breadcrumb" aria-label="Current location">
        <span>{activeDomain.name}</span>
        <b>/</b>
        <strong>
          {NAV_ITEMS.find((item) => item.id === activeView)?.label}
        </strong>
      </div>
      <div className="topbar-actions">
        <button
          className={cn(
            "connection-chip",
            connection === "live" && "is-live",
          )}
          onClick={openSettings}
          aria-label={
            connection === "live"
              ? "Live backend, open runtime settings"
              : connection === "checking"
                ? "Checking backend connection"
                : "Demo mode, open runtime settings"
          }
        >
          <span className="connection-dot" />
          {connection === "checking"
            ? "Checking API"
            : connection === "live"
              ? "Live backend"
              : "Interactive demo"}
        </button>
        <button
          className="dataset-switcher"
          ref={domainButtonRef}
          onClick={() => setDomainMenuOpen((open) => !open)}
          aria-expanded={domainMenuOpen}
          aria-controls="domain-switcher"
        >
          <span className="dataset-icon">
            <Icon value="◎" />
          </span>
          <span>
            <small>Active data domain</small>
            <strong>{activeDomain.name}</strong>
          </span>
          <Icon value="⌄" />
        </button>
        {domainMenuOpen && (
          <div
            className="domain-switcher-menu"
            id="domain-switcher"
            ref={domainMenuRef}
          >
            <div className="domain-switcher-heading">
              <span>Switch data domain</span>
              <button
                onClick={() => {
                  setDomainMenuOpen(false);
                  openCreateDomain();
                }}
              >
                ＋ New
              </button>
            </div>
            {domains.map((domain) => (
              <button
                key={domain.id}
                className={cn(
                  "domain-switcher-option",
                  domain.id === activeDomain.id && "active",
                )}
                onClick={() => selectDomain(domain)}
                aria-current={domain.id === activeDomain.id ? "true" : undefined}
              >
                <span className="domain-option-icon">
                  {domain.isSample ? "A" : "D"}
                </span>
                <span>
                  <strong>{domain.name}</strong>
                  <small>
                    {domain.sourceCount} source
                    {domain.sourceCount === 1 ? "" : "s"} · {domain.status}
                  </small>
                </span>
                {domain.id === activeDomain.id && <em>✓</em>}
              </button>
            ))}
            <button
              className="domain-switcher-all"
              onClick={() => {
                setDomainMenuOpen(false);
                openDomainsView();
              }}
            >
              Manage all data domains →
            </button>
          </div>
        )}
        <button
          className="icon-button theme-toggle"
          onClick={toggleTheme}
          aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}
          title={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}
        >
          <Icon value={theme === "dark" ? "sun" : "moon"} />
        </button>
        <button
          className="icon-button"
          aria-label="Open settings"
          onClick={openSettings}
        >
          <Icon value="⚙" />
        </button>
      </div>
    </header>
  );
}
