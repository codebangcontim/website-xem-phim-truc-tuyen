import React, { useState } from "react";
import { Link } from "react-router-dom";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { History, LogOut, ShieldCheck, Trash2, TrendingUp } from "lucide-react";
import { GENRE_VI_MAP } from "../data/featuredCatalog";
import { useUserSession } from "../context/UserSessionContext";

export default function ProfilePage() {
  const {
    user,
    interactions,
    chatHistory,
    profileAnalytics,
    clearHistory,
    logout,
  } = useUserSession();
  const [confirmClear, setConfirmClear] = useState(false);

  const { genreChartData, topInfluentialMovies } = profileAnalytics;

  return (
    <div className="nf-main-wrap nf-page-offset">
      <div className="nf-row-header" style={{ marginBottom: 22 }}>
        <div>
          <div className="nf-series-mark" style={{ marginBottom: 6 }}>
            <span className="nf-n-badge">C</span>
            <span>TRỤ CỘT 3 · HỒ SƠ HỌC TỪ TƯƠNG TÁC (TASK B9)</span>
          </div>
          <h1 style={{ margin: 0, fontSize: "1.75rem", fontWeight: 800 }}>
            Hồ sơ sở thích của bạn
          </h1>
          <p className="nf-row-sub">
            Mọi chỉ số thay đổi ngay sau khi bạn chấm sao, thêm Yêu thích, bấm “Không quan tâm” hoặc phản hồi Chat AI.
          </p>
        </div>

        <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
          <Link to="/onboarding" className="nf-btn nf-btn-outline nf-btn-sm">
            Cập nhật gu phim
          </Link>
          {!confirmClear ? (
            <button
              type="button"
              className="nf-btn nf-btn-danger nf-btn-sm"
              onClick={() => setConfirmClear(true)}
            >
              <Trash2 size={14} /> Xoá lịch sử
            </button>
          ) : (
            <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
              <button
                type="button"
                className="nf-btn nf-btn-red nf-btn-sm"
                onClick={() => {
                  clearHistory();
                  setConfirmClear(false);
                }}
              >
                Xác nhận xoá hết
              </button>
              <button
                type="button"
                className="nf-btn nf-btn-outline nf-btn-sm"
                onClick={() => setConfirmClear(false)}
              >
                Huỷ
              </button>
            </div>
          )}
          {user && (
            <button type="button" className="nf-btn nf-btn-outline nf-btn-sm" onClick={logout}>
              <LogOut size={14} /> Đăng xuất
            </button>
          )}
        </div>
      </div>

      <div
        className="nf-panel"
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))",
          gap: 18,
          marginBottom: 22,
        }}
      >
        <div>
          <div style={{ fontSize: "0.78rem", color: "var(--nf-text-muted)" }}>Tài khoản</div>
          <div style={{ fontWeight: 800, fontSize: "1.1rem", marginTop: 4 }}>
            {user ? user.name : "Khách trải nghiệm"}
          </div>
          <div style={{ fontSize: "0.82rem", color: "var(--nf-text-secondary)" }}>
            {user?.email || "Chưa đăng nhập"}
          </div>
        </div>

        <div>
          <div style={{ fontSize: "0.78rem", color: "var(--nf-text-muted)" }}>Lọc an toàn độ tuổi</div>
          <div
            style={{
              fontWeight: 700,
              marginTop: 4,
              color: "#46d369",
              display: "flex",
              alignItems: "center",
              gap: 6,
            }}
          >
            <ShieldCheck size={16} />
            {user?.allowAdult ? "≥ 18 tuổi (Đủ tuổi)" : "Chế độ an toàn (< 18 / mặc định)"}
          </div>
          <div style={{ fontSize: "0.8rem", color: "var(--nf-text-secondary)" }}>
            Áp dụng luật cứng theo cờ adult TMDB
          </div>
        </div>

        <div>
          <div style={{ fontSize: "0.78rem", color: "var(--nf-text-muted)" }}>Tín hiệu đã học</div>
          <div style={{ fontWeight: 800, fontSize: "1.35rem", marginTop: 2, color: "#e50914" }}>
            {interactions.length} tương tác
          </div>
          <div style={{ fontSize: "0.8rem", color: "var(--nf-text-secondary)" }}>
            Gồm {chatHistory.length} phiên Chat AI
          </div>
        </div>
      </div>

      <div
        style={{
          display: "grid",
          gridTemplateColumns: "minmax(0, 1.35fr) minmax(0, 1fr)",
          gap: 20,
          marginBottom: 24,
        }}
      >
        <div className="nf-panel">
          <h2 style={{ margin: "0 0 6px", fontSize: "1.12rem", display: "flex", alignItems: "center", gap: 8 }}>
            <TrendingUp size={18} color="#46d369" />
            Mức ưa thích từng thể loại (Cập nhật tức thời)
          </h2>
          <p style={{ margin: "0 0 18px", fontSize: "0.83rem", color: "var(--nf-text-secondary)" }}>
            Tính từ trọng số tín hiệu (Bảng 5.1) nhân với độ gần đây của từng tương tác.
          </p>

          {genreChartData.length === 0 ? (
            <div style={{ padding: "48px 16px", textAlign: "center", color: "var(--nf-text-secondary)" }}>
              Chưa có dữ liệu thể loại. Hãy đánh giá vài phim để thấy biểu đồ cập nhật ngay.
            </div>
          ) : (
            <div style={{ width: "100%", height: 310 }}>
              <ResponsiveContainer>
                <BarChart
                  data={genreChartData}
                  layout="vertical"
                  margin={{ top: 4, right: 24, left: 24, bottom: 4 }}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.08)" />
                  <XAxis type="number" stroke="#b3b3b3" fontSize={12} />
                  <YAxis
                    type="category"
                    dataKey="genreVi"
                    width={132}
                    stroke="#e5e5e5"
                    fontSize={12}
                  />
                  <Tooltip
                    contentStyle={{
                      background: "#141414",
                      border: "1px solid rgba(255,255,255,0.22)",
                      borderRadius: 6,
                      color: "#ffffff",
                    }}
                    formatter={(val) => [val, "Điểm ưa thích"]}
                  />
                  <Bar dataKey="score" radius={[0, 4, 4, 0]}>
                    {genreChartData.map((entry) => (
                      <Cell
                        key={entry.genre}
                        fill={entry.score >= 0 ? "#46d369" : "#e50914"}
                      />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>

        <div className="nf-panel">
          <h2 style={{ margin: "0 0 6px", fontSize: "1.12rem" }}>
            5 phim ảnh hưởng nhiều nhất tới hồ sơ
          </h2>
          <p style={{ margin: "0 0 16px", fontSize: "0.83rem", color: "var(--nf-text-secondary)" }}>
            Xếp theo độ lớn ảnh hưởng (trọng số tín hiệu × độ gần đây).
          </p>

          {topInfluentialMovies.length === 0 ? (
            <div style={{ padding: "40px 12px", textAlign: "center", color: "var(--nf-text-secondary)", fontSize: "0.88rem" }}>
              Chưa có phim nào được chấm điểm hoặc tương tác.
            </div>
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              {topInfluentialMovies.map((item, idx) => (
                <Link
                  key={item.movieId}
                  to={`/movie/${item.movieId}`}
                  style={{
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    gap: 12,
                    padding: "11px 14px",
                    borderRadius: 5,
                    background: "#202020",
                    border: "1px solid rgba(255,255,255,0.08)",
                  }}
                >
                  <div>
                    <div style={{ fontWeight: 700, fontSize: "0.9rem" }}>
                      #{idx + 1} · {item.title}
                    </div>
                    <div style={{ fontSize: "0.76rem", color: "var(--nf-text-secondary)", marginTop: 2 }}>
                      {item.genres
                        .slice(0, 3)
                        .map((g) => GENRE_VI_MAP[g] || g)
                        .join(" • ")}{" "}
                      — {item.latestOutcome}
                    </div>
                  </div>
                  <span
                    className="nf-badge"
                    style={{
                      background:
                        item.impact >= 0
                          ? "rgba(70, 211, 105, 0.16)"
                          : "rgba(229, 9, 20, 0.2)",
                      color: item.impact >= 0 ? "#46d369" : "#ff6b72",
                      flexShrink: 0,
                    }}
                  >
                    {item.impact >= 0 ? `+${item.impact}` : item.impact}
                  </span>
                </Link>
              ))}
            </div>
          )}
        </div>
      </div>

      <div className="nf-panel">
        <h2 style={{ margin: "0 0 12px", fontSize: "1.1rem", display: "flex", alignItems: "center", gap: 8 }}>
          <History size={18} color="#e50914" />
          Lịch sử xem, đánh giá và phản hồi Chat
        </h2>

        {interactions.length === 0 ? (
          <p style={{ color: "var(--nf-text-secondary)", margin: 0, fontSize: "0.88rem" }}>
            Chưa có tương tác nào được ghi lại.
          </p>
        ) : (
          <div style={{ overflowX: "auto" }}>
            <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "0.86rem" }}>
              <thead>
                <tr style={{ borderBottom: "1px solid var(--nf-border-strong)", textAlign: "left", color: "var(--nf-text-muted)" }}>
                  <th style={{ padding: "9px 8px" }}>Thời điểm</th>
                  <th style={{ padding: "9px 8px" }}>Ngữ cảnh</th>
                  <th style={{ padding: "9px 8px" }}>Nội dung / Phim</th>
                  <th style={{ padding: "9px 8px" }}>Kết quả</th>
                  <th style={{ padding: "9px 8px", textAlign: "right" }}>Trọng số</th>
                </tr>
              </thead>
              <tbody>
                {interactions.slice(0, 25).map((ev) => (
                  <tr key={ev.id} style={{ borderBottom: "1px solid var(--nf-border)" }}>
                    <td style={{ padding: "9px 8px", color: "var(--nf-text-muted)", whiteSpace: "nowrap" }}>
                      {new Date(ev.timestamp).toLocaleTimeString("vi-VN")}
                    </td>
                    <td style={{ padding: "9px 8px" }}>
                      <span className="nf-badge nf-badge-dark">{ev.context}</span>
                    </td>
                    <td style={{ padding: "9px 8px", fontWeight: 600 }}>
                      {ev.movieId ? (
                        <Link to={`/movie/${ev.movieId}`} style={{ color: "#ffffff" }}>
                          {ev.movieTitle}
                        </Link>
                      ) : (
                        ev.movieTitle
                      )}
                    </td>
                    <td style={{ padding: "9px 8px", color: "var(--nf-text-secondary)" }}>
                      {ev.outcome}
                    </td>
                    <td
                      style={{
                        padding: "9px 8px",
                        textAlign: "right",
                        fontWeight: 700,
                        color: ev.signalWeight >= 0 ? "#46d369" : "#e50914",
                      }}
                    >
                      {ev.signalWeight >= 0 ? `+${ev.signalWeight}` : ev.signalWeight}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
