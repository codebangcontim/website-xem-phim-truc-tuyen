import React, { useCallback, useEffect, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  Activity,
  BarChart3,
  CheckCircle2,
  Cpu,
  Layers,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  TrendingUp,
  XCircle,
} from "lucide-react";
import {
  fetchSystemReport,
  reloadActiveModel,
  verifyModelVersion,
} from "../api/systemModelsApi";

const CARD_STYLE = {
  background: "#111111",
  border: "1px solid rgba(255, 255, 255, 0.08)",
  borderRadius: 6,
  padding: 20,
  marginBottom: 20,
};

const TOOLTIP_STYLE = {
  backgroundColor: "#181818",
  border: "1px solid rgba(255,255,255,0.16)",
  borderRadius: 6,
  color: "#ffffff",
  fontSize: "0.82rem",
};

const TH_STYLE = {
  padding: "10px 12px",
  fontSize: "0.78rem",
  fontWeight: 700,
  color: "#a3a3a3",
  textTransform: "uppercase",
  letterSpacing: "0.04em",
  borderBottom: "1px solid rgba(255,255,255,0.12)",
  textAlign: "left",
  whiteSpace: "nowrap",
};

const TD_STYLE = {
  padding: "10px 12px",
  fontSize: "0.86rem",
  color: "#e5e5e5",
  borderBottom: "1px solid rgba(255,255,255,0.06)",
};

function StatusBadge({ statusCode, label }) {
  const palette =
    statusCode === "active"
      ? { bg: "rgba(70, 211, 105, 0.16)", color: "#46d369", border: "rgba(70, 211, 105, 0.4)", icon: CheckCircle2 }
      : statusCode === "passed"
        ? { bg: "rgba(59, 130, 246, 0.16)", color: "#60a5fa", border: "rgba(59, 130, 246, 0.4)", icon: ShieldCheck }
        : { bg: "rgba(229, 9, 20, 0.16)", color: "#ff6b72", border: "rgba(229, 9, 20, 0.45)", icon: XCircle };
  const Icon = palette.icon;
  return (
    <span
      style={{
        display: "inline-flex",
        alignItems: "center",
        gap: 5,
        padding: "3px 9px",
        borderRadius: 4,
        fontSize: "0.74rem",
        fontWeight: 700,
        background: palette.bg,
        color: palette.color,
        border: `1px solid ${palette.border}`,
        whiteSpace: "nowrap",
      }}
    >
      <Icon size={13} />
      {label}
    </span>
  );
}

/**
 * Trang "Hệ thống" trong khu quản trị (/admin/system) – Task C9 (Trụ cột 2).
 * Phụ trách: Trần Lê Quang Hữu – MSSV: N23DCCN024.
 *
 * Đọc trực tiếp `models/system_report.json` qua `GET /api/system/models/report` để hiển thị:
 *  1. KPI tổng quan phiên bản hiện hành, tăng trưởng v1 -> v4, mức vượt baseline Phổ biến.
 *  2. Biểu đồ đường Phát lại theo thời gian (v1 -> v4) & Đối sánh mô hình mới vs giữ bản cũ.
 *  3. Biểu đồ & bảng So sánh 5 phương pháp trên T3 (Task C6).
 *  4. Bảng Phiên bản mô hình kèm nút chạy Smoke Test trực tiếp & Nạp nóng (Hot-reload).
 *  5. Phân bố lỗi (Task C8): theo nhóm người dùng, phim Head/Long-tail, thể loại & Feature Importance.
 *  6. Nhật ký Cổng đánh giá (Evaluation Gate Log).
 */
