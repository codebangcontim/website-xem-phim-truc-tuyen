import React from "react";
import { Link, NavLink, Outlet, useLocation } from "react-router-dom";
import {
  ArrowLeft,
  Cpu,
  Film,
  LayoutDashboard,
  Users,
} from "lucide-react";
import { useUserSession } from "../context/UserSessionContext";

const PAGE_META = {
  "/admin": {
    title: "Tổng quan hệ thống",
    desc: "Giám sát kho phim, người dùng và mô hình khuyến nghị CineMatch",
  },
  "/admin/movies": {
    title: "Quản lý kho phim (CRUD)",
    desc: "Thêm, chỉnh sửa, gắn cờ 18+ và đồng bộ vector TF-IDF khởi động nguội tức thời",
  },
  "/admin/users": {
    title: "Quản lý người dùng & an toàn độ tuổi",
    desc: "Theo dõi hồ sơ độ tuổi, đồng ý thu thập hành vi và mức độ tương tác",
  },
  "/admin/system": {
    title: "Vòng đời mô hình AI & Evaluation Gate",
    desc: "So sánh phiên bản v1 → v4, cổng kiểm duyệt mô hình và chuyển đổi bản phát hành",
  },
};

export default function AdminLayout() {
  const { backendStatus } = useUserSession();
  const location = useLocation();
  const meta = PAGE_META[location.pathname] || PAGE_META["/admin"];

  return (
    <div className="admin-shell">
      <aside className="admin-sidebar" aria-label="Điều hướng Quản trị viên">
        <div className="admin-brand">
          <Link
            to="/admin"
            className="nf-wordmark"
            style={{ fontSize: "1.45rem" }}
            aria-label="CineMatch Admin"
          >
            CINEMATCH
          </Link>
          <span className="admin-role-tag">ADMIN</span>
        </div>

        <nav className="admin-nav">
          <NavLink
            to="/admin"
            end
            className={({ isActive }) => `admin-nav-item ${isActive ? "active" : ""}`}
          >
            <LayoutDashboard size={17} />
            <span>Tổng quan</span>
          </NavLink>
          <NavLink
            to="/admin/movies"
            className={({ isActive }) => `admin-nav-item ${isActive ? "active" : ""}`}
          >
            <Film size={17} />
            <span>Quản lý phim</span>
          </NavLink>
          <NavLink
            to="/admin/users"
            className={({ isActive }) => `admin-nav-item ${isActive ? "active" : ""}`}
          >
            <Users size={17} />
            <span>Người dùng</span>
          </NavLink>
          <NavLink
            to="/admin/system"
            className={({ isActive }) => `admin-nav-item ${isActive ? "active" : ""}`}
          >
            <Cpu size={17} />
            <span>Hệ thống AI</span>
          </NavLink>
        </nav>

        <div style={{ marginTop: "auto", paddingTop: 16, borderTop: "1px solid rgba(255,255,255,0.08)" }}>
          <Link
            to="/"
            className="nf-btn nf-btn-outline nf-btn-sm"
            style={{ width: "100%", justifyContent: "center" }}
          >
            <ArrowLeft size={15} />
            Về trang người dùng
          </Link>
        </div>
      </aside>

      <div style={{ minWidth: 0, display: "flex", flexDirection: "column" }}>
        <header className="admin-topbar">
          <div style={{ minWidth: 0 }}>
            <div style={{ fontSize: "0.98rem", fontWeight: 700, color: "#ffffff" }}>
              {meta.title}
            </div>
            <div style={{ fontSize: "0.76rem", color: "#8c8c8c" }}>{meta.desc}</div>
          </div>

          <div style={{ display: "flex", alignItems: "center", gap: 10, flexShrink: 0 }}>
            <span className="nf-status-pill">
              <span className={`nf-status-dot ${backendStatus.online ? "live" : "demo"}`} />
              {backendStatus.online
                ? `FastAPI Online · ${backendStatus.active_model_version || "v4"}`
                : "Backend Offline"}
            </span>
            <Link to="/" className="nf-btn nf-btn-secondary nf-btn-sm">
              Xem Web Người dùng
            </Link>
          </div>
        </header>

        <main className="admin-content">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
