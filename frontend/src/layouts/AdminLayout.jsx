import React, { useEffect, useState } from "react";
import { Link, NavLink, Outlet } from "react-router-dom";
import { ArrowLeft, ChartPie, Cpu, Film, LogOut, Users } from "lucide-react";
import { adminLoginUrl, API_BASE_URL, fetchAdminName } from "../api/accountApi";

// Giống menu của SQLAdmin: backend/admin_templates/sqladmin/layout.html
const SERVER_PAGES = [
  { href: `${API_BASE_URL}/admin/stats`, label: "Thống kê", icon: <ChartPie size={18} /> },
  { href: `${API_BASE_URL}/admin/movie/list`, label: "Phim", icon: <Film size={18} /> },
  { href: `${API_BASE_URL}/admin/user/list`, label: "Người dùng", icon: <Users size={18} /> },
];

/** Khung khu quản trị. Chưa đăng nhập quản trị thì chuyển sang trang đăng nhập, không hiện nội dung. */
export default function AdminLayout() {
  const [admin, setAdmin] = useState({ name: null, error: "" });

  useEffect(() => {
    const check = () =>
      fetchAdminName()
        .then((name) => {
          if (name) setAdmin({ name, error: "" });
          else window.location.replace(adminLoginUrl());
        })
        .catch((err) => setAdmin({ name: null, error: err.message }));
    check();
    // Bấm Back sau khi đăng xuất: trình duyệt có thể dựng lại trang cũ, nên kiểm tra lại
    const onShow = (e) => {
      if (!e.persisted) return;
      setAdmin({ name: null, error: "" });
      check();
    };
    window.addEventListener("pageshow", onShow);
    return () => window.removeEventListener("pageshow", onShow);
  }, []);

  if (!admin.name) {
    return (
      <div className="admin-gate" role="status">
        <p>{admin.error || "Đang kiểm tra đăng nhập quản trị..."}</p>
        {admin.error && (
          <button type="button" className="nf-btn nf-btn-red" onClick={() => window.location.reload()}>
            Thử lại
          </button>
        )}
      </div>
    );
  }

  return (
    <div className="admin-shell">
      <aside className="admin-sidebar">
        <a href={SERVER_PAGES[0].href} className="admin-brand">
          <span className="nf-wordmark" style={{ fontSize: 25 }}>
            CINEMATCH
          </span>
          <span className="admin-brand__role">Quản trị</span>
        </a>

        <nav className="admin-nav" aria-label="Menu quản trị">
          {SERVER_PAGES.map(({ href, label, icon }) => (
            <a key={href} href={href} className="admin-nav-item">
              {icon}
              <span>{label}</span>
            </a>
          ))}
          <NavLink
            to="/admin/system"
            className={({ isActive }) => `admin-nav-item ${isActive ? "active" : ""}`}
          >
            <Cpu size={18} />
            <span>Hệ thống AI</span>
          </NavLink>
        </nav>

        <div className="admin-foot">
          <p className="admin-who">
            Đang đăng nhập: <b>{admin.name}</b>
          </p>
          <nav className="admin-nav" aria-label="Tài khoản">
            <Link to="/" className="admin-nav-item">
              <ArrowLeft size={18} />
              <span>Về trang xem phim</span>
            </Link>
            <a href={`${API_BASE_URL}/admin/logout`} className="admin-nav-item">
              <LogOut size={18} />
              <span>Đăng xuất</span>
            </a>
          </nav>
        </div>
      </aside>

      <main className="admin-content">
        <Outlet />
      </main>
    </div>
  );
}
