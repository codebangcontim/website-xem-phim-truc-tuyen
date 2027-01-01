"""
Chat AI tìm phim trong kho theo kiến trúc RAG 5 bước (Task B8 - Trụ cột 1).
Phụ trách: Thành viên B.

Nguyên tắc bắt buộc (Mục 1.2 & 3.6 Kế hoạch CineMatch v3.1):
  ① Tách ý định -> thể loại cố định · tâm trạng · thời lượng · năm phát hành · đạo diễn / diễn viên
     · phim tham chiếu; câu không liên quan tới phim thì dừng ở đây
     (LLM trả JSON; nếu lỗi API hoặc chưa có key -> tự động dùng luật từ khoá tiếng Việt).
  ② Tìm trong kho -> TF-IDF + phim tham chiếu -> `context_rules.filter` -> LightGBM xếp theo gu
     người hỏi -> CHỈ lấy tối đa 5 phim từ CSDL (`/chat/search`).
  ③ Gửi mô hình ngôn ngữ CHỈ 5 phim + tóm tắt; yêu cầu trả JSON `{reply, items: [{movie_id, description}]}`.
     KHÔNG gửi thông tin cá nhân người dùng.
  ④ Kiểm tra mã phim cứng: loại bỏ mọi `movie_id` không nằm trong 5 phim của CSDL (100% phim trong kho).
  ⑤ Dự phòng mượt mà: API lỗi / hết hạn mức / chưa cài key -> bỏ bước ③, vẫn trả 5 thẻ phim từ bước ②
     kèm tóm tắt có sẵn trong kho.
"""

from __future__ import annotations

import json
import os
import re
import time
from collections import defaultdict, deque
from functools import lru_cache
from typing import Any, Callable, Mapping, Sequence

import requests

from ml.chat_query import (
    NOT_TITLES,
    WELL_KNOWN,
    describe_years,
    detect_movie_info_question,
    detect_smalltalk,
    extract_capitalized_title,
    extract_people,
    extract_years,
    fold_text,
    is_off_topic,
    movie_year,
    person_matches,
    resolve_person,
)
from ml.context_rules import (
    apply_hard_safety_filter,
    compute_duration_match,
    filter as filter_with_context_rules,
    load_rules_config,
    resolve_mood_genres,
)
from ml.explain import translate_genre_vi

try:
    from dotenv import load_dotenv

    load_dotenv()
except Exception:  # noqa: BLE001
    pass

PRIVACY_NOTICE_VI = (
    "Chat AI sử dụng mô hình ngôn ngữ bên ngoài để diễn đạt câu trả lời; hệ thống chỉ gửi câu hỏi "
    "và thông tin 5 phim trong kho (không gửi thông tin cá nhân). Toàn bộ danh sách phim do học máy "
    "CineMatch chọn 100% từ kho phim của website."
)


class ChatRateLimiter:
    """Giới hạn số câu hỏi mỗi phút cho mỗi người dùng (Mục 3.6 & 7.2 Kế hoạch v3.1)."""

    def __init__(self, max_per_minute: int | None = None):
        env_limit = os.getenv("CHAT_RATE_LIMIT_PER_MINUTE", "10")
        self.max_per_minute = max_per_minute if max_per_minute is not None else int(env_limit)
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, user_key: str) -> tuple[bool, int]:
        now = time.monotonic()
        bucket = self._hits[user_key]
        while bucket and now - bucket[0] > 60.0:
            bucket.popleft()
        if len(bucket) >= self.max_per_minute:
            retry_after = max(1, int(60.0 - (now - bucket[0])))
            return False, retry_after
        bucket.append(now)
        return True, 0


_SIMILAR = re.compile(r"(?<!\w)(giống|kiểu|tương tự|như|na ná)(?!\w)", re.IGNORECASE)
_STRICT_TIME = re.compile(r"(?<!\w)(dưới|không quá|tối đa|ít hơn|chỉ rảnh|chỉ có)(?!\w)")


@lru_cache(maxsize=20000)
def _natural_title(title: Any) -> str:
    """ "Matrix, The (1999)" -> "The Matrix" """
    text = re.sub(r"\s+\(.*$", "", str(title or "")).strip()
    match = re.match(r"^(.*), (The|A|An)$", text)
    return f"{match.group(2)} {match.group(1)}" if match else text


def match_keywords(text: str, keyword_map: Mapping[str, Sequence[str]]) -> dict[str, int]:
    """
    Khớp từ khoá theo NGUYÊN TỪ, cụm dài trước: "buồn ngủ" không còn bị hiểu là "buồn",
    "Star Wars" không còn bị hiểu là "war". Trả về {nhãn: tổng số ký tự khớp}.
    """
    found: dict[str, int] = {}
    pairs = sorted(
        ((kw, label) for label, kws in keyword_map.items() for kw in kws),
        key=lambda pair: len(pair[0]),
        reverse=True,
    )
    matched: list[tuple[str, int, int]] = []
    for kw, label in pairs:
        for hit in re.finditer(rf"(?<!\w){re.escape(kw)}(?!\w)", text):
            start, end = hit.span()
            # Nằm trong một cụm dài hơn đã khớp thì bỏ; cùng cụm, khác nhãn thì vẫn nhận
            if any(s <= start and end <= e and kw != k for k, s, e in matched):
                continue
            matched.append((kw, start, end))
            found[label] = found.get(label, 0) + len(kw)
    return found


def _extract_reference(text: str) -> str | None:
    """Tên phim người dùng nhắc: "giống X", "kiểu X" hoặc "phim Tên Viết Hoa"."""
    match = re.search(
        r"(?:giống|kiểu|tương tự|như)\s+(?:phim\s+)?([A-Za-z0-9À-ỹ:\-\'\s]{2,45})", text, flags=re.IGNORECASE
    )
    if match:
        ref = re.split(
            r"\s+(?:để|dưới|khoảng|tầm|không|nhưng|mà|với|xem|của|hoặc|sau|trước|năm|từ|do|đóng)\b",
            match.group(1).strip(" .,?!\"'«»"),
            maxsplit=1,
            flags=re.IGNORECASE,
        )[0].strip(" .,?!\"'«»")
        # "phim tương tự tình cảm gia đình": toàn chữ thường tiếng Việt, không phải tên phim
        is_name = any(ch.isupper() or ch.isdigit() for ch in ref) or ref.isascii()
        if len(ref) >= 2 and is_name and ref.lower() not in NOT_TITLES | {"phim", "vay"} and not ref.startswith("của "):
            return ref
    upper = "A-ZĐÀ-ÖØ-ÞĂĨŨƠƯẠ-Ỹ"
    for match in re.finditer(rf"[Pp]him\s+([{upper}][\w:\'\-]*(?:\s+[{upper}0-9][\w:\'\-]*)*)", text):
        ref = match.group(1).strip(" :-")
        # Dải Unicode tiếng Việt xen kẽ hoa / thường nên kiểm tra lại chữ đầu
        if ref[:1].isupper() and len(ref) >= 2 and ref.lower() not in NOT_TITLES:
            return ref
    return extract_capitalized_title(text)


