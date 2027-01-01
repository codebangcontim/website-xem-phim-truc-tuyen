import React, { useEffect, useRef, useState } from "react";
import { Link, NavLink, useLocation, useNavigate } from "react-router-dom";
import { Menu, Search, X } from "lucide-react";
import { useUserSession } from "../context/UserSessionContext";
import { API_BASE_URL, fetchAdminName } from "../api/accountApi";

const NAV_ITEMS = [
  { to: "/", label: "Trang chủ", end: true },
  { to: "/browse", label: "Kho phim" },
  { to: "/chat", label: "Chat AI" },
  { to: "/me/profile", label: "Hồ sơ sở thích" },
];

const linkClass = (base) => ({ isActive }) => `${base} ${isActive ? "active" : ""}`;

export default function Navbar() {
  const { user, isAccount } = useUserSession();
  const [searchText, setSearchText] = useState("");
  const [scrolled, setScrolled] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [isAdmin, setIsAdmin] = useState(false);
  const toggleRef = useRef(null);
  const navigate = useNavigate();
  const location = useLocation();

  // Chỉ hiện link "Quản trị" khi trình duyệt đang có phiên đăng nhập quản trị
  useEffect(() => {
    let alive = true;
    const checkAdmin = () => {
      fetchAdminName()
        .then((name) => alive && setIsAdmin(Boolean(name)))
        .catch(() => alive && setIsAdmin(false));
    };
    checkAdmin();
    window.addEventListener("focus", checkAdmin);
    document.addEventListener("visibilitychange", checkAdmin);
    return () => {
      alive = false;
      window.removeEventListener("focus", checkAdmin);
      document.removeEventListener("visibilitychange", checkAdmin);
    };
  }, []);

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 24);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  // Khi menu điện thoại mở: khoá cuộn nền, Esc để đóng, tự đóng nếu màn hình đủ rộng
  useEffect(() => {
    if (!menuOpen) return undefined;
    const wide = window.matchMedia("(min-width: 961px)");
    const onKey = (e) => {
      if (e.key !== "Escape") return;
      setMenuOpen(false);
      toggleRef.current?.focus();
    };
    const onWide = (e) => e.matches && setMenuOpen(false);
    const prevOverflow = document.documentElement.style.overflow;
    document.documentElement.style.overflow = "hidden";
    window.addEventListener("keydown", onKey);
    wide.addEventListener("change", onWide);
    return () => {
      document.documentElement.style.overflow = prevOverflow;
      window.removeEventListener("keydown", onKey);
      wide.removeEventListener("change", onWide);
    };
  }, [menuOpen]);

  const isSolid = scrolled || menuOpen || location.pathname !== "/";
  const closeMenu = () => setMenuOpen(false);

  const handleSearch = (e) => {
    e.preventDefault();
    const q = searchText.trim();
    closeMenu();
    setSearchText("");
    navigate(q ? `/browse?q=${encodeURIComponent(q)}` : "/browse");
  };

  const searchForm = (id) => (
    <form className="nf-search-form" role="search" onSubmit={handleSearch}>
      <Search size={16} className="nf-search-icon" aria-hidden="true" />
      <input
        id={id}
        type="search"
        value={searchText}
        onChange={(e) => setSearchText(e.target.value)}
        placeholder="Tìm tên phim, thể loại..."
        aria-label="Tìm kiếm phim"
      />
    </form>
  );

  const account = isAccount ? (
    <Link to="/me/profile" className="nf-avatar-btn" onClick={closeMenu} title="Mở hồ sơ của bạn">
      <span className="nf-avatar-square" aria-hidden="true">
        {(user.name || "C").charAt(0).toUpperCase()}
      </span>
      <span className="nf-avatar-name">{user.name}</span>
    </Link>
  ) : (
    <Link to="/auth" className="nf-btn nf-btn-red nf-nav-login" onClick={closeMenu}>
      Đăng nhập
    </Link>
  );

  return (
    <header className={`nf-navbar ${isSolid ? "scrolled" : ""}`}>
      <div className="nf-navbar-inner">
        <Link to="/" className="nf-wordmark" aria-label="CineMatch, về trang chủ" onClick={closeMenu}>
          CINEMATCH
        </Link>

        <nav className="nf-nav-links" aria-label="Điều hướng chính">
          {NAV_ITEMS.map((item) => (
            <NavLink key={item.to} to={item.to} end={item.end} className={linkClass("nf-nav-link")}>
              {item.label}
            </NavLink>
          ))}
        </nav>

        <div className="nf-nav-right">
          {searchForm("nav-search")}
          {isAdmin && (
            <a
              href={`${API_BASE_URL}/admin`}
              className="nf-nav-link nf-admin-link"
              title="Mở khu quản trị"
            >
              Quản trị
            </a>
          )}
          {account}
        </div>

        <button
          ref={toggleRef}
          type="button"
          className="nf-menu-toggle"
          aria-expanded={menuOpen}
          aria-controls="nf-mobile-menu"
          aria-label={menuOpen ? "Đóng menu" : "Mở menu"}
          onClick={() => setMenuOpen((v) => !v)}
        >
          {menuOpen ? <X size={26} aria-hidden="true" /> : <Menu size={26} aria-hidden="true" />}
        </button>
      </div>

      <div id="nf-mobile-menu" className="nf-mobile-menu" hidden={!menuOpen} data-lenis-prevent>
        {searchForm("nav-search-mobile")}
        <nav aria-label="Menu điện thoại">
          {NAV_ITEMS.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={linkClass("nf-mobile-link")}
              onClick={closeMenu}
            >
              {item.label}
            </NavLink>
          ))}
          {isAdmin && (
            <a
              href={`${API_BASE_URL}/admin`}
              className="nf-mobile-link"
              onClick={closeMenu}
            >
              Quản trị
            </a>
          )}
        </nav>
        {account}
      </div>
    </header>
  );
}