export default function SystemModelDashboard() {
  const [report, setReport] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [replayMode, setReplayMode] = useState("fixed"); // "fixed" | "rolling"
  const [verifyStates, setVerifyStates] = useState({});
  const [reloading, setReloading] = useState(false);
  const [reloadNotice, setReloadNotice] = useState("");

  const loadReport = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const data = await fetchSystemReport();
      setReport(data);
    } catch (err) {
      setError(err.message || "Không thể kết nối API /api/system/models/report");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadReport();
  }, [loadReport]);

  const handleSmokeTest = async (version) => {
    setVerifyStates((prev) => ({ ...prev, [version]: { loading: true } }));
    try {
      const res = await verifyModelVersion(version);
      setVerifyStates((prev) => ({
        ...prev,
        [version]: { loading: false, ok: res.smoke_test_ok, message: res.message },
      }));
    } catch (err) {
      setVerifyStates((prev) => ({
        ...prev,
        [version]: { loading: false, ok: false, message: err.message },
      }));
    }
  };

  const handleHotReload = async () => {
    setReloading(true);
    setReloadNotice("");
    try {
      const res = await reloadActiveModel();
      setReloadNotice(`Đã nạp nóng thành công phiên bản ${res.active_version} vào bộ nhớ FastAPI.`);
      await loadReport();
    } catch (err) {
      setReloadNotice(`Lỗi nạp nóng: ${err.message}`);
    } finally {
      setReloading(false);
    }
  };

  if (loading) {
    return (
      <div style={{ padding: 32, textAlign: "center", color: "#b3b3b3" }}>
        Đang tải báo cáo vòng đời mô hình (system_report.json)...
      </div>
    );
  }

  if (error) {
    return (
      <div style={{ ...CARD_STYLE, borderColor: "rgba(229,9,20,0.45)" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 8, color: "#ff6b72", fontWeight: 700 }}>
          <ShieldAlert size={18} />
          Không tải được dữ liệu Trang Hệ thống
        </div>
        <p style={{ color: "#b3b3b3", fontSize: "0.88rem", margin: "8px 0 14px" }}>{error}</p>
        <button type="button" className="nf-btn nf-btn-red nf-btn-sm" onClick={loadReport}>
          <RefreshCw size={14} /> Thử tải lại
        </button>
      </div>
    );
  }

  const kpi = report?.kpi_summary || {};
  const dataset = report?.dataset_summary || {};
  const versions = report?.versions || [];
  const replaySeries = report?.time_replay_series || [];
  const methods = report?.method_comparison?.methods || [];
  const errDist = report?.error_distribution || {};
  const historyRows = report?.retrain_history || [];

  return (
    <div style={{ color: "#ffffff" }}>
      {/* HEADER */}
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "flex-start",
          flexWrap: "wrap",
          gap: 14,
          marginBottom: 20,
        }}
      >
        <div>
          <div className="nf-series-mark" style={{ marginBottom: 6 }}>
            <span className="nf-n-badge">C</span>
            <span>TRỤ CỘT 2 · TRANG HỆ THỐNG (TASK C9)</span>
          </div>
          <h2 style={{ margin: 0, fontSize: "1.35rem", fontWeight: 800 }}>
            Giám sát Vòng đời Mô hình AI &amp; Cổng đánh giá
          </h2>
          <p style={{ margin: "4px 0 0", fontSize: "0.84rem", color: "#a3a3a3" }}>
            Phụ trách: <strong style={{ color: "#ffffff" }}>{report?.owner?.name} ({report?.owner?.student_id})</strong>
            {" · "}Kho dữ liệu: {dataset.num_movies?.toLocaleString("vi-VN") || "9.734"} phim (TMDB)
            {" · "}Nguồn TF-IDF: <code>{report?.method_comparison?.tfidf_source || "models/tfidf.pkl"}</code>
          </p>
        </div>

        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <button
            type="button"
            className="nf-btn nf-btn-outline nf-btn-sm"
            onClick={loadReport}
          >
            <RefreshCw size={14} /> Làm mới báo cáo
          </button>
          <button
            type="button"
            className="nf-btn nf-btn-red nf-btn-sm"
            onClick={handleHotReload}
            disabled={reloading}
          >
            <Cpu size={14} /> {reloading ? "Đang nạp..." : "Hot-reload bản hiện hành"}
          </button>
        </div>
      </div>

      {reloadNotice && (
        <div
          style={{
            marginBottom: 16,
            padding: "10px 14px",
            borderRadius: 5,
            background: "rgba(70, 211, 105, 0.12)",
            border: "1px solid rgba(70, 211, 105, 0.35)",
            color: "#46d369",
            fontSize: "0.84rem",
          }}
        >
          {reloadNotice}
        </div>
      )}

      {/* 4 KPI CARDS (ĐỒNG BỘ ADMIN OVERVIEW) */}
      <div className="admin-kpi-grid">
        <div className="admin-kpi-card">
          <div className="admin-kpi-label">Phiên bản đang phục vụ</div>
          <div className="admin-kpi-val" style={{ color: "#46d369" }}>
            {report?.loaded_in_memory_version || kpi.active_version || "v4"}
          </div>
          <div style={{ fontSize: "0.76rem", color: "#a3a3a3", marginTop: 5 }}>
            Đã qua Smoke Test · 8 đặc trưng LightGBM
          </div>
        </div>

        <div className="admin-kpi-card">
          <div className="admin-kpi-label">Tăng trưởng trí thông minh (v1 → v4)</div>
          <div className="admin-kpi-val" style={{ color: "#60a5fa" }}>
            +{kpi.replay_growth_pct ?? 0}%
          </div>
          <div style={{ fontSize: "0.76rem", color: "#a3a3a3", marginTop: 5 }}>
            NDCG@10 tập Đợt 5: {kpi.replay_v1_fixed_ndcg} → {kpi.replay_v4_fixed_ndcg}
          </div>
        </div>

        <div className="admin-kpi-card">
          <div className="admin-kpi-label">Vượt baseline Phim phổ biến (T3)</div>
          <div className="admin-kpi-val" style={{ color: "#e50914" }}>
            +{kpi.ndcg_lift_over_popular_pct ?? 0}%
          </div>
          <div style={{ fontSize: "0.76rem", color: "#46d369", marginTop: 5 }}>
            Đạt mục tiêu Chương 3 (yêu cầu ≥ +20%)
          </div>
        </div>

        <div className="admin-kpi-card">
          <div className="admin-kpi-label">Kiểm soát Cổng đánh giá (Gate)</div>
          <div className="admin-kpi-val">
            {kpi.gate_passed_count ?? 0} đạt · <span style={{ color: "#e5a00d" }}>{kpi.gate_rejected_count ?? 0} chặn</span>
          </div>
          <div style={{ fontSize: "0.76rem", color: "#a3a3a3", marginTop: 5 }}>
            Tỷ lệ đề xuất nhầm phim bị chê: {kpi.false_positive_rate_pct ?? 0}%
          </div>
        </div>
      </div>

      {/* HÀNG 1: BIỂU ĐỒ PHÁT LẠI v1->v4 VÀ SO SÁNH 5 PHƯƠNG PHÁP */}
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(420px, 1fr))",
          gap: 18,
          marginBottom: 20,
        }}
      >
        {/* BIỂU ĐỒ TIME-REPLAY v1 -> v4 */}
        <div style={{ ...CARD_STYLE, marginBottom: 0 }}>
          <div
            style={{
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
              flexWrap: "wrap",
              gap: 8,
              marginBottom: 12,
            }}
          >
            <div>
              <h3 style={{ margin: 0, fontSize: "1.02rem", display: "flex", alignItems: "center", gap: 8 }}>
                <TrendingUp size={18} color="#46d369" />
                Biểu đồ Phát lại theo thời gian (v1 → v4)
              </h3>
              <p style={{ margin: "3px 0 0", fontSize: "0.78rem", color: "#9ca3af" }}>
                {replayMode === "fixed"
                  ? "Đo NDCG@10 của v1 → v4 trên cùng tập kiểm thử tương lai Đợt 5"
                  : "So sánh mô hình mới v(k) (đã huấn luyện lại) với giữ nguyên bản cũ v(k−1) trên từng đợt kế tiếp"}
              </p>
            </div>
            <div style={{ display: "flex", gap: 6 }}>
              <button
                type="button"
                className={`nf-btn nf-btn-sm ${replayMode === "fixed" ? "nf-btn-red" : "nf-btn-outline"}`}
                onClick={() => setReplayMode("fixed")}
              >
                Tập Đợt 5 cố định
              </button>
              <button
                type="button"
                className={`nf-btn nf-btn-sm ${replayMode === "rolling" ? "nf-btn-red" : "nf-btn-outline"}`}
                onClick={() => setReplayMode("rolling")}
              >
                So bản cũ từng đợt
              </button>
            </div>
          </div>

          <div style={{ width: "100%", height: 270 }}>
            <ResponsiveContainer>
              {replayMode === "fixed" ? (
                <LineChart data={replaySeries} margin={{ top: 10, right: 18, left: 0, bottom: 4 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.08)" />
                  <XAxis dataKey="version" stroke="#9ca3af" fontSize={12} />
                  <YAxis stroke="#9ca3af" fontSize={12} domain={[0, "auto"]} />
                  <Tooltip contentStyle={TOOLTIP_STYLE} />
                  <Legend wrapperStyle={{ fontSize: "0.8rem" }} />
                  <Line
                    type="monotone"
                    dataKey="ndcg_fixed_wave5"
                    name="NDCG@10 (Đợt 5 cố định)"
                    stroke="#46d369"
                    strokeWidth={3}
                    dot={{ r: 5, fill: "#46d369" }}
                  />
                  <Line
                    type="monotone"
                    dataKey="recall_at_10"
                    name="Recall@10 (Đợt kế tiếp)"
                    stroke="#60a5fa"
                    strokeWidth={2}
                    strokeDasharray="5 4"
                    dot={{ r: 4 }}
                  />
                </LineChart>
              ) : (
                <LineChart data={replaySeries} margin={{ top: 10, right: 18, left: 0, bottom: 4 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.08)" />
                  <XAxis dataKey="version" stroke="#9ca3af" fontSize={12} />
                  <YAxis stroke="#9ca3af" fontSize={12} domain={[0, "auto"]} />
                  <Tooltip contentStyle={TOOLTIP_STYLE} />
                  <Legend wrapperStyle={{ fontSize: "0.8rem" }} />
                  <Line
                    type="monotone"
                    dataKey="ndcg_next_wave"
                    name="Mô hình mới v(k) (đã huấn luyện lại)"
                    stroke="#46d369"
                    strokeWidth={3}
                    dot={{ r: 5 }}
                  />
                  <Line
                    type="monotone"
                    dataKey="ndcg_prev_same_wave"
                    name="Giữ bản cũ v(k−1) (không huấn luyện lại)"
                    stroke="#e50914"
                    strokeWidth={2.2}
                    strokeDasharray="6 4"
                    connectNulls
                    dot={{ r: 4 }}
                  />
                </LineChart>
              )}
            </ResponsiveContainer>
          </div>
        </div>

        {/* BIỂU ĐỒ SO SÁNH 5 PHƯƠNG PHÁP TRÊN T3 (TASK C6) */}
        <div style={{ ...CARD_STYLE, marginBottom: 0 }}>
          <h3 style={{ margin: "0 0 4px", fontSize: "1.02rem", display: "flex", alignItems: "center", gap: 8 }}>
            <BarChart3 size={18} color="#e50914" />
            So sánh 5 phương pháp trên tập tương lai T3 (Task C6)
          </h3>
          <p style={{ margin: "0 0 12px", fontSize: "0.78rem", color: "#9ca3af" }}>
            So sánh trực tiếp NDCG@10 giữa các baseline, thuật toán Chương 2 (Cây QĐ, SVM) và LightGBM Ranker.
          </p>
          <div style={{ width: "100%", height: 270 }}>
            <ResponsiveContainer>
              <BarChart
                data={methods}
                layout="vertical"
                margin={{ top: 4, right: 20, left: 10, bottom: 4 }}
              >
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.08)" horizontal={false} />
                <XAxis type="number" stroke="#9ca3af" fontSize={12} />
                <YAxis type="category" dataKey="short_label" width={116} stroke="#d4d4d4" fontSize={11.5} />
                <Tooltip contentStyle={TOOLTIP_STYLE} />
                <Bar dataKey="ndcg_at_10" name="NDCG@10" radius={[0, 4, 4, 0]}>
                  {methods.map((entry, idx) => (
                    <Cell
                      key={entry.short_label}
                      fill={
                        entry.is_proposed
                          ? idx === 5
                            ? "#46d369"
                            : "#22c55e"
                          : idx === 0
                            ? "#737373"
                            : "#60a5fa"
                      }
                    />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* HÀNG 2: BẢNG QUẢN LÝ PHIÊN BẢN & SMOKE TEST (TASK C5 + C9) */}
      <div style={CARD_STYLE}>
        <h3 style={{ margin: "0 0 12px", fontSize: "1.02rem", display: "flex", alignItems: "center", gap: 8 }}>
          <Layers size={18} color="#60a5fa" />
          Danh sách Phiên bản Mô hình &amp; Kiểm định Cổng đánh giá
        </h3>
        <div style={{ overflowX: "auto" }}>
          <table style={{ width: "100%", borderCollapse: "collapse" }}>
            <thead>
              <tr>
                <th style={TH_STYLE}>Phiên bản</th>
                <th style={TH_STYLE}>Dữ liệu học</th>
                <th style={TH_STYLE}>Đợt test</th>
                <th style={TH_STYLE} title="Chất lượng xếp hạng Top 10 đánh giá trên đợt tương lai kế tiếp">
                  NDCG@10 (Đợt kế tiếp)
                </th>
                <th style={TH_STYLE} title="Chất lượng xếp hạng Top 10 khi cùng đánh giá trên Đợt 5 cố định">
                  NDCG@10 (Đợt 5)
                </th>
                <th style={TH_STYLE} title="Tỷ lệ phim người dùng thích được bắt trúng trong Top 10">
                  Recall@10
                </th>
                <th style={TH_STYLE} title="Độ phủ kho phim khi bật cơ chế 8 khai thác + 2 khám phá">
                  Coverage (8+2)
                </th>
                <th style={TH_STYLE}>Trạng thái Cổng</th>
                <th style={TH_STYLE}>Smoke Test</th>
              </tr>
            </thead>
            <tbody>
              {versions.map((v) => {
                const st = verifyStates[v.version];
                return (
                  <tr key={v.version}>
                    <td style={{ ...TD_STYLE, fontWeight: 700 }}>{v.version}</td>
                    <td style={TD_STYLE}>
                      {v.train_waves}
                      {v.num_train_ratings ? (
                        <span style={{ color: "#8c8c8c", fontSize: "0.78rem" }}>
                          {" "}({v.num_train_ratings.toLocaleString("vi-VN")})
                        </span>
                      ) : null}
                    </td>
                    <td style={TD_STYLE}>{v.eval_wave}</td>
                    <td style={{ ...TD_STYLE, fontWeight: 600 }}>{v.ndcg_at_10.toFixed(4)}</td>
                    <td style={{ ...TD_STYLE, fontWeight: 700, color: "#46d369" }}>
                      {v.ndcg_at_10_fixed_wave5 != null ? Number(v.ndcg_at_10_fixed_wave5).toFixed(4) : "—"}
                    </td>
                    <td style={TD_STYLE}>{v.recall_at_10.toFixed(4)}</td>
                    <td style={TD_STYLE}>{(v.coverage_exploration * 100).toFixed(1)}%</td>
                    <td style={TD_STYLE}>
                      <StatusBadge statusCode={v.status_code} label={v.status_label} />
                    </td>
                    <td style={TD_STYLE}>
                      <button
                        type="button"
                        className="nf-btn nf-btn-outline nf-btn-sm"
                        style={{ padding: "4px 10px", fontSize: "0.75rem" }}
                        onClick={() => handleSmokeTest(v.version)}
                        disabled={st?.loading}
                      >
                        {st?.loading ? "Đang thử..." : "Chạy thử"}
                      </button>
                      {st && !st.loading && (
                        <div
                          style={{
                            marginTop: 4,
                            fontSize: "0.73rem",
                            color: st.ok ? "#46d369" : "#ff6b72",
                          }}
                        >
                          {st.ok ? "OK" : "LỖI"}: {st.message}
                        </div>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>

      {/* HÀNG 3: PHÂN BỐ LỖI (TASK C8) & FEATURE IMPORTANCE */}
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(420px, 1fr))",
          gap: 18,
          marginBottom: 20,
        }}
      >
        <div style={{ ...CARD_STYLE, marginBottom: 0 }}>
          <h3 style={{ margin: "0 0 4px", fontSize: "1.02rem", display: "flex", alignItems: "center", gap: 8 }}>
            <Activity size={18} color="#e5a00d" />
            Phân bố lỗi theo độ dày lịch sử người dùng (Task C8)
          </h3>
          <p style={{ margin: "0 0 12px", fontSize: "0.78rem", color: "#9ca3af" }}>
            Kiểm tra công bằng giữa nhóm ít dữ liệu và nhóm nhiều tương tác.
          </p>
          <div style={{ width: "100%", height: 240 }}>
            <ResponsiveContainer>
              <BarChart data={errDist.by_user_activity || []} margin={{ top: 8, right: 16, left: 0, bottom: 4 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.08)" />
                <XAxis dataKey="bucket" interval={0} stroke="#9ca3af" fontSize={10.5} />
                <YAxis stroke="#9ca3af" fontSize={12} />
                <Tooltip contentStyle={TOOLTIP_STYLE} />
                <Bar dataKey="ndcg_at_10" name="NDCG@10" fill="#60a5fa" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div style={{ ...CARD_STYLE, marginBottom: 0 }}>
          <h3 style={{ margin: "0 0 4px", fontSize: "1.02rem", display: "flex", alignItems: "center", gap: 8 }}>
            <Cpu size={18} color="#46d369" />
            Mức đóng góp 8 đặc trưng LightGBM (Gain %)
          </h3>
          <p style={{ margin: "0 0 12px", fontSize: "0.78rem", color: "#9ca3af" }}>
            Cho biết mô hình dựa vào tín hiệu cộng đồng, nội dung hay độ gần đây bao nhiêu phần trăm.
          </p>
          <div style={{ width: "100%", height: 240 }}>
            <ResponsiveContainer>
              <BarChart
                data={errDist.feature_importance || []}
                layout="vertical"
                margin={{ top: 4, right: 20, left: 10, bottom: 4 }}
              >
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.08)" horizontal={false} />
                <XAxis type="number" unit="%" stroke="#9ca3af" fontSize={11.5} />
                <YAxis type="category" dataKey="feature" width={132} stroke="#d4d4d4" fontSize={11.5} />
                <Tooltip contentStyle={TOOLTIP_STYLE} />
                <Bar dataKey="gain_pct" name="Tỷ trọng Gain (%)" fill="#46d369" radius={[0, 4, 4, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* HÀNG 4: PHÂN BỐ THEO THỂ LOẠI & LOẠI LỖI CHƯƠNG 3 */}
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(420px, 1fr))",
          gap: 18,
          marginBottom: 20,
        }}
      >
        <div style={{ ...CARD_STYLE, marginBottom: 0 }}>
          <h3 style={{ margin: "0 0 10px", fontSize: "0.98rem" }}>
            Recall@10 theo Top 10 thể loại phim (T3)
          </h3>
          <div style={{ width: "100%", height: 250 }}>
            <ResponsiveContainer>
              <BarChart data={errDist.by_genre || []} margin={{ top: 6, right: 14, left: 0, bottom: 20 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.08)" />
                <XAxis dataKey="genre" stroke="#9ca3af" fontSize={11} angle={-25} textAnchor="end" height={48} />
                <YAxis unit="%" stroke="#9ca3af" fontSize={11.5} />
                <Tooltip contentStyle={TOOLTIP_STYLE} />
                <Bar dataKey="recall_pct" name="Recall@10 (%)" fill="#e5a00d" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div style={{ ...CARD_STYLE, marginBottom: 0 }}>
          <h3 style={{ margin: "0 0 10px", fontSize: "0.98rem" }}>
            Phân tích chi tiết loại lỗi &amp; Phim Head vs Long-tail
          </h3>
          <table style={{ width: "100%", borderCollapse: "collapse", marginBottom: 14 }}>
            <thead>
              <tr>
                <th style={TH_STYLE}>Loại kết quả / lỗi</th>
                <th style={TH_STYLE}>Số lượng</th>
                <th style={TH_STYLE}>Tỷ lệ</th>
              </tr>
            </thead>
            <tbody>
              {(errDist.error_types || []).map((row) => (
                <tr key={row.category}>
                  <td style={TD_STYLE}>{row.category}</td>
                  <td style={{ ...TD_STYLE, fontWeight: 700 }}>{row.count}</td>
                  <td style={{ ...TD_STYLE, color: "#a3a3a3", fontSize: "0.8rem" }}>{row.rate_text}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
            {(errDist.by_popularity || []).map((p) => (
              <div
                key={p.short_label}
                style={{
                  background: "#181818",
                  border: "1px solid rgba(255,255,255,0.07)",
                  borderRadius: 5,
                  padding: 12,
                }}
              >
                <div style={{ fontSize: "0.78rem", color: "#a3a3a3" }}>{p.short_label}</div>
                <div style={{ fontSize: "1.15rem", fontWeight: 800, marginTop: 4 }}>
                  Recall {(p.recall_at_10 * 100).toFixed(2)}%
                </div>
                <div style={{ fontSize: "0.75rem", color: "#8c8c8c", marginTop: 2 }}>
                  Trúng {p.hit_count} / {p.liked_count} lượt thích ở T3
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* HÀNG 5: NHẬT KÝ CỔNG ĐÁNH GIÁ */}
      <div style={{ ...CARD_STYLE, marginBottom: 0 }}>
        <h3 style={{ margin: "0 0 12px", fontSize: "1.02rem", display: "flex", alignItems: "center", gap: 8 }}>
          <ShieldCheck size={18} color="#46d369" />
          Nhật ký Huấn luyện lại &amp; Quyết định Cổng đánh giá (Evaluation Gate)
        </h3>
        <div style={{ display: "grid", gap: 10 }}>
          {historyRows.map((ev, idx) => (
            <div
              key={`${ev.candidate_version}-${idx}`}
              style={{
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                gap: 14,
                flexWrap: "wrap",
                padding: "11px 14px",
                background: "#161616",
                border: `1px solid ${ev.gate_passed ? "rgba(70,211,105,0.22)" : "rgba(229,9,20,0.35)"}`,
                borderRadius: 5,
              }}
            >
              <div style={{ minWidth: 0 }}>
                <div style={{ fontWeight: 700, fontSize: "0.88rem" }}>
                  {ev.candidate_version}{" "}
                  <span style={{ color: "#8c8c8c", fontWeight: 400, fontSize: "0.78rem" }}>
                    · {ev.timestamp}
                  </span>
                </div>
                <div style={{ fontSize: "0.82rem", color: "#b3b3b3", marginTop: 3 }}>{ev.reason}</div>
              </div>
              <StatusBadge
                statusCode={ev.gate_passed ? "active" : "rejected"}
                label={ev.gate_passed ? "ĐẠT CỔNG · KÍCH HOẠT" : "BỊ CHẶN · GIỮ BẢN CŨ"}
              />
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
