"""
Các luật đọc câu hỏi của Chat AI: năm phát hành, đạo diễn / diễn viên, tên phim viết hoa và câu
ngoài chủ đề phim. Tên người luôn được đối chiếu với kho phim nên không nhận nhầm từ thường.
"""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache
from typing import Any, Mapping, Sequence

from ml.context_rules import load_rules_config

YEAR = r"((?:19|20)\d{2})"
WELL_KNOWN = 5  # số phim tối thiểu để nhận một họ đứng riêng ("phim Spielberg") là tên người
_TOKEN = re.compile(r"[^\W_]+")

# Từ viết hoa hay gặp trong câu hỏi nhưng không phải tên phim hay tên người
NOT_TITLES = {
    "hàn", "hàn quốc", "mỹ", "pháp", "nhật", "nhật bản", "anh", "việt", "việt nam", "trung quốc",
    "thái", "thái lan", "ấn độ", "âu mỹ", "hollywood", "disney", "pixar", "marvel", "ghibli", "noel",
    "tết", "oscar", "imax", "netflix",
}
_STARTERS = {
    "phim", "bộ", "tìm", "xem", "coi", "kiếm", "có", "muốn", "cho", "gợi", "ý", "đề", "xuất", "mình", "tôi",
    "em", "bạn", "anh", "chị", "tối", "hôm", "nay", "những", "các", "vài", "một", "còn", "hãy", "giới", "thiệu",
    "nhạc", "sách", "của", "và", "hay", "mới", "chào", "xin", "ok", "ai",
}
_DIRECTOR_CUES = {("đạo", "diễn"), ("dao", "dien")}
_ACTOR_CUES = {("diễn", "viên"), ("dien", "vien"), ("tài", "tử"), ("minh", "tinh")}
_ACTOR_AFTER = {("đóng",), ("thủ", "vai"), ("tham", "gia"), ("đóng", "vai"), ("diễn",)}


def _strip_marks(text: Any) -> str:
    """Chữ thường, bỏ dấu tiếng Việt, giữ nguyên dấu câu."""
    norm = unicodedata.normalize("NFD", str(text or "").lower().replace("đ", "d"))
    return "".join(ch for ch in norm if unicodedata.category(ch) != "Mn")


@lru_cache(maxsize=40000)
def fold_text(text: Any) -> str:
    """Chữ thường, bỏ dấu, bỏ ký tự đặc biệt để so tên."""
    return re.sub(r"[^a-z0-9]+", " ", _strip_marks(text)).strip()


# ---------- Năm phát hành ----------
def extract_years(text: str) -> tuple[int | None, int | None]:
    """"sau năm 2010" -> (2011, None); "những năm 90" -> (1990, 1999); "từ 2000 đến 2005" -> (2000, 2005)."""
    low = _strip_marks(text)
    hit = re.search(rf"(?<!\d){YEAR}\s*(?:-|–|den|toi)\s*(?:nam\s*)?{YEAR}(?!\d)", low)
    if hit:
        a, b = int(hit[1]), int(hit[2])
        return min(a, b), max(a, b)
    hit = re.search(rf"(?:thap nien|thap ky|nhung nam|thoi)\s*(?:{YEAR}|(\d0))(?!\d)", low)
    if hit:
        start = int(hit[1]) // 10 * 10 if hit[1] else int(hit[2]) + (1900 if int(hit[2]) >= 30 else 2000)
        return start, start + 9
    year = rf"(?:nam\s*)?{YEAR}(?!\d)"
    hit = re.search(rf"{year}\s*(?:tro\s*(?:ve|lai)\s*truoc|do\s*(?:ve|lai)\s*truoc)", low)
    if hit:
        return None, int(hit[1])
    hit = re.search(rf"{year}\s*(?:tro\s*(?:len|di|ve\s*sau|lai\s*day)|do\s*(?:len|lai\s*day)|ve\s*sau)", low)
    if hit:
        return int(hit[1]), None
    hit = re.search(rf"(?<!\w)(sau|truoc|tu|khoang|tam)\s*{year}", low)
    if hit:
        y = int(hit[2])
        return {"sau": (y + 1, None), "truoc": (None, y - 1), "tu": (y, None)}.get(hit[1], (y - 2, y + 2))
    hit = re.search(rf"(?<!\d){YEAR}(?!\d)", low)
    return (int(hit[1]), int(hit[1])) if hit else (None, None)


