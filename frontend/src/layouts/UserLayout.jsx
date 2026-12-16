import React from "react";
import { Outlet } from "react-router-dom";
import Navbar from "../components/Navbar";

export default function UserLayout() {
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
            <span>Nền tảng xem phim tích hợp AI khuyến nghị cá nhân hoá (TF-IDF + SVD → LightGBM)</span>
          </div>
          <div>Trailer hợp lệ từ YouTube · Tôn trọng quyền riêng tư người dùng</div>
        </div>
      </footer>
    </div>
  );
}
