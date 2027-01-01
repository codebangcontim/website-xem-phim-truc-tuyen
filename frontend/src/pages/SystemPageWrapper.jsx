import React from "react";
import SystemModelDashboard from "./SystemModelDashboard";

/**
 * Khung bao bọc Trang "Hệ thống" (Trụ cột 2 - Thành viên C) bên trong AdminLayout
 * mà vẫn giữ nguyên vẹn file SystemModelDashboard.jsx của Thành viên C.
 */
export default function SystemPageWrapper() {
  return (
    <div className="nf-panel">
      <SystemModelDashboard />
    </div>
  );
}
