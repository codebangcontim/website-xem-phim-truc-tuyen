import React from "react";
import { ShieldAlert, ShieldCheck, UserCheck } from "lucide-react";
import { GENRE_VI_MAP } from "../../data/featuredCatalog";
import { useUserSession } from "../../context/UserSessionContext";

const SAMPLE_USERS = [
  {
    id: 10001,
    name: "Nguyễn Minh Anh",
    email: "minhanh@demo.cinematch.vn",
    birthYear: 2003,
    allowAdult: true,
    consentTelemetry: true,
    interactionsCount: 24,
    topGenres: ["Sci-Fi", "Thriller", "Drama"],
    status: "Đã cá nhân hoá",
  },
  {
    id: 10002,
    name: "Trần Gia Bảo (Thiếu niên)",
    email: "giabao@demo.cinematch.vn",
    birthYear: 2012,
    allowAdult: false,
    consentTelemetry: true,
    interactionsCount: 11,
    topGenres: ["Animation", "Adventure", "Comedy"],
    status: "Lọc cứng <18",
  },
  {
    id: 10003,
    name: "Lê Thảo Nguyên",
    email: "thaonguyen@demo.cinematch.vn",
    birthYear: 1999,
    allowAdult: true,
    consentTelemetry: true,
    interactionsCount: 4,
    topGenres: ["Romance", "Comedy"],
    status: "Khởi động nguội",
  },
];

export default function AdminUsersPage() {
  const { user, interactions, profileAnalytics } = useUserSession();

  const rows = [
    ...(user
      ? [
          {
            id: user.id,
            name: `${user.name} (Phiên hiện tại)`,
            email: user.email,
            birthYear: user.birthYear,
            allowAdult: user.allowAdult,
            consentTelemetry: user.consentTelemetry,
            interactionsCount: interactions.length,
            topGenres: profileAnalytics.genreChartData.slice(0, 3).map((g) => g.genre),
            status: interactions.length >= 5 ? "Đã cá nhân hoá" : "Khởi động nguội",
            isCurrent: true,
          },
        ]
      : []),
    ...SAMPLE_USERS,
  ];

  const underageCount = rows.filter((u) => !u.allowAdult).length;

  return (
    <div>
      <div className="admin-kpi-grid">
        <div className="admin-kpi-card">
          <div className="admin-kpi-label">Tổng tài khoản hoạt động</div>
          <div className="admin-kpi-val">{rows.length}</div>
          <div style={{ fontSize: "0.76rem", color: "#46d369", marginTop: 6 }}>
            Đồng bộ phiên người xem trực tiếp
          </div>
        </div>
        <div className="admin-kpi-card">
          <div className="admin-kpi-label">Tài khoản áp dụng luật cứng &lt;18</div>
          <div className="admin-kpi-val" style={{ color: "#e5a00d" }}>
            {underageCount}
          </div>
          <div style={{ fontSize: "0.76rem", color: "#b3b3b3", marginTop: 6 }}>
            Chặn tuyệt đối phim gắn cờ adult=true
          </div>
        </div>
        <div className="admin-kpi-card">
          <div className="admin-kpi-label">Đồng ý thu thập hành vi (Consent)</div>
          <div className="admin-kpi-val" style={{ color: "#46d369" }}>
            {Math.round((rows.filter((u) => u.consentTelemetry).length / Math.max(1, rows.length)) * 100)}%
          </div>
          <div style={{ fontSize: "0.76rem", color: "#b3b3b3", marginTop: 6 }}>
            Tuân thủ quyền xoá lịch sử trên /me/profile
          </div>
        </div>
      </div>

      <div className="nf-panel" style={{ padding: 0, overflow: "hidden" }}>
        <div style={{ overflowX: "auto" }}>
          <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "0.84rem" }}>
            <thead>
              <tr
                style={{
                  background: "#121212",
                  color: "#8c8c8c",
                  textAlign: "left",
                  borderBottom: "1px solid rgba(255,255,255,0.08)",
                }}
              >
                <th style={{ padding: "12px 14px", fontWeight: 600 }}>ID</th>
                <th style={{ padding: "12px 14px", fontWeight: 600 }}>Người dùng</th>
                <th style={{ padding: "12px 14px", fontWeight: 600 }}>Năm sinh & Độ tuổi</th>
                <th style={{ padding: "12px 14px", fontWeight: 600 }}>Tín hiệu</th>
                <th style={{ padding: "12px 14px", fontWeight: 600 }}>Gu thể loại nổi bật</th>
                <th style={{ padding: "12px 14px", fontWeight: 600 }}>Trạng thái</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((u) => (
                <tr
                  key={u.id}
                  style={{
                    borderBottom: "1px solid rgba(255,255,255,0.06)",
                    background: u.isCurrent ? "rgba(229, 9, 20, 0.06)" : "transparent",
                  }}
                >
                  <td style={{ padding: "12px 14px", color: "#8c8c8c", fontFamily: "monospace" }}>
                    #{u.id}
                  </td>
                  <td style={{ padding: "12px 14px" }}>
                    <div style={{ fontWeight: 700, color: "#ffffff" }}>{u.name}</div>
                    <div style={{ fontSize: "0.75rem", color: "#8c8c8c" }}>{u.email}</div>
                  </td>
                  <td style={{ padding: "12px 14px" }}>
                    {u.allowAdult ? (
                      <span style={{ display: "inline-flex", alignItems: "center", gap: 5, color: "#46d369", fontWeight: 600 }}>
                        <ShieldCheck size={14} /> {u.birthYear} (≥ 18 tuổi)
                      </span>
                    ) : (
                      <span style={{ display: "inline-flex", alignItems: "center", gap: 5, color: "#e5a00d", fontWeight: 600 }}>
                        <ShieldAlert size={14} /> {u.birthYear} (&lt; 18 · Khoá 18+)
                      </span>
                    )}
                  </td>
                  <td style={{ padding: "12px 14px", fontWeight: 700 }}>{u.interactionsCount}</td>
                  <td style={{ padding: "12px 14px", color: "#d4d4d4" }}>
                    {u.topGenres.length > 0
                      ? u.topGenres.map((g) => GENRE_VI_MAP[g] || g).join(" • ")
                      : "Chưa có dữ liệu"}
                  </td>
                  <td style={{ padding: "12px 14px" }}>
                    <span className="nf-badge nf-badge-dark">
                      <UserCheck size={11} /> {u.status}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