def movie_year(movie: Mapping[str, Any]) -> int | None:
    try:
        return int(movie["year"])
    except (KeyError, TypeError, ValueError):
        hit = re.search(r"\((\d{4})\)\s*$", str(movie.get("title") or ""))
        return int(hit[1]) if hit else None


def describe_years(low: int | None, high: int | None) -> str:
    if low and high:
        return f"năm {low}" if low == high else f"từ năm {low} đến {high}"
    return f"từ năm {low} trở đi" if low else f"từ năm {high} trở về trước"


# ---------- Đạo diễn, diễn viên ----------
def _in_credits(name: str, movie: Mapping[str, Any], role: str | None) -> bool:
    fields = {"director": ("director",), "actor": ("cast",)}.get(role or "", ("director", "cast"))
    return any(f" {name} " in f" {fold_text(movie.get(f))} " for f in fields)


def person_matches(person: Mapping[str, Any], movie: Mapping[str, Any]) -> bool:
    return _in_credits(fold_text(person.get("name")), movie, person.get("role"))


def resolve_person(name: str, movies: Sequence[Mapping[str, Any]], role: str | None = None) -> dict[str, Any] | None:
    """Tên có thật trong kho thì trả về kèm vai trò (chưa rõ vai trò thì lấy vai trò có nhiều phim hơn)."""
    folded = fold_text(name)
    if not folded:
        return None
    counts = {r: sum(_in_credits(folded, m, r) for m in movies) for r in ((role,) if role else ("director", "actor"))}
    best = max(counts, key=lambda r: counts[r])
    if " " not in folded and counts.get("director", 0) >= WELL_KNOWN:
        best = "director"  # chỉ nói họ ("phim Nolan") thì thường là đạo diễn; diễn viên trùng họ rất nhiều
    if not counts[best]:
        return None
    return {"name": name.title() if name.islower() else name, "role": best, "movies": counts[best]}


def _capitalized(token: str) -> bool:
    return token[:1].isupper()


