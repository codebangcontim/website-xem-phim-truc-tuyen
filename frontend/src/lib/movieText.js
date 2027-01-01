/**
 * Chuỗi hiển thị thân thiện cho người xem (không dùng thuật ngữ kỹ thuật).
 */

/** "Matrix, The (1999)" -> "The Matrix"; "Independence Day (a.k.a. ID4) (1996)" -> "Independence Day" */
export function displayTitle(raw) {
  let t = String(raw || "").replace(/\s+\(.*$/, "").trim();
  const m = t.match(/^(.*), (The|A|An)$/);
  if (m) t = `${m[2]} ${m[1]}`;
  return t;
}

/** Thời gian tương đối tiếng Việt: "vừa xong", "5 phút trước", "hôm qua"... */
export function relativeTimeVi(iso, now = Date.now()) {
  const t = new Date(iso).getTime();
  if (!Number.isFinite(t)) return "";
  const sec = Math.max(0, Math.round((now - t) / 1000));
  if (sec < 60) return "vừa xong";
  const min = Math.round(sec / 60);
  if (min < 60) return `${min} phút trước`;
  const hr = Math.round(min / 60);
  if (hr < 24) return `${hr} giờ trước`;
  const day = Math.round(hr / 24);
  if (day === 1) return "hôm qua";
  if (day < 7) return `${day} ngày trước`;
  return new Date(t).toLocaleDateString("vi-VN");
}

function starsFromOutcome(outcome) {
  const m = String(outcome || "").match(/(\d+(?:\.\d+)?)/);
  return m ? Number(m[1]) : null;
}

/**
 * Câu mô tả một tương tác theo lời người dùng.
 * Trả về { text, short, kind } — kind dùng để chọn biểu tượng.
 */
export function describeInteraction(ev) {
  const title = ev.movieTitle ? `«${displayTitle(ev.movieTitle)}»` : "";
  switch (ev.action) {
    case "danh_gia_sao": {
      const s = starsFromOutcome(ev.outcome);
      return { kind: "star", text: `Bạn chấm ${s ?? ""} sao cho ${title}`, short: `Bạn chấm ${s ?? ""} sao` };
    }
    case "them_yeu_thich":
      return { kind: "list", text: `Bạn thêm ${title} vào Danh sách của tôi`, short: "Trong Danh sách của tôi" };
    case "bo_yeu_thich":
      return { kind: "list", text: `Bạn bỏ ${title} khỏi Danh sách của tôi`, short: "Đã bỏ khỏi danh sách" };
    case "khong_quan_tam":
      return { kind: "hide", text: `Bạn ẩn ${title} khỏi đề xuất`, short: "Bạn đã ẩn phim này" };
    case "xem_het_trailer":
      return { kind: "play", text: `Bạn xem hết trailer ${title}`, short: "Bạn xem hết trailer" };
    case "xem_chi_tiet_lau":
      return { kind: "read", text: `Bạn đọc kỹ trang phim ${title}`, short: "Bạn đọc kỹ trang phim" };
    case "chon_phim_khoi_dong_nguoi":
      return { kind: "pick", text: `Bạn chọn ${title} khi đăng ký`, short: "Bạn chọn khi đăng ký" };
    case "hoi_chat_ai": {
      const q = String(ev.movieTitle || "").replace(/^Hỏi Chat:\s*/, "");
      return { kind: "chat", text: `Bạn hỏi Chat AI: ${q}`, short: "Bạn hỏi Chat AI" };
    }
    case "chat_huu_ich":
      return { kind: "chat", text: "Bạn đánh dấu một câu trả lời của Chat AI là hữu ích", short: "Chat AI hữu ích" };
    case "chat_khong_huu_ich":
      return { kind: "chat", text: "Bạn đánh dấu một câu trả lời của Chat AI là chưa hữu ích", short: "Chat AI chưa hữu ích" };
    default:
      return { kind: "other", text: ev.outcome || "Tương tác", short: ev.outcome || "" };
  }
}

const STAR_ACTIONS = ["danh_gia_sao", "chon_phim_khoi_dong_nguoi"];

/**
 * Bỏ hành vi đã bị hành vi sau thay thế (`events` xếp mới -> cũ), cùng quy tắc với
 * `drop_superseded` trong ml/signals.py: chấm lại thì chỉ tính lần mới nhất; bỏ khỏi danh sách
 * hoặc ẩn phim thì lần thêm trước đó hết hiệu lực.
 */
export function dropSuperseded(events) {
  const rated = new Set();
  const unlisted = new Set();
  return events.filter(({ action, movieId }) => {
    if (STAR_ACTIONS.includes(action)) {
      if (rated.has(movieId)) return false;
      rated.add(movieId);
    } else if (action === "them_yeu_thich") {
      return !unlisted.has(movieId);
    } else if (action === "bo_yeu_thich" || action === "khong_quan_tam") {
      unlisted.add(movieId);
      return action === "khong_quan_tam";
    }
    return true;
  });
}

const SERVER_ACTIONS = {
  rating: "danh_gia_sao",
  add_to_list: "them_yeu_thich",
  remove_from_list: "bo_yeu_thich",
  not_interested: "khong_quan_tam",
  complete: "xem_het_trailer",
  detail_view: "xem_chi_tiet_lau",
  chat_query: "hoi_chat_ai",
};

/**
 * Đổi `recent_interactions` của /me/profile sang dạng dùng chung với lịch sử trên máy.
 * Đánh giá một câu trả lời chat ghi một dòng cho mỗi phim, nên gộp lại thành một hoạt động.
 */
export function fromServerEvents(rows = []) {
  const events = [];
  let lastChat = "";
  for (const r of rows) {
    const { surface = "", query = "", feedback } = r.context || {};
    const isChatFeedback = surface === "chat_feedback";
    const chatKey = isChatFeedback ? `${query}|${feedback}` : "";
    if (isChatFeedback && chatKey === lastChat) continue;
    lastChat = chatKey;
    let action = SERVER_ACTIONS[r.action] || r.action;
    if (isChatFeedback) action = feedback === "helpful" ? "chat_huu_ich" : "chat_khong_huu_ich";
    if (r.action === "rating" && surface === "onboarding") action = "chon_phim_khoi_dong_nguoi";
    const isChat = isChatFeedback || r.action === "chat_query";
    events.push({
      id: `sv_${r.interaction_id}`,
      timestamp: r.occurred_at,
      context: surface,
      action,
      movieId: isChat ? null : r.movie_id,
      movieTitle: r.action === "chat_query" ? `Hỏi Chat: "${query}"` : isChat ? query : r.title,
      outcome: r.rating ? `${r.rating} sao` : r.result || "",
      signalWeight: r.signal_weight,
    });
  }
  return events;
}
