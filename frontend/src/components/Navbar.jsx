import React, { useEffect, useState } from "react";
import { Link, NavLink, useLocation, useNavigate } from "react-router-dom";
import { Search } from "lucide-react";
import { useUserSession } from "../context/UserSessionContext";

export default function Navbar() {
  const { user, backendStatus } = useUserSession();
  const [searchText, setSearchText] = useState("");
  const [scrolled, setScrolled] = useState(false);
  const navigate = useNavigate();
  const location = useLocation();

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 24);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  const isSolid = scrolled || location.pathname !== "/";

  const handleSearch = (e) => {
    e.preventDefault();
    const q = searchText.trim();
    if (q) {
      navigate(`/?q=${encodeURIComponent(q)}`);
    } else {
      navigate("/");
    }
  };

  return (
    <header className={`nf-navbar ${isSolid ? "scrolled" : ""}`}>
      <div className="nf-navbar-inner">
        <Link to="/" className="nf-wordmark" aria-label="CineMatch Trang chủ">
          CINEMATCH
        </Link>

        <nav className="nf-nav-links" aria-label="Điều hướng người xem">
          <NavLink
            to="/"
            end
            className={({ isActive }) => `nf-nav-link ${isActive ? "active" : ""}`}
          >
            Trang chủ
          </NavLink>
          <NavLink
            to="/chat"
            className={({ isActive }) => `nf-nav-link ${isActive ? "active" : ""}`}
          >
            Chat AI
          </NavLink>
          <NavLink
            to="/me/profile"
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
            <Link to="/onboarding" className="nf-avatar-btn" title="Cập nhật gu phim ban đầu">
              <span className="nf-avatar-square">
                {(user.name || "C").charAt(0).toUpperCase()}
              </span>
              <span>{user.name}</span>
            </Link>
          ) : (
            <Link to="/auth" className="nf-btn nf-btn-red nf-btn-sm">
              Đăng nhập
            </Link>
          )}
        </div>
      </div>
    </header>
  );
}