def extract_people(
    text: str, movies: Sequence[Mapping[str, Any]], skip: str | None = None
) -> tuple[list[dict[str, Any]], str | None]:
    """
    Trả về (người có trong kho, tên được nhắc nhưng kho không có). `skip` là tên phim đã nhận ra.
    Tên viết hoa từ hai chữ trở lên được nhận ngay; tên viết thường hoặc chỉ có họ cần từ dẫn
    như "đạo diễn", "diễn viên", "của", "đóng".
    """
    if skip:
        text = re.sub(re.escape(skip), " | ", text, flags=re.IGNORECASE)
    tokens = [(m.group(), m.start(), m.end()) for m in _TOKEN.finditer(text)]
    words = [t[0] for t in tokens]
    low = [w.lower() for w in words]
    shouting = text.isupper()
    people: list[dict[str, Any]] = []
    unknown: str | None = None
    i = 0
    while i < len(words):
        before = tuple(low[max(0, i - 2):i])
        role = "director" if before in _DIRECTOR_CUES else "actor" if before in _ACTOR_CUES else None
        of_cue = bool(before) and before[-1] in {"của", "cua"}
        found = None
        for size in range(min(4, len(words) - i), 0, -1):
            span = words[i:i + size]
            name = text[tokens[i][1]:tokens[i + size - 1][2]]
            if "|" in name or "," in name or name.lower() in NOT_TITLES:
                continue
            capital = all(_capitalized(w) for w in span) and not shouting
            after = low[i + size:i + size + 2]
            acted = tuple(after[:1]) in _ACTOR_AFTER or tuple(after) in _ACTOR_AFTER
            if size == 1:
                # Chỉ có họ ("Nolan"): cần từ dẫn, và không được cắt ra từ một tên dài hơn ("Victor Vũ")
                longer = i + 1 < len(words) and _capitalized(words[i + 1]) and text[tokens[i][2]:tokens[i + 1][1]] == " "
                latin = len(span[0]) >= 5 and span[0].isascii()
                usable = not longer and len(span[0]) >= 4 and (role or (capital and (of_cue or acted)) or (of_cue and latin))
            else:
                usable = capital or role or of_cue or (acted and span[0].isascii() and span[-1].isascii())
            if not usable:
                continue
            found = resolve_person(name, movies, role or ("actor" if acted else "director" if of_cue else None))
            if not found and of_cue and not role:
                found = resolve_person(name, movies)
            if found and size == 1 and not role and not capital and found["movies"] < WELL_KNOWN:
                found = None
            if found:
                people.append(found)
                i += size
                break
        if found:
            continue
        if (role or of_cue) and not shouting and unknown is None:
            run = re.match(r"[^\W_]+(?:[ .'\-]+[^\W_]+)*", text[tokens[i][1]:])
            names = []
            for word in (run.group().split() if run else []):
                if not _capitalized(word):
                    break
                names.append(word)
            name = " ".join(names)
            if name and name.lower() not in NOT_TITLES and (role or len(names) >= 2):
                unknown = name
        i += 1
    return people, unknown


# ---------- Tên phim viết hoa ----------
def extract_capitalized_title(text: str) -> str | None:
    """"Mai của Trấn Thành" -> "Mai"; "muốn xem Oppenheimer" -> "Oppenheimer"."""
    if text.isupper():
        return None
    upper = r"(?:[^\W\d_][\w'’\-]*|\d+)"
    for run in re.finditer(rf"{upper}:?(?:\s+{upper}:?)*", text):
        words, start = run.group().split(), run.start()
        # Cắt chuỗi thành các đoạn liền nhau toàn từ viết hoa (số chỉ nhận khi đứng sau từ viết hoa)
        chunk: list[str] = []
        previous = text[:start].split()[-1:] or [""]
        for word in [*words, ""]:
            if word and (_capitalized(word) or (chunk and word[0].isdigit())):
                chunk.append(word)
                continue
            while chunk and chunk[0].lower() in _STARTERS:
                previous = [chunk.pop(0)]
            title = " ".join(chunk).strip(" :-")
            lead = previous[0].lower()
            named = lead in {"phim", "bộ", "xem", "coi", "tìm", "kiếm", "có", "tên", "là"}
            if title and len(title) >= 2 and title.lower() not in NOT_TITLES:
                if named or word.lower() == "của" or title == text.strip(" .?!"):
                    return title
            chunk = []
            previous = [word]
    return None


# ---------- Câu ngoài chủ đề ----------
def is_off_topic(text: str) -> bool:
    """Câu không nhắc gì tới phim. Chỉ gọi khi chưa tách được thể loại, tâm trạng, tên phim hay tên người."""
    cfg = load_rules_config()
    folded = f" {fold_text(text)} "
    low = f" {' '.join(w.lower() for w in _TOKEN.findall(text))} "

    def has(words: Sequence[str]) -> bool:
        # So có dấu trước; câu gõ không dấu thì mới so bản bỏ dấu
        return any(f" {w} " in low or (text.isascii() and f" {fold_text(w)} " in folded) for w in words)

    if has(["phim", "movie", "film"]):
        return False
    return has(cfg.get("offtopic_words_vi", [])) or not has(cfg.get("movie_words_vi", []))