def find_reference_movie(
    reference: str | None, movies: Sequence[Mapping[str, Any]]
) -> tuple[Mapping[str, Any] | None, bool]:
    """
    Tìm phim tham chiếu trong kho. Trả về (phim, đúng_tên). Không có đúng tên nhưng có phim cùng
    loạt ("Avengers: Secret Wars" -> "The Avengers") thì trả phim đó với đúng_tên=False.
    """
    target = re.sub(r"^the ", "", fold_text(reference))
    if not target:
        return None, False

    def popularity(m: Mapping[str, Any]) -> float:
        return float(m.get("popularity_score") or 0.0)

    series = re.sub(r"^the ", "", fold_text(re.split(r"[:\-–]", str(reference))[0]))
    exact, starts, same_series = [], [], []
    for m in movies:
        title = re.sub(r"^the ", "", fold_text(_natural_title(m.get("title"))))
        aliases = [re.sub(r"^the ", "", fold_text(a)) for a in re.findall(r"\(([^()]+)\)", str(m.get("title")))]
        if title == target or target in aliases:
            exact.append(m)
        elif len(target) >= 5 and title.startswith(target + " "):
            starts.append(m)
        elif series != target and len(series) >= 5 and (title == series or title.startswith(series + " ")):
            same_series.append(m)
    if exact or starts:
        return max(exact or starts, key=popularity), True
    # "Titanic 1997": năm chỉ để phân biệt, tên phim là phần đứng trước
    dated = re.match(r"^(.*\S)\s+\(?((?:19|20)\d{2})\)?$", str(reference))
    if dated:
        same_year = [m for m in movies if movie_year(m) == int(dated.group(2))]
        found, is_exact = find_reference_movie(dated.group(1), same_year)
        if is_exact:
            return found, True
    return (max(same_series, key=popularity), False) if same_series else (None, False)


def find_requested_movie(
    intent: Mapping[str, Any], movies: Sequence[Mapping[str, Any]]
) -> tuple[Mapping[str, Any] | None, bool]:
    """
    Phim tham chiếu của một ý định. Hỏi đích danh kèm tên người ("Parasite của Bong Joon-ho") thì phim trùng tên
    của người khác không được tính; kèm năm thì ưu tiên bản đúng năm.
    """
    reference = intent.get("reference_movie")
    if reference and intent.get("wants_reference"):
        if intent.get("people"):
            movies = [m for m in movies if all(person_matches(p, m) for p in intent["people"])]
        low, high = intent.get("year_from"), intent.get("year_to")
        if low or high:
            dated = [m for m in movies if (low or 0) <= (movie_year(m) or -1) <= (high or 9999)]
            found, exact = find_reference_movie(reference, dated)
            if exact:
                return found, True
    return find_reference_movie(reference, movies)


def extract_intent_rules(
    message: str,
    catalog_titles: Sequence[str] | None = None,
    catalog_movies: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """
    Bộ tách ý định bằng luật từ khoá tiếng Việt/Anh (dùng khi không gọi LLM hoặc làm dự phòng).
    Trả về: `genres`, `excluded_genres`, `mood`, `free_minutes`, `strict_time`, `reference_movie`,
    `year_from`, `year_to`, `people`, `unknown_person`, `off_topic`.
    `catalog_movies` dùng để đối chiếu tên đạo diễn / diễn viên với kho phim.
    """
    cfg = load_rules_config()
    text = (message or "").strip()
    lower = text.lower()

    # 1. Nhận diện câu hỏi thông tin 1 phim cụ thể (thong_tin_phim) và phim tham chiếu
    info_aspect, info_title_hint = detect_movie_info_question(text)
    reference_movie = _extract_reference(text)
    movies = catalog_movies or []
    if info_aspect and info_title_hint:
        # Ưu tiên cụm tên phim rút ra từ mẫu hỏi (ví dụ "Inception dài bao lâu?" -> "Inception")
        if not reference_movie or (movies and find_reference_movie(info_title_hint, movies)[1]):
            reference_movie = info_title_hint
    known_title = bool(reference_movie) and find_reference_movie(reference_movie, movies)[1]
    if reference_movie and movies and not known_title:
        # "phim Christopher Nolan" là tên người; "Phim Hành Động Mỹ" là thể loại viết hoa
        keywords = {**cfg.get("genre_keywords_vi", {}), **cfg.get("mood_keywords_vi", {})}
        named = resolve_person(reference_movie, movies)
        if named and " " not in reference_movie and named["movies"] < WELL_KNOWN:
            named = None  # "Oppenheimer" là tên phim dù có đạo diễn ít phim trùng họ
        if named or (
            not reference_movie.isascii() and match_keywords(reference_movie.lower(), keywords)
        ):
            reference_movie = None
    else:
        named = None
    if reference_movie is None and catalog_titles:
        folded = f" {fold_text(text)} "
        whole = folded.strip()
        for title in catalog_titles:
            clean = _natural_title(title)
            # Tên một từ ("Speed", "Drama") dễ trùng từ thường nên chỉ nhận tên từ hai từ trở lên
            # (trừ khi cả câu chính là tên đó)
            if fold_text(clean) == whole or (
                " " in clean and len(clean) >= 7 and f" {fold_text(clean)} " in folded
            ):
                reference_movie = clean
                break
    people, unknown_person = extract_people(text, movies, skip=reference_movie) if movies else ([], None)
    if named and not people:
        people = [named]
    for name in [reference_movie, *(p["name"] for p in people)]:
        if name:
            lower = lower.replace(name.lower(), " ")

    # 2. Thể loại không muốn ("không phải kinh dị", "trừ kinh dị")
    genre_kw_map: dict[str, list[str]] = cfg.get("genre_keywords_vi", {})
    negatives = re.findall(r"(?:không\s+phải|trừ|không\s+thích|đừng)\s+([^,\.;]+)", lower)
    excluded = match_keywords(" , ".join(negatives), genre_kw_map)
    positive_text = lower
    for seg in negatives:
        positive_text = positive_text.replace(seg, " ")

    # 3. Thể loại mong muốn và tâm trạng (tâm trạng nào khớp nhiều chữ nhất thì lấy)
    wanted = match_keywords(positive_text, genre_kw_map)
    moods = match_keywords(positive_text, cfg.get("mood_keywords_vi", {}))
    mood = max(moods, key=lambda m: moods[m]) if moods else None

    # 4. Thời gian rảnh (phút / tiếng)
    free_minutes: float | None = None
    m_half = re.search(r"(\d+)\s*(tiếng|giờ|h)\s*rưỡi", lower)
    m_hm = re.search(r"(\d+)\s*(tiếng|giờ|h)\s*(\d+)\s*(phút|p)?", lower)
    m_hours = re.search(r"(\d+(?:[\.,]\d+)?)\s*(tiếng|giờ|hour|hours)\b", lower)
    m_mins = re.search(r"(\d{2,3})\s*(phút|phut|p|min|mins)\b", lower)
    if m_half:
        free_minutes = float(int(m_half.group(1)) * 60 + 30)
    elif m_hm:
        free_minutes = float(int(m_hm.group(1)) * 60 + int(m_hm.group(3)))
    elif m_mins:
        free_minutes = float(int(m_mins.group(1)))
    elif m_hours:
        free_minutes = round(float(m_hours.group(1).replace(",", ".")) * 60.0, 1)

    # 5. Năm phát hành & định tuyến 3 luồng: khac | thong_tin_phim | tim_phim
    year_from, year_to = extract_years(lower)
    has_signal = bool(wanted or excluded or mood or reference_movie or people or unknown_person)
    smalltalk = detect_smalltalk(text) if (not has_signal and free_minutes is None and not year_from and not year_to) else None

    if smalltalk is not None:
        intent_type = "khac"
        off_topic = True
    elif info_aspect and reference_movie:
        intent_type = "thong_tin_phim"
        off_topic = False
    elif not has_signal and free_minutes is None and not year_from and not year_to and is_off_topic(text):
        intent_type = "khac"
        off_topic = True
    else:
        intent_type = "tim_phim"
        off_topic = False

    return {
        "intent_type": intent_type,
        "smalltalk": smalltalk,
        "info_aspect": info_aspect if intent_type == "thong_tin_phim" else None,
        "genres": [g for g in genre_kw_map if g in wanted and g not in excluded],
        "excluded_genres": [g for g in genre_kw_map if g in excluded],
        "mood": mood,
        "mood_genres": resolve_mood_genres(mood),
        "free_minutes": free_minutes,
        "strict_time": free_minutes is not None and bool(_STRICT_TIME.search(lower)),
        "reference_movie": reference_movie,
        # "muốn xem Inception" cần chính phim đó; "giống Inception" chỉ cần phim tương tự
        "wants_reference": bool(reference_movie) and (intent_type == "thong_tin_phim" or not _SIMILAR.search(text)),
        "year_from": year_from,
        "year_to": year_to,
        "people": people,
        "unknown_person": unknown_person,
        "off_topic": off_topic,
        "source": "rule_parser",
    }


def _extract_json_block(raw_text: str) -> dict[str, Any] | None:
    """Trích xuất JSON an toàn từ phản hồi LLM (kể cả khi bị bọc trong ```json ... ```)."""
    if not raw_text:
        return None
    cleaned = raw_text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, flags=re.DOTALL)
    if fence:
        cleaned = fence.group(1)
    else:
        first_brace = cleaned.find("{")
        last_brace = cleaned.rfind("}")
        if first_brace != -1 and last_brace > first_brace:
            cleaned = cleaned[first_brace : last_brace + 1]
    try:
        parsed = json.loads(cleaned)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        return None


