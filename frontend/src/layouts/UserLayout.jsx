import React, { useLayoutEffect } from "react";
import { Outlet, useLocation, useNavigationType } from "react-router-dom";
import Navbar from "../components/Navbar";
import { API_BASE_URL } from "../api/accountApi";

export default function UserLayout() {
  // Mở trang mới thì về đầu trang; bấm Back thì giữ vị trí cũ
  const { pathname } = useLocation();
  const navigationType = useNavigationType();
  useLayoutEffect(() => {
    if (navigationType !== "POP") window.scrollTo(0, 0);
  }, [pathname, navigationType]);

  return (
    <div style={{ minHeight: "100vh", display: "flex", flexDirection: "column" }}>
      <Navbar />
      <main style={{ flex: 1 }}>
        <Outlet />
      </main>
      <footer className="nf-footer">
        <div className="nf-footer-inner">
          <div>
            <span className="nf-wordmark" style={{ fontSize: "1.3rem", marginRight: 12 }}>
              CINEMATCH
            </span>
            <span>Xem trailer và chọn phim theo gu của bạn</span>
          </div>
          <div>
            Thông tin và poster phim từ TMDB · Trailer từ YouTube ·{" "}
            <a href={`${API_BASE_URL}/admin`} style={{ color: "inherit", textDecoration: "underline" }}>
              Quản trị
            </a>
          </div>
        </div>
      </footer>
    </div>
  );
}
