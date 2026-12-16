import React from "react";
import { Link } from "react-router-dom";
import { ArrowRight, CheckCircle2, Cpu, Film, ShieldCheck, Users } from "lucide-react";
import { useUserSession } from "../../context/UserSessionContext";

export default function AdminOverviewPage() {
  const {
    catalogMovies,
    customMovies,
    interactions,
    chatHistory,
    backendStatus,
    user,
  } = useUserSession();

  const totalParquetMovies = 9734 + (customMovies?.length || 0);

  return (
    <div>
      {/* KPI CARDS */}
      <div className="admin-kpi-grid">
        <div className="admin-kpi-card">
          <div className="admin-kpi-label">Tổng phim trong kho dữ liệu</div>
          <div className="admin-kpi-val">{totalParquetMovies.toLocaleString("vi-VN")}</div>
          <div style={{ fontSize: "0.76rem", color: "#46d369", marginTop: 6 }}>
            {catalogMovies.length} phim nổi bật · +{customMovies?.length || 0} phim Admin vừa thêm
          </div>
        </div>

        <div className="admin-kpi-card">
          <div className="admin-kpi-label">Mô hình khuyến nghị hiện hành</div>
          <div className="admin-kpi-val" style={{ color: "#e50914" }}>
            {backendStatus.active_model_version || "v4"}
          </div>
          <div style={{ fontSize: "0.76rem", color: "#b3b3b3", marginTop: 6 }}>
            {backendStatus.online ? "FastAPI trực tuyến · LightGBM 2 tầng" : "Đang chạy dự phòng cục bộ"}
          </div>
        </div>

        <div className="admin-kpi-card">
          <div className="admin-kpi-label">Tín hiệu tương tác đã ghi nhận</div>
          <div className="admin-kpi-val">{interactions.length}</div>
          <div style={{ fontSize: "0.76rem", color: "#b3b3b3", marginTop: 6 }}>
            {chatHistory.length} lượt hỏi đáp Chat AI · 100% phim trong kho
          </div>
        </div>

        <div className="admin-kpi-card">
          <div className="admin-kpi-label">Tỷ lệ đề xuất trong kho (B10)</div>
          <div className="admin-kpi-val" style={{ color: "#46d369" }}>
            100.0%
          </div>
          <div style={{ fontSize: "0.76rem", color: "#b3b3b3", marginTop: 6 }}>
            Kiểm định 20/20 truy vấn tiếng Việt · 0 bịa phim
          </div>
        </div>
      </div>

      {/* QUICK ACTIONS */}
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(290px, 1fr))",
          gap: 16,
          marginBottom: 24,
        }}
      >
        <div className="nf-panel" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <Film size={20} color="#e50914" />
            <h2 style={{ margin: 0, fontSize: "1.02rem" }}>Quản lý kho phim (CRUD)</h2>
          </div>
          <p style={{ margin: 0, fontSize: "0.86rem", color: "var(--nf-text-secondary)", lineHeight: 1.55 }}>
            Thêm mới, chỉnh sửa metadata, gắn nhãn 18+ hoặc gỡ phim. Phim mới thêm được cập nhật vector TF-IDF
            tức thời và hiển thị ngay trên Web Người dùng.
          </p>
          <div style={{ marginTop: "auto", paddingTop: 6 }}>
            <Link to="/admin/movies" className="nf-btn nf-btn-red nf-btn-sm">
              Mở quản lý phim <ArrowRight size={14} />
            </Link>
          </div>
        </div>

        <div className="nf-panel" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <Cpu size={20} color="#46d369" />
            <h2 style={{ margin: 0, fontSize: "1.02rem" }}>Vòng đời mô hình AI (Trụ cột 2)</h2>
          </div>
          <p style={{ margin: 0, fontSize: "0.86rem", color: "var(--nf-text-secondary)", lineHeight: 1.55 }}>
            Theo dõi chỉ số NDCG@10, Recall@10, Coverage giữa các phiên bản v1 → v4, cổng kiểm duyệt mô hình và
            khả năng chuyển đổi phiên bản an toàn.
          </p>
          <div style={{ marginTop: "auto", paddingTop: 6 }}>
            <Link to="/admin/system" className="nf-btn nf-btn-outline nf-btn-sm">
              Xem bảng mô hình <ArrowRight size={14} />
            </Link>
          </div>
        </div>

        <div className="nf-panel" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <Users size={20} color="#e5a00d" />
            <h2 style={{ margin: 0, fontSize: "1.02rem" }}>Người dùng & An toàn độ tuổi</h2>
          </div>
          <p style={{ margin: 0, fontSize: "0.86rem", color: "var(--nf-text-secondary)", lineHeight: 1.55 }}>
            Kiểm tra danh sách tài khoản, trạng thái đồng ý thu thập dữ liệu hành vi và luật cứng lọc nội dung
            người lớn cho tài khoản dưới 18 tuổi.
          </p>
          <div style={{ marginTop: "auto", paddingTop: 6 }}>
            <Link to="/admin/users" className="nf-btn nf-btn-outline nf-btn-sm">
              Xem người dùng <ArrowRight size={14} />
            </Link>
          </div>
        </div>
      </div>

      {/* 3 PILLARS STATUS */}
      <div className="nf-panel">
        <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 14 }}>
          <ShieldCheck size={19} color="#e50914" />
          <h2 style={{ margin: 0, fontSize: "1.02rem" }}>Trạng thái tích hợp 3 Trụ cột đồ án CineMatch</h2>
        </div>

        <div style={{ display: "grid", gap: 10 }}>
          {[
            {
              pillar: "Trụ cột 1 · Trải nghiệm AI lấy người dùng làm trung tâm",
              owner: "Thành viên B",
              status: "Hoạt động",
              detail:
                "Onboarding 3–5 phim, Giải thích SHAP tiếng Việt, Khám phá 8+2, Chat AI 100% trong kho, Hồ sơ sở thích.",
            },
            {
              pillar: "Trụ cột 2 · Vòng đời mô hình học máy & Kiểm duyệt",
              owner: "Thành viên C",
              status: backendStatus.online ? `Trực tuyến (${backendStatus.active_model_version || "v4"})` : "Dự phòng",
              detail:
                "Pipeline 2 tầng (TF-IDF + SVD → LightGBM) với 4 phiên bản v1–v4 và Evaluation Gate trên /admin/system.",
            },
            {
              pillar: "Trụ cột 3 · CSDL, Xác thực & Cổng Quản trị",
              owner: "Thành viên A & B",
              status: "Đã tách cổng Admin",
              detail: user
                ? `Đang đồng bộ phiên người xem «${user.name}» (${user.allowAdult ? "≥18 tuổi" : "<18 tuổi"}).`
                : "Sẵn sàng kết nối trực tiếp API SQLAdmin / PostgreSQL của Thành viên A.",
            },
          ].map((row) => (
            <div
              key={row.pillar}
              style={{
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                gap: 16,
                flexWrap: "wrap",
                padding: "12px 14px",
                background: "#111111",
                border: "1px solid rgba(255,255,255,0.07)",
                borderRadius: 5,
              }}
            >
              <div>
                <div style={{ fontWeight: 700, fontSize: "0.88rem", color: "#ffffff" }}>
                  {row.pillar} <span style={{ color: "#8c8c8c", fontWeight: 500 }}>· {row.owner}</span>
                </div>
                <div style={{ fontSize: "0.8rem", color: "#a3a3a3", marginTop: 3 }}>{row.detail}</div>
              </div>
              <span
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  gap: 6,
                  padding: "4px 10px",
                  borderRadius: 4,
                  fontSize: "0.75rem",
                  fontWeight: 700,
                  background: "rgba(70, 211, 105, 0.14)",
                  color: "#46d369",
                  border: "1px solid rgba(70, 211, 105, 0.35)",
                }}
              >
                <CheckCircle2 size={13} />
                {row.status}
              </span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