LLM_TIMEOUT_VI = "Lỗi gọi API LLM: quá thời gian chờ"


def _describe_llm_error(exc: Exception) -> str:
    """Lý do lỗi hiện được cho người xem: không kèm nội dung gốc vì có thể chứa URL hoặc khoá."""
    status = getattr(getattr(exc, "response", None), "status_code", None)
    if status is not None:
        reason = {
            400: "yêu cầu hoặc khoá không hợp lệ",
            401: "khoá không hợp lệ",
            403: "khoá không có quyền",
            404: "không tìm thấy mô hình",
            429: "hết lượt gọi",
        }.get(status, "dịch vụ báo lỗi")
        return f"Lỗi gọi API LLM: {reason} (mã {status})"
    if isinstance(exc, requests.Timeout):
        return LLM_TIMEOUT_VI
    return f"Lỗi gọi API LLM ({type(exc).__name__})"


def _call_external_llm_json(prompt: str, timeout: float = 12.0) -> tuple[dict[str, Any] | None, str | None]:
    """
    Gọi API mô hình ngôn ngữ lớn bên ngoài (Gemini hoặc OpenAI) bằng biến môi trường `.env`.
    Trả về `(json_dict, error_message)`. Không bao giờ cứng hoá API key trong mã nguồn.
    """
    provider = os.getenv("LLM_PROVIDER", "gemini").strip().lower()
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    openai_key = os.getenv("OPENAI_API_KEY", "").strip()

    try:
        if provider == "gemini" and gemini_key:
            model = os.getenv("GEMINI_MODEL", "").strip() or "gemini-3.1-flash-lite"
            # Khoá đi trong header: để trong URL thì nó lọt vào thông báo lỗi và nhật ký
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
            headers = {"x-goog-api-key": gemini_key}
            payload = {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {
                    "temperature": 0.2,
                    "responseMimeType": "application/json",
                },
            }
            resp = requests.post(url, headers=headers, json=payload, timeout=timeout)
            resp.raise_for_status()
            data = resp.json()
            text = (
                data.get("candidates", [{}])[0]
                .get("content", {})
                .get("parts", [{}])[0]
                .get("text", "")
            )
            parsed = _extract_json_block(text)
            if parsed is None:
                return None, "LLM trả về JSON không hợp lệ"
            return parsed, None

        if openai_key:
            model = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
            url = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1/chat/completions")
            headers = {"Authorization": f"Bearer {openai_key}", "Content-Type": "application/json"}
            payload = {
                "model": model,
                "temperature": 0.2,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": "Bạn là trợ lý giới thiệu phim tiếng Việt, luôn trả về JSON hợp lệ."},
                    {"role": "user", "content": prompt},
                ],
            }
            resp = requests.post(url, headers=headers, json=payload, timeout=timeout)
            resp.raise_for_status()
            text = resp.json()["choices"][0]["message"]["content"]
            parsed = _extract_json_block(text)
            if parsed is None:
                return None, "LLM trả về JSON không hợp lệ"
            return parsed, None

        return None, "Chưa cấu hình GEMINI_API_KEY hoặc OPENAI_API_KEY trong .env"
    except Exception as exc:  # noqa: BLE001
        return None, _describe_llm_error(exc)


