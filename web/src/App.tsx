import { BaristaBoard } from "@features/board/api";
import { MobileMenu, OwnerPortal } from "@features/menu/api";

export function App() {
  const path = window.location.pathname;
  const activeRoute = path.startsWith("/portal")
    ? "portal"
    : path.startsWith("/menu")
      ? "menu"
      : "board";

  return (
    <div className="app-root">
      <nav className="top-nav">
        <div className="top-nav__brand">
          <span className="brand-dot" />
          <span>BrewQueue</span>
        </div>
        <div className="top-nav__links">
          <a
            href="/board"
            className={activeRoute === "board" ? "nav-link nav-link--active" : "nav-link"}
          >
            Barista Board
          </a>
          <a
            href="/portal"
            className={activeRoute === "portal" ? "nav-link nav-link--active" : "nav-link"}
          >
            Owner Portal
          </a>
          <a
            href="/menu/two-shots"
            className={activeRoute === "menu" ? "nav-link nav-link--active" : "nav-link"}
          >
            Mobile Menu
          </a>
        </div>
      </nav>
      <main className="main-content">
        {activeRoute === "portal" && <OwnerPortal />}
        {activeRoute === "menu" && <MobileMenu />}
        {activeRoute === "board" && <BaristaBoard />}
      </main>
    </div>
  );
}
