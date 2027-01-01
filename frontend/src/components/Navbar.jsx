import React, { useEffect, useState } from "react";
import { Link, NavLink, useLocation, useNavigate } from "react-router-dom";
import { Menu, Search, X } from "lucide-react";
import { useUserSession } from "../context/UserSessionContext";

export default function Navbar() {
  const { user, backendStatus } = useUserSession();
  const [searchText, setSearchText] = useState("");
  const [scrolled, setScrolled] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const navigate = useNavigate();
  const location = useLocation();

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 24);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  // Đổi trang thì tự thu thanh điều hướng lại
  useEffect(() => {
    setMenuOpen(false);
  }, [location.pathname]);

  // Bấm Esc để thu thanh điều hướng
  useEffect(() => {
    if (!menuOpen) return undefined;
    const onKey = (e) => {
      if (e.key === "Escape") setMenuOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [menuOpen]);

  const isSolid = scrolled || location.pathname !== "/" || menuOpen;

  const closeMenu = () => setMenuOpen(false);

  const handleSearch = (e) => {
    e.preventDefault();
    const q = searchText.trim();
    if (q) {
      navigate(`/?q=${encodeURIComponent(q)}`);
    } else {
      navigate("/");
    }
    closeMenu();
  };

  return (
    <header
      className={`nf-navbar ${isSolid ? "scrolled" : ""} ${menuOpen ? "menu-open" : ""}`}
    >
      <div className="nf-navbar-inner">
        <Link to="/" className="nf-wordmark" aria-label="CineMatch Trang chủ">
          CINEMATCH
        </Link>

        <button
          type="button"
          className="nf-nav-toggle"
          onClick={() => setMenuOpen((open) => !open)}
          aria-expanded={menuOpen}
          aria-controls="nf-nav-collapse"
          aria-label={menuOpen ? "Thu gọn thanh điều hướng" : "Mở rộng thanh điều hướng"}
          title={menuOpen ? "Thu gọn thanh điều hướng" : "Mở rộng thanh điều hướng"}
        >
          {menuOpen ? <X size={20} /> : <Menu size={20} />}
        </button>

        <div
          id="nf-nav-collapse"
          className={`nf-nav-collapse ${menuOpen ? "open" : ""}`}
        >
          <nav className="nf-nav-links" aria-label="Điều hướng người xem">
            <NavLink
              to="/"
              end
              onClick={closeMenu}
              className={({ isActive }) => `nf-nav-link ${isActive ? "active" : ""}`}
            >
              Trang chủ
            </NavLink>
            <NavLink
              to="/chat"
              onClick={closeMenu}
              className={({ isActive }) => `nf-nav-link ${isActive ? "active" : ""}`}
            >
              Chat AI
            </NavLink>
            <NavLink
              to="/me/profile"
              onClick={closeMenu}
              className={({ isActive }) => `nf-nav-link ${isActive ? "active" : ""}`}
            >
              Hồ sơ sở thích
            </NavLink>
          </nav>

          <div className="nf-nav-right">
            <form className="nf-search-form" onSubmit={handleSearch}>
              <Search size={15} className="nf-search-icon" />
              <input
                type="search"
                value={searchText}
                onChange={(e) => setSearchText(e.target.value)}
                placeholder="Tìm tên phim, thể loại..."
                aria-label="Tìm kiếm phim"
              />
            </form>

            <span
              className="nf-status-pill"
              title={
                backendStatus.online
                  ? `Kết nối FastAPI trực tuyến – Mô hình ${backendStatus.active_model_version}`
                  : "Đang chạy chế độ dự phòng cục bộ"
              }
            >
              <span className={`nf-status-dot ${backendStatus.online ? "live" : "demo"}`} />
              {backendStatus.online ? `AI ${backendStatus.active_model_version || "v4"}` : "Offline"}
            </span>

            {user ? (
              <Link
                to="/onboarding"
                className="nf-avatar-btn"
                title="Cập nhật gu phim ban đầu"
                onClick={closeMenu}
              >
                <span className="nf-avatar-square">
                  {(user.name || "C").charAt(0).toUpperCase()}
                </span>
                <span>{user.name}</span>
              </Link>
            ) : (
              <Link to="/auth" className="nf-btn nf-btn-red nf-btn-sm" onClick={closeMenu}>
                Đăng nhập
              </Link>
            )}
          </div>
        </div>
      </div>
    </header>
  );
}
