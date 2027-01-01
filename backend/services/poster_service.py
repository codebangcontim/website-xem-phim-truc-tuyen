"""
Dịch vụ tự động tra cứu & lưu đệm poster dọc (2:3) chuẩn rạp cho toàn bộ 9.734 phim MovieLens.
- Chuẩn hoá tên phim kiểu MovieLens (VD: "Matrix, The (1999)" -> "The Matrix", year=1999).
- Tra cứu qua endpoint công khai không cần API key, đổi kích thước tối ưu `_V1_UX400_.jpg`.
- Lưu đệm bền vững tại `ml/data/poster_cache.json` + bộ nhớ RAM để lần gọi sau đạt 0 ms.
"""

from __future__ import annotations

import json
import re
import threading
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
CACHE_PATH = REPO_ROOT / "ml" / "data" / "poster_cache.json"

_LOCK = threading.Lock()
_CACHE: dict[str, str] = {}
_CACHE_LOADED = False


def _load_cache() -> None:
    global _CACHE_LOADED, _CACHE
    if _CACHE_LOADED:
        return
    with _LOCK:
        if _CACHE_LOADED:
            return
        if CACHE_PATH.exists():
            try:
                raw = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    _CACHE = {str(k): str(v) for k, v in raw.items() if v}
            except Exception:
                _CACHE = {}
        _CACHE_LOADED = True


def _save_cache() -> None:
    try:
        CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        CACHE_PATH.write_text(
            json.dumps(_CACHE, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception:
        pass


def normalize_movielens_title(raw_title: str) -> tuple[str, int | None]:
    """Chuyển 'Matrix, The (1999)' -> ('The Matrix', 1999)."""
    title = str(raw_title or "").strip()
    year: int | None = None
    year_match = re.search(r"\((\d{4})\)\s*$", title)
    if year_match:
        year = int(year_match.group(1))
        title = title[: year_match.start()].strip()

    # Loại bỏ tên phụ trong ngoặc như "(a.k.a. 12 Monkeys)" hoặc "(Sen to Chihiro...)"
    title = re.sub(r"\s*\([^)]*\)\s*", " ", title).strip()

    # Đảo hậu tố ", The" / ", A" / ", An" lên đầu
    article_match = re.match(r"^(.+),\s*(The|A|An)$", title, flags=re.IGNORECASE)
    if article_match:
        title = f"{article_match.group(2)} {article_match.group(1)}"

    return re.sub(r"\s+", " ", title).strip(), year


def _resize_amazon_poster(url: str, width: int = 400) -> str:
    if "m.media-amazon.com/images/" in url and "_V1_" in url:
        return re.sub(r"_V1_.*\.jpg$", f"_V1_UX{width}_.jpg", url)
    return url


def _fetch_imdb_poster(title: str, year: int | None) -> str | None:
    queries = []
    if year:
        queries.append(f"{title} {year}")
    queries.append(title)

    for q in queries:
        try:
            encoded = urllib.parse.quote(q)
            url = f"https://v3.sg.media-imdb.com/suggestion/x/{encoded}.json"
            req = urllib.request.Request(
                url,
                headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
            )
            with urllib.request.urlopen(req, timeout=2.8) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="ignore"))
            candidates = data.get("d") or []
            best_url: str | None = None
            best_score = -1
            for item in candidates:
                img = (item.get("i") or {}).get("imageUrl")
                if not img:
                    continue
                score = 0
                qid = str(item.get("qid") or "").lower()
                if qid in ("movie", "tvmovie", "short"):
                    score += 3
                item_year = item.get("y")
                if year and isinstance(item_year, int):
                    diff = abs(item_year - year)
                    if diff == 0:
                        score += 5
                    elif diff == 1:
                        score += 2
                label = str(item.get("l") or "").lower()
                if label == title.lower():
                    score += 3
                if score > best_score:
                    best_score = score
                    best_url = img
            if best_url:
                return _resize_amazon_poster(best_url, width=400)
        except Exception:
            continue
    return None


def resolve_poster_url(movie_id: int | str, raw_title: str) -> str | None:
    _load_cache()
    key = str(movie_id)
    with _LOCK:
        if key in _CACHE:
            return _CACHE[key] or None

    clean_title, year = normalize_movielens_title(raw_title)
    if not clean_title:
        return None
    url = _fetch_imdb_poster(clean_title, year)
    if url:
        with _LOCK:
            _CACHE[key] = url
    return url


def resolve_posters_batch(movies: list[tuple[int | str, str]]) -> dict[str, str]:
    """Tra cứu song song poster cho danh sách (movie_id, title) và lưu cache một lần."""
    _load_cache()
    result: dict[str, str] = {}
    missing: list[tuple[str, str]] = []

    with _LOCK:
        for mid, title in movies:
            key = str(mid)
            if key in _CACHE and _CACHE[key]:
                result[key] = _CACHE[key]
            else:
                missing.append((key, title))

    if not missing:
        return result

    updated = False
    with ThreadPoolExecutor(max_workers=min(8, len(missing))) as pool:
        futures = {
            pool.submit(resolve_poster_url, key, title): key
            for key, title in missing
        }
        for fut, key in futures.items():
            try:
                url = fut.result(timeout=4.0)
                if url:
                    result[key] = url
                    updated = True
            except Exception:
                pass

    if updated:
        with _LOCK:
            _save_cache()

    return result


def attach_posters_to_dicts(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    pairs = [(m.get("movie_id"), m.get("title", "")) for m in items if m.get("movie_id") and not m.get("poster_url")]
    posters = resolve_posters_batch(pairs)
    for m in items:
        key = str(m.get("movie_id"))
        if key in posters:
            m["poster_url"] = posters[key]
    return items
