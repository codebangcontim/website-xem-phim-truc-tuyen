import React, { useEffect, useState } from "react";
import { fetchSystemModelStatus } from "../api/systemModelsApi";

/**
 * Trang "Hệ thống" (Quản trị Vòng đời Mô hình - Trụ cột 2).
 * Hiển thị trực quan trên Web:
 *  - Phiên bản mô hình đang kích hoạt (Active Version)
 *  - Kết quả phát lại theo thời gian (Time-Replay v1 -> v4)
 *  - Nhật ký Cổng đánh giá (Evaluation Gate: ĐẠT / CHẶN bản kém chất lượng)
 */
export default function SystemModelDashboard() {
  const [status, setStatus] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    fetchSystemModelStatus()
      .then(setStatus)
      .catch((err) => setError(err.message));
  }, []);

  if (error) {
    return <div style={{ padding: 24, color: "#f87171" }}>Không tải được trạng thái mô hình: {error}</div>;
  }
  if (!status) {
    return <div style={{ padding: 24 }}>Đang tải thông tin phiên bản mô hình...</div>;
  }

  const replayRows = status.time_replay?.versions || [];
  const historyRows = status.retrain_history || [];

  return (
    <div style={{ maxWidth: 1080, margin: "0 auto", padding: "24px 16px", fontFamily: "system-ui, sans-serif" }}>
      <h2>Trạng thái Trí thông minh Hệ thống (Trụ cột 2)</h2>
      <p style={{ opacity: 0.85 }}>
        Phiên bản đang phục vụ trực tuyến:{" "}
        <strong style={{ color: "#10b981", fontSize: 18 }}>{status.active_version}</strong>
      </p>

      <h3>1. Tiến trình phát triển qua các phiên bản (Time-Replay v1 → v4)</h3>
      <table style={{ width: "100%", borderCollapse: "collapse", marginBottom: 28 }}>
        <thead>
          <tr style={{ borderBottom: "2px solid #374151", textAlign: "left" }}>
            <th style={{ padding: 8 }}>Phiên bản</th>
            <th style={{ padding: 8 }}>Dữ liệu học</th>
            <th style={{ padding: 8 }}>Đánh giá trên</th>
            <th style={{ padding: 8 }}>NDCG@10 (Đợt k+1)</th>
            <th style={{ padding: 8 }}>Bản cũ cùng đợt</th>
            <th style={{ padding: 8 }}>NDCG@10 (Đợt 5 cố định)</th>
            <th style={{ padding: 8 }}>Cổng đánh giá</th>
          </tr>
        </thead>
        <tbody>
          {replayRows.map((row) => (
            <tr key={row["Phiên bản"]} style={{ borderBottom: "1px solid #1f2937" }}>
              <td style={{ padding: 8, fontWeight: 600 }}>{row["Phiên bản"]}</td>
              <td style={{ padding: 8 }}>{row["Dữ liệu huấn luyện"]}</td>
              <td style={{ padding: 8 }}>{row["Đánh giá trên"]}</td>
              <td style={{ padding: 8 }}>{row["NDCG@10 (trên Đợt k+1)"]}</td>
              <td style={{ padding: 8 }}>{row["Bản cũ trên cùng Đợt k+1"]}</td>
              <td style={{ padding: 8, fontWeight: 600 }}>{row["NDCG@10 (trên Đợt 5 cố định)"]}</td>
              <td style={{ padding: 8, color: "#10b981", fontWeight: 600 }}>{row["Cổng đánh giá"]}</td>
            </tr>
          ))}
        </tbody>
      </table>

      <h3>2. Nhật ký kiểm định Cổng đánh giá (Evaluation Gate & Smoke Test)</h3>
      <ul style={{ lineHeight: 1.7 }}>
        {historyRows.map((ev, idx) => (
          <li key={idx}>
            <strong>{ev.candidate_version}</strong>:{" "}
            <span style={{ color: ev.gate_passed ? "#10b981" : "#f59e0b", fontWeight: 600 }}>
              {ev.gate_passed ? "[KÍCH HOẠT]" : "[ĐÃ CHẶN - GIỮ BẢN CŨ]"}
            </span>{" "}
            — {ev.reason}
          </li>
        ))}
      </ul>
    </div>
  );
}