def extract_intent(
    message: str,
    catalog_titles: Sequence[str] | None = None,
    use_llm: bool = True,
    catalog_movies: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """
    Bước ① của Chat AI RAG: Tách ý định từ câu hỏi người dùng.
    Ưu tiên gọi LLM với danh sách thể loại cố định của web; nếu lỗi hoặc chưa có key
    thì tự động chuyển sang `extract_intent_rules`.
    """
    rule_intent = extract_intent_rules(message, catalog_titles=catalog_titles, catalog_movies=catalog_movies)
    if not use_llm or rule_intent["off_topic"]:
        return rule_intent

    cfg = load_rules_config()
    supported_genres: list[str] = cfg.get("supported_genres", [])
    supported_moods: list[str] = list(cfg.get("mood_to_genres", {}).keys())

    prompt = (
        "Hãy phân loại ý định và tách thông tin từ câu hỏi sau, trả về DUY NHẤT JSON theo mẫu:\n"
        '{"intent_type": "tim_phim", "info_aspect": null, "genres": [], "excluded_genres": [], '
        '"mood": null, "free_minutes": null, "reference_movie": null, '
        '"year_from": null, "year_to": null, "people": []}\n'
        '- `intent_type`: chọn 1 trong 3: "tim_phim" (tìm/gợi ý phim), "thong_tin_phim" (hỏi thời lượng, đạo diễn, diễn viên, năm ra mắt, nội dung của 1 phim cụ thể), hoặc "khac" (chào hỏi, cảm ơn, ngoài chủ đề phim)\n'
        '- `info_aspect`: nếu `intent_type` là "thong_tin_phim", chọn 1 trong ["runtime", "director", "cast", "year", "genres", "rating", "overview"], ngược lại null\n'
        f"- `genres` và `excluded_genres` CHỈ được chọn từ danh sách cố định: {supported_genres}\n"
        f"- `mood` CHỈ được chọn một trong: {supported_moods} hoặc null\n"
        "- Chỉ điền `genres` khi người dùng nói ra thể loại; KHÔNG suy thể loại từ tâm trạng\n"
        "- `free_minutes`: số phút (float) hoặc null\n"
        "- `reference_movie`: tên phim tham chiếu nếu người dùng có nhắc, ngược lại null\n"
        "- `year_from`, `year_to`: khoảng năm phát hành (số nguyên, tính cả hai đầu) hoặc null\n"
        "- `people`: tên đạo diễn hoặc diễn viên được nhắc tới\n"
        f"Câu hỏi người dùng: {message}"
    )
    parsed, err = _call_external_llm_json(prompt, timeout=8.0)
    if parsed is None or err is not None:
        return {**rule_intent, "llm_error": err}

    valid_genres = [g for g in parsed.get("genres", []) if g in supported_genres]
    valid_excl = [g for g in parsed.get("excluded_genres", []) if g in supported_genres]
    mood_val = parsed.get("mood") if parsed.get("mood") in supported_moods else rule_intent["mood"]
    free_val = parsed.get("free_minutes")
    try:
        free_val = float(free_val) if free_val is not None else rule_intent["free_minutes"]
    except (TypeError, ValueError):
        free_val = rule_intent["free_minutes"]

    ref_val = parsed.get("reference_movie") or rule_intent["reference_movie"]
    merged_genres = list(dict.fromkeys(valid_genres or rule_intent["genres"]))
    merged_excl = list(dict.fromkeys(valid_excl or rule_intent["excluded_genres"]))

    # Luật đọc được năm / tên người thì giữ; LLM chỉ bổ sung, và tên người phải có trong kho
    years = (rule_intent["year_from"], rule_intent["year_to"])
    if years == (None, None):
        years = tuple(
            y if isinstance(y, int) and 1880 <= y <= 2100 else None
            for y in (parsed.get("year_from"), parsed.get("year_to"))
        )
    people = rule_intent["people"]
    if not people and isinstance(parsed.get("people"), list):
        people = [p for p in (resolve_person(str(n), catalog_movies or []) for n in parsed["people"]) if p]

    # Luồng ý định: ưu tiên luật khi luật đã bắt rõ thong_tin_phim; cho phép LLM nhận diện thêm thong_tin_phim / khac
    llm_type = parsed.get("intent_type")
    valid_aspects = {"runtime", "director", "cast", "year", "genres", "rating", "overview"}
    intent_type = rule_intent["intent_type"]
    info_aspect = rule_intent["info_aspect"]
    if intent_type != "thong_tin_phim" and llm_type in {"thong_tin_phim", "khac"}:
        if llm_type == "thong_tin_phim" and ref_val:
            intent_type = "thong_tin_phim"
            info_aspect = parsed.get("info_aspect") if parsed.get("info_aspect") in valid_aspects else "overview"
        elif llm_type == "khac" and not (merged_genres or mood_val or ref_val or people or free_val or years != (None, None)):
            intent_type = "khac"

    return {
        **rule_intent,
        "intent_type": intent_type,
        "info_aspect": info_aspect,
        "off_topic": intent_type == "khac",
        "genres": merged_genres,
        "excluded_genres": merged_excl,
        "mood": mood_val,
        "mood_genres": resolve_mood_genres(mood_val),
        "free_minutes": free_val,
        "strict_time": bool(rule_intent.get("strict_time")) and free_val is not None,
        "reference_movie": str(ref_val).strip() if ref_val else None,
        "wants_reference": bool(ref_val) and (intent_type == "thong_tin_phim" or rule_intent.get("wants_reference", False)),
        "year_from": years[0],
        "year_to": years[1],
        "people": people,
        "unknown_person": None if people else rule_intent["unknown_person"],
        "source": "llm",
    }


def validate_and_merge_chat_items(
    llm_payload: Mapping[str, Any] | None,
    allowed_movies: Sequence[Mapping[str, Any]],
) -> tuple[str, list[dict[str, Any]], list[int]]:
    """
    Bước ④ (LUẬT CỨNG): Kiểm tra `movie_id` từ phản hồi LLM đối chiếu với danh sách phim thật trong CSDL.
    - Bỏ hoàn toàn mọi `movie_id` không nằm trong `allowed_movies` (chặn 100% việc bịa phim ngoài kho).
    - Thẻ phim trả về luôn lấy trực tiếp dữ liệu thật từ `allowed_movies`.
    Trả về: `(reply_text, validated_movie_cards, rejected_ids)`.
    """
    allowed_map = {int(m["movie_id"]): dict(m) for m in allowed_movies}
    rejected_ids: list[int] = []
    desc_by_id: dict[int, str] = {}

    if llm_payload and isinstance(llm_payload.get("items"), list):
        for entry in llm_payload["items"]:
            if not isinstance(entry, Mapping):
                continue
            try:
                mid = int(entry.get("movie_id"))
            except (TypeError, ValueError):
                continue
            if mid not in allowed_map:
                rejected_ids.append(mid)
                continue
            desc = str(entry.get("description", "")).strip()
            if desc:
                desc_by_id[mid] = desc

    validated_cards: list[dict[str, Any]] = []
    for m in allowed_movies:
        mid = int(m["movie_id"])
        card = dict(m)
        fallback_desc = _build_template_movie_description(card)
        card["chat_description"] = desc_by_id.get(mid, fallback_desc)
        card["in_catalog_verified"] = True
        validated_cards.append(card)

    reply_text = ""
    if llm_payload and isinstance(llm_payload.get("reply"), str):
        reply_text = llm_payload["reply"].strip()
    return reply_text, validated_cards, rejected_ids


def _build_template_movie_description(movie: Mapping[str, Any]) -> str:
    """Sinh mô tả ngắn dự phòng lấy 100% từ thông tin kho phim / TMDB (khi không gọi LLM)."""
    reason = str(movie.get("reason") or "").strip()
    overview = str(movie.get("overview") or "").strip()
    if overview:
        short = overview if len(overview) <= 220 else (overview[:217].rstrip() + "...")
        return f"Lý do: {reason}. {short}" if reason else short
    genres = movie.get("genres", [])
    if isinstance(genres, str):
        genres = [g.strip() for g in genres.split("|") if g.strip()]
    g_vi = ", ".join(translate_genre_vi(g) for g in genres[:3]) if genres else "Tổng hợp"
    rt = movie.get("runtime")
    rt_str = f" · Thời lượng {int(round(float(rt)))} phút" if rt else ""
    reason_str = f" ({reason})" if reason else ""
    return f"Thể loại: {g_vi}{rt_str}{reason_str}."


OFF_TOPIC_REPLY_VI = (
    "Mình chỉ giúp tìm phim trong kho CineMatch. Bạn thử nói thể loại, tâm trạng, thời lượng, năm phát hành, "
    "đạo diễn hoặc một phim bạn thích nhé."
)

SMALLTALK_REPLIES_VI: dict[str, str] = {
    "greeting": (
        "Chào bạn! Mình là trợ lý CineMatch, sẵn sàng giúp bạn tìm phim hoặc tra thông tin phim trong kho. "
        "Bạn muốn xem hay hỏi về phim nào hôm nay?"
    ),
    "thanks": "Không có gì đâu! Khi nào cần tìm phim hoặc tra thông tin phim cứ nhắn mình nhé.",
    "farewell": "Tạm biệt bạn! Chúc bạn xem phim vui vẻ, hẹn gặp lại trên CineMatch nhé.",
}


def _build_movie_info_reply(movie: Mapping[str, Any], aspect: str | None) -> str:
    """Trả lời trực tiếp câu hỏi thông tin về 1 phim dựa 100% trên dữ liệu kho CSDL."""
    title = _natural_title(movie.get("title"))
    yr = movie_year(movie)
    title_yr = f"«{title}» ({yr})" if yr else f"«{title}»"
    rt = movie.get("runtime")
    director = str(movie.get("director") or "").strip()
    cast_raw = str(movie.get("cast") or "").strip()
    genres = [translate_genre_vi(g) for g in _genre_list(movie)[:4]]
    genres_str = ", ".join(genres)

    if aspect == "runtime":
        if rt:
            mins = int(round(float(rt)))
            hrs, rem = divmod(mins, 60)
            extra = f" ({hrs} tiếng {rem} phút)" if hrs and rem else (f" ({hrs} tiếng)" if hrs else "")
            return f"Phim {title_yr} có thời lượng {mins} phút{extra}."
        return f"Kho CineMatch hiện chưa có thông tin thời lượng cho phim {title_yr}."

    if aspect == "director":
        if director:
            return f"Đạo diễn của phim {title_yr} là {director}."
        return f"Kho CineMatch hiện chưa có thông tin đạo diễn cho phim {title_yr}."

    if aspect == "cast":
        if cast_raw:
            cast_display = cast_raw.title() if cast_raw.islower() else cast_raw
            return f"Thông tin diễn viên của phim {title_yr} trong kho CineMatch: {cast_display}."
        return f"Kho CineMatch hiện chưa có danh sách diễn viên cho phim {title_yr}."

    if aspect == "year":
        if yr:
            return f"Phim «{title}» ra mắt năm {yr}."
        return f"Kho CineMatch hiện chưa có năm phát hành của phim «{title}»."

    if aspect == "genres":
        if genres_str:
            return f"Phim {title_yr} thuộc thể loại: {genres_str}."
        return f"Kho CineMatch hiện chưa có thông tin thể loại cho phim {title_yr}."

    if aspect == "rating":
        score = movie.get("bayesian_rating")
        if score is not None:
            return f"Phim {title_yr} có điểm đánh giá trung bình {float(score):.2f}/5 trong kho CineMatch."
        return f"Kho CineMatch hiện chưa có điểm đánh giá cho phim {title_yr}."

    # Mặc định (overview / thông tin tổng quan)
    facts: list[str] = []
    if genres_str:
        facts.append(f"thuộc thể loại {genres_str}")
    if rt:
        facts.append(f"dài {int(round(float(rt)))} phút")
    if director:
        facts.append(f"do {director} đạo diễn")
    overview = str(movie.get("overview") or "").strip()
    base = f"Phim {title_yr} " + ", ".join(facts) + "." if facts else f"Thông tin phim {title_yr} trong kho CineMatch."
    if overview:
        short = overview if len(overview) <= 220 else (overview[:217].rstrip() + "...")
        return f"{base} {short}"
    return base


def _genres_vi(intent: Mapping[str, Any]) -> str:
    return "thể loại " + ", ".join(translate_genre_vi(g).lower() for g in intent["genres"][:3])


def _person_vi(person: Mapping[str, Any]) -> str:
    return f"{'đạo diễn' if person.get('role') == 'director' else 'có diễn viên'} {person['name']}"


def apply_catalog_constraints(
    movies: Sequence[Mapping[str, Any]], intent: Mapping[str, Any]
) -> tuple[list[Mapping[str, Any]], list[str]]:
    """
    Đạo diễn / diễn viên và năm phát hành là điều kiện bắt buộc. Điều kiện nào kho không đáp ứng được thì bỏ
    và trả tên điều kiện đó (`people`, `years`, `genres`) để câu trả lời nói rõ, không âm thầm đưa phim khác.
    """
    pool, unmet = list(movies), []
    people = intent.get("people") or []
    low, high = intent.get("year_from"), intent.get("year_to")
    checks: list[tuple[str, Callable[[Mapping[str, Any]], bool]]] = []
    if people:
        checks.append(("people", lambda m: all(person_matches(p, m) for p in people)))
    if low or high:
        checks.append(("years", lambda m: bool(movie_year(m)) and (low or 0) <= movie_year(m) <= (high or 9999)))
    if checks and intent.get("genres"):
        wanted = set(intent["genres"])
        checks.append(("genres", lambda m: bool(wanted & set(_genre_list(m)))))
    for name, matches in checks:
        kept = [m for m in pool if matches(m)]
        if kept:
            pool = kept
        else:
            unmet.append(name)
    return pool, unmet


def _availability_note(intent: Mapping[str, Any], catalog: Sequence[Mapping[str, Any]], unmet: Sequence[str]) -> str:
    """Nói rõ phần yêu cầu mà kho không có. Dùng cho cả câu mẫu và câu do LLM viết."""
    notes: list[str] = []
    reference = intent.get("reference_movie")
    if reference and catalog and not find_requested_movie(intent, catalog)[1]:
        notes.append(f"Kho CineMatch chưa có phim «{reference}».")
    elif intent.get("unknown_person"):
        notes.append(f"Kho CineMatch chưa có phim của «{intent['unknown_person']}».")
    missing = []
    if "people" in unmet:
        missing.append(" và ".join(_person_vi(p) for p in intent["people"]))
    if "years" in unmet:
        missing.append(describe_years(intent.get("year_from"), intent.get("year_to")))
    if "genres" in unmet:
        missing.append(_genres_vi(intent))
    if missing:
        notes.append(f"Kho CineMatch chưa có phim {', '.join(missing)} khớp yêu cầu này.")
    return " ".join(notes) + (" " if notes else "")


def _build_fallback_reply(
    intent: Mapping[str, Any],
    count: int,
    catalog: Sequence[Mapping[str, Any]] | None = None,
    unmet: Sequence[str] = (),
) -> str:
    """Câu dẫn mẫu, nói rõ khi kho không có phim người dùng nhắc."""
    cfg = load_rules_config()
    parts: list[str] = []
    if intent.get("people") and "people" not in unmet:
        parts.append(" và ".join(_person_vi(p) for p in intent["people"]))
    if (intent.get("year_from") or intent.get("year_to")) and "years" not in unmet:
        parts.append(describe_years(intent.get("year_from"), intent.get("year_to")))
    if intent.get("genres") and "genres" not in unmet:
        parts.append(_genres_vi(intent))
    if intent.get("mood"):
        label = cfg.get("mood_labels_vi", {}).get(intent["mood"], intent["mood"])
        parts.append(f"tâm trạng {label.lower()}")
    if intent.get("free_minutes"):
        word = "tối đa" if intent.get("strict_time") else "khoảng"
        parts.append(f"{word} {int(round(float(intent['free_minutes'])))} phút")

    missing = _availability_note(intent, catalog or [], unmet)
    reference = intent.get("reference_movie")
    if reference and catalog and find_requested_movie(intent, catalog)[1]:
        if intent.get("wants_reference"):
            parts.append(f"«{reference}» và phim tương tự")
        else:
            parts.append(f"giống «{reference}»")
    if count == 0:
        return missing + "Chưa tìm được phim hợp yêu cầu, bạn thử nói cách khác nhé."
    if parts:
        return f"{missing}Đây là {count} phim theo yêu cầu của bạn: {'; '.join(parts)}."
    return f"{missing}Đây là {count} phim được đánh giá cao trong kho CineMatch."


def _genre_list(movie: Mapping[str, Any]) -> list[str]:
    raw = movie.get("genres", [])
    items = raw.split("|") if isinstance(raw, str) else raw or []
    return [str(g).strip() for g in items if str(g).strip()]


def _content_similarity(movie_id: int) -> dict[int, float]:
    """Độ giống nội dung TF-IDF + Cosine (chỉ mục A3 trong `ml/content.py`), chuẩn hoá về 0-1."""
    try:
        from ml.content import similar

        scores = {int(r["movie_id"]): float(r["score"]) for r in similar(int(movie_id), 400)}
    except Exception:  # noqa: BLE001 - thiếu chỉ mục thì vẫn tìm theo thể loại
        return {}
    top = max(scores.values(), default=0.0)
    return {mid: value / top for mid, value in scores.items()} if top > 0 else {}


def search_catalog_fallback(
    catalog_movies: Sequence[Mapping[str, Any]],
    intent: Mapping[str, Any],
    user: Mapping[str, Any] | None = None,
    top_n: int = 5,
) -> list[dict[str, Any]]:
    """
    Tìm phim trong kho theo ý định: luật ngữ cảnh -> thể loại người dùng nói ra là bắt buộc ->
    chấm điểm theo thể loại, nội dung giống phim tham chiếu (TF-IDF), thời lượng, chất lượng.
    """
    explicit = set(intent.get("genres", []))
    mood_genres = set(intent.get("mood_genres", []))
    free_minutes = intent.get("free_minutes")
    reference, exact_reference = find_requested_movie(intent, catalog_movies)
    ref_id = int(reference["movie_id"]) if reference else None
    ref_genres = set(_genre_list(reference)) if reference else set()
    similarity = _content_similarity(ref_id) if ref_id is not None else {}

    matched, unmet = apply_catalog_constraints(catalog_movies, intent)
    constrained = len(matched) < len(catalog_movies)
    # Đã lọc theo người / năm thì trả đúng số phim khớp, không độn thêm phim khác cho đủ
    enough = 1 if constrained else top_n
    candidates = [m for m in matched if int(m["movie_id"]) != ref_id]
    if intent.get("strict_time") and free_minutes:
        # "dưới 2 tiếng" là giới hạn cứng, không cộng thêm phút dung sai
        within = [m for m in candidates if m.get("runtime") and float(m["runtime"]) <= float(free_minutes)]
        if len(within) >= enough:
            candidates = within
    pool = filter_with_context_rules(
        user=user,
        movies=candidates,
        context={
            # Đã nói rõ thể loại thì tâm trạng chỉ dùng để xếp hạng, không nới thể loại ra
            "mood": None if explicit or constrained or ref_id is not None else intent.get("mood"),
            "preferred_genres": [] if "genres" in unmet else intent.get("genres", []),
            "excluded_genres": intent.get("excluded_genres", []),
            "free_minutes": free_minutes,
        },
        min_results=enough,
    )
    if len(explicit) > 1:
        all_match = [m for m in pool if explicit <= set(_genre_list(m))]
        if len(all_match) >= enough:
            pool = all_match

    kids = {"Children", "Animation"}
    wants_kids = bool(kids & (explicit | ref_genres)) or intent.get("mood") == "gia_dinh"

    def _score(m: Mapping[str, Any]) -> float:
        genres = set(_genre_list(m))
        score = 0.0
        if explicit:
            hit = len(genres & explicit)
            score += 2.5 * hit / len(explicit) + 0.8 * hit / max(1, len(genres))
        if mood_genres:
            score += (0.6 if explicit else 2.0) * len(genres & mood_genres) / len(mood_genres)
        if ref_id is not None:
            score += 1.0 * len(genres & ref_genres) / max(1, len(genres | ref_genres))
            score += 3.0 * similarity.get(int(m["movie_id"]), 0.0)
        if not wants_kids and (explicit or intent.get("mood") in {"buon_chua_lanh", "lang_man"}) and genres & kids:
            score -= 1.0
        score += 0.8 * compute_duration_match(m.get("runtime"), free_minutes)
        score += 0.6 * float(m.get("bayesian_rating", m.get("rating", 3.5)) or 3.5)
        return score + 1.0 * float(m.get("popularity_score", 0.0) or 0.0)

    ranked = sorted(pool, key=_score, reverse=True)[:top_n]
    for m in ranked:
        sim = similarity.get(int(m["movie_id"]), 0.0)
        same_genre = bool(ref_genres and (set(_genre_list(m)) & ref_genres))
        if sim >= 0.3 or (ref_id is not None and not intent.get("wants_reference") and (sim > 0.0 or same_genre)):
            m["reason"] = f"nội dung gần với «{_natural_title(reference['title'])}»"
    if intent.get("wants_reference") and exact_reference:
        # Hỏi đích danh một phim thì phim đó đứng đầu, kể cả đã xem; luật tuổi vẫn áp dụng
        viewer = {**(user or {}), "seen_movie_ids": [], "disliked_movie_ids": []}
        asked = [{**m, "requested": True} for m in apply_hard_safety_filter(viewer, [reference])]
        ranked = [*asked, *ranked][:top_n]
    return ranked


class CineMatchChatEngine:
    """
    Bộ điều phối Chat AI tìm phim trong kho (RAG 5 bước - Task B8).
    Có thể cắm hàm `search_fn` từ Backend `/chat/search` (A + C) hoặc chạy với danh sách kho phim trực tiếp.
    """

    def __init__(
        self,
        search_fn: Callable[[dict[str, Any], Mapping[str, Any] | None, int], list[dict[str, Any]]] | None = None,
        catalog_movies: Sequence[Mapping[str, Any]] | None = None,
        rate_limiter: ChatRateLimiter | None = None,
    ):
        self.search_fn = search_fn
        self.catalog_movies = list(catalog_movies or [])
        self.rate_limiter = rate_limiter or ChatRateLimiter()

    def ask(
        self,
        message: str,
        user: Mapping[str, Any] | None = None,
        top_n: int = 5,
        use_llm: bool = True,
        user_rate_key: str | None = None,
    ) -> dict[str, Any]:
        t0 = time.perf_counter()
        rate_key = user_rate_key or str((user or {}).get("user_id", "anonymous"))
        allowed, retry_after = self.rate_limiter.allow(rate_key)
        if not allowed:
            return {
                "ok": False,
                "error": f"Bạn hỏi hơi nhanh, vui lòng thử lại sau {retry_after} giây.",
                "retry_after_seconds": retry_after,
                "reply": "",
                "intent": {},
                "movies": [],
                "llm_used": False,
                "fallback_used": "rate_limited",
                "privacy_notice": PRIVACY_NOTICE_VI,
                "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            }

        titles = [str(m.get("title", "")) for m in self.catalog_movies] if self.catalog_movies else None

        # Bước ①: Tách ý định & phân luồng (khac | thong_tin_phim | tim_phim)
        intent = extract_intent(
            message, catalog_titles=titles, use_llm=use_llm, catalog_movies=self.catalog_movies
        )
        if intent.get("intent_type") == "khac" or intent["off_topic"]:
            smalltalk = intent.get("smalltalk")
            reply_msg = SMALLTALK_REPLIES_VI.get(smalltalk, OFF_TOPIC_REPLY_VI) if smalltalk else OFF_TOPIC_REPLY_VI
            return {
                "ok": True,
                "reply": reply_msg,
                "intent": intent,
                "movies": [],
                "rejected_out_of_catalog_ids": [],
                "in_catalog_rate": 1.0,
                "llm_used": False,
                "fallback_used": f"smalltalk_{smalltalk}" if smalltalk else "off_topic",
                "privacy_notice": PRIVACY_NOTICE_VI,
                "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            }

        # Luồng thong_tin_phim: tra cứu trực tiếp 1 phim trong CSDL, không bịa, trả 0 hoặc 1 thẻ
        if intent.get("intent_type") == "thong_tin_phim":
            found_movie, is_exact = find_requested_movie(intent, self.catalog_movies or [])
            if found_movie is not None and is_exact:
                # Vẫn tuân thủ luật an toàn độ tuổi (nhưng không chặn phim người dùng đã xem)
                viewer = {**(user or {}), "seen_movie_ids": [], "disliked_movie_ids": []}
                safe_list = apply_hard_safety_filter(viewer, [found_movie])
                if not safe_list:
                    return {
                        "ok": True,
                        "reply": "Phim này thuộc nhóm nội dung giới hạn độ tuổi nên chưa thể hiển thị với tài khoản hiện tại.",
                        "intent": intent,
                        "movies": [],
                        "rejected_out_of_catalog_ids": [],
                        "in_catalog_rate": 1.0,
                        "llm_used": False,
                        "fallback_used": "movie_info_age_restricted",
                        "privacy_notice": PRIVACY_NOTICE_VI,
                        "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                    }
                target_movie = dict(safe_list[0])
                llm_payload: dict[str, Any] | None = None
                llm_error: str | None = None
                if intent.get("llm_error") == LLM_TIMEOUT_VI:
                    llm_error = LLM_TIMEOUT_VI
                elif use_llm:
                    info_facts = {
                        "movie_id": int(target_movie["movie_id"]),
                        "title": target_movie.get("title", ""),
                        "year": movie_year(target_movie),
                        "runtime_minutes": target_movie.get("runtime"),
                        "director": target_movie.get("director") or None,
                        "cast": target_movie.get("cast") or None,
                        "genres": [translate_genre_vi(g) for g in _genre_list(target_movie)],
                        "bayesian_rating": target_movie.get("bayesian_rating"),
                        "overview": str(target_movie.get("overview") or target_movie.get("overview_index") or "")[:350],
                    }
                    qa_prompt = (
                        "Bạn là trợ lý phim của CineMatch. Hãy trả lời CHÍNH XÁC câu hỏi của người dùng "
                        "chỉ dựa trên dữ liệu JSON của bộ phim bên dưới, TUYỆT ĐỐI không bịa thêm thông tin ngoài JSON.\n"
                        "- Trả về DUY NHẤT JSON theo mẫu: "
                        '{"reply": "1-2 câu trả lời trực tiếp bằng tiếng Việt", '
                        '"items": [{"movie_id": 123, "description": "1-2 câu tóm tắt ngắn gọn về phim"}]}\n'
                        f"Câu hỏi người dùng: {message}\n"
                        f"Dữ liệu phim trong kho CineMatch: {json.dumps(info_facts, ensure_ascii=False)}"
                    )
                    llm_payload, llm_error = _call_external_llm_json(qa_prompt, timeout=12.0)

                reply_text, validated_cards, rejected_ids = validate_and_merge_chat_items(llm_payload, [target_movie])
                llm_used = llm_payload is not None and llm_error is None
                if not reply_text:
                    reply_text = _build_movie_info_reply(target_movie, intent.get("info_aspect"))
                return {
                    "ok": True,
                    "reply": reply_text,
                    "intent": intent,
                    "movies": validated_cards,
                    "rejected_out_of_catalog_ids": rejected_ids,
                    "in_catalog_rate": 1.0,
                    "llm_used": llm_used,
                    "fallback_used": None if llm_used else (llm_error or "movie_info_template"),
                    "privacy_notice": PRIVACY_NOTICE_VI,
                    "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                }

            ref_title = intent.get("reference_movie") or "phim bạn hỏi"
            person_note = f" (của {intent['unknown_person']})" if intent.get("unknown_person") else ""
            return {
                "ok": True,
                "reply": (
                    f"Kho CineMatch hiện chưa có thông tin phim «{ref_title}»{person_note} "
                    "nên mình không thể trả lời nội dung. Bạn thử hỏi một phim khác có trong kho nhé."
                ),
                "intent": intent,
                "movies": [],
                "rejected_out_of_catalog_ids": [],
                "in_catalog_rate": 1.0,
                "llm_used": False,
                "fallback_used": "movie_info_not_found",
                "privacy_notice": PRIVACY_NOTICE_VI,
                "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            }

        _, unmet = apply_catalog_constraints(self.catalog_movies or [], intent)

        # Bước ②: Tìm tối đa 5 phim trong kho (gọi search_fn của A+C hoặc fallback nội bộ)
        if self.search_fn is not None:
            retrieved = self.search_fn(intent, user, top_n)
        else:
            retrieved = search_catalog_fallback(self.catalog_movies, intent=intent, user=user, top_n=top_n)
        retrieved = retrieved[:top_n]

        # Bước ③: Gửi LLM CHỈ 5 phim + tóm tắt (không gửi PII người dùng)
        llm_payload: dict[str, Any] | None = None
        llm_error: str | None = None
        note = _availability_note(intent, self.catalog_movies or [], unmet)
        if intent.get("llm_error") == LLM_TIMEOUT_VI:
            # Dịch vụ đang chậm: trả lời ngay bằng câu mẫu, không bắt người dùng chờ thêm một lượt nữa
            llm_error = LLM_TIMEOUT_VI
        elif use_llm and retrieved:
            compact_movies = [
                {
                    "movie_id": int(m["movie_id"]),
                    "title": m.get("title", ""),
                    "year": movie_year(m),
                    "director": m.get("director") or None,
                    "genres": m.get("genres", []),
                    "runtime": m.get("runtime"),
                    "overview": str(m.get("overview") or m.get("overview_index") or "")[:300],
                }
                for m in retrieved
            ]
            gen_prompt = (
                "Bạn là trợ lý giới thiệu phim của website CineMatch.\n"
                "QUY TẮC BẮT BUỘC:\n"
                "- CHỈ được nói về các phim trong danh sách JSON dưới đây, TUYỆT ĐỐI không nhắc hay thêm bất kỳ phim nào khác.\n"
                "- Giữ nguyên chính xác `movie_id` từ danh sách; viết `description` cho MỌI phim trong danh sách.\n"
                f"- Danh sách chỉ là {len(compact_movies)} phim được chọn ra từ kho hàng nghìn phim. TUYỆT ĐỐI không nói kho "
                "có hay không có phim nào, không nói 'chỉ có', 'duy nhất'.\n"
                "- Chỉ khi các phim lệch rõ với yêu cầu (sai quốc gia, sai chủ đề, sai nhân vật) thì `reply` mới nói: mình chưa tìm được phim khớp hẳn, đây là vài phim để bạn tham khảo.\n"
                "- `description` chỉ nói về nội dung phim, không nhắc phim thiếu gì so với yêu cầu.\n"
                + (f"- Người dùng đã được báo trước câu này, đừng nhắc lại: {note}\n" if note else "")
                + "- Trả về DUY NHẤT JSON theo mẫu: "
                '{"reply": "1-2 câu dẫn ngắn gọn bằng tiếng Việt", "items": [{"movie_id": 123, "description": "1-2 câu mô tả vì sao phim hợp yêu cầu"}]}\n'
                f"Câu hỏi người dùng: {message}\n"
                f"Danh sách phim trong kho CineMatch: {json.dumps(compact_movies, ensure_ascii=False)}"
            )
            llm_payload, llm_error = _call_external_llm_json(gen_prompt, timeout=12.0)

        # Bước ④: Kiểm tra cứng movie_id (chặn 100% phim ngoài kho)
        reply_text, validated_cards, rejected_ids = validate_and_merge_chat_items(llm_payload, retrieved)

        catalog_ids = {int(m["movie_id"]) for m in self.catalog_movies} if self.catalog_movies else None
        in_catalog = sum(1 for m in validated_cards if catalog_ids is None or int(m["movie_id"]) in catalog_ids)

        # Bước ⑤: Dự phòng nếu API lỗi / chưa có key
        llm_used = llm_payload is not None and llm_error is None
        fallback_used = None if llm_used else (llm_error or "catalog_template_fallback")
        if reply_text:
            reply_text = note + reply_text
        else:
            reply_text = _build_fallback_reply(intent, len(validated_cards), self.catalog_movies, unmet)

        return {
            "ok": True,
            "reply": reply_text,
            "intent": intent,
            "movies": validated_cards,
            "rejected_out_of_catalog_ids": rejected_ids,
            "in_catalog_rate": in_catalog / len(validated_cards) if validated_cards else 1.0,
            "llm_used": llm_used,
            "fallback_used": fallback_used,
            "privacy_notice": PRIVACY_NOTICE_VI,
            "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }
