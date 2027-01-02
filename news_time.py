# -*- coding: utf-8 -*-
"""報導時間校正：Bing 新聞 RSS 給的發布時間常常比實際早 14 小時。

2027-01-02 稽核：傳播時間軸是最常見的錯誤。用封存資料比對同一篇報導在 Google 和 Bing 的時間，
當天剛發布的報導，Bing 大多剛好早 14 小時；也有對的，光看 RSS 分不出來。Google 的時間沒有這個問題。

只處理時間來自 Bing 的報導，依序：
1. 抓得到原網頁 → 用網頁自己寫的發布時間（離 RSS 太遠、或剛好半夜 0 點的不用）。
2. 同標題的 Google 報導剛好晚 14 小時 → 加 14 小時。
3. 加 14 小時會變成未來 → 原本的時間是對的。
4. 其他分不出來的 → 標「未知時間」，不拿來判斷誰先報。
"""
import json
import re
from datetime import datetime, timedelta, timezone

TW_TZ = timezone(timedelta(hours=8))
SHIFT = 14 * 3600
UTC_SLIP = 8 * 3600
NEAR = 30 * 60        # 網頁時間和 RSS 時間差在半小時內算同一個
DAY = 86400
FUTURE_OK = 10 * 60   # 容許網站時鐘快一點
UNKNOWN = "未知時間"

_META_RE = re.compile(r"<meta\b[^>]*>", re.IGNORECASE)
_NAME_RE = re.compile(r"""(?:property|name|itemprop)\s*=\s*["'](?:article:published_time|og:published_time|datepublished|pubdate|publishdate)["']""",
                      re.IGNORECASE)
_CONTENT_RE = re.compile(r"""content\s*=\s*["']([^"']+)["']""", re.IGNORECASE)
_JSONLD_RE = re.compile(r'"datePublished"\s*:\s*("(?:[^"\\]|\\.)*")')


def parse_page_time(text):
    """網頁寫的時間 → (timestamp, 是不是標成 UTC)；沒寫時區當台灣時間。
    只有日期的（沒寫幾點幾分，或寫成 0 點 0 分）不算。失敗回 (0, False)。"""
    s = (text or "").strip().replace("/", "-")
    m = re.match(r"(\d{4}-\d{1,2}-\d{1,2})[T\s]+(\d{1,2}:\d{2})(?::(\d{2}))?(?:\.\d+)?\s*(Z|[+-]\d{2}:?\d{2})?\s*$", s, re.IGNORECASE)
    if not m or re.fullmatch(r"0?0:0[01]", m.group(2)):
        return 0, False
    try:
        dt = datetime.strptime(f"{m.group(1)} {m.group(2)}:{m.group(3) or '00'}", "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return 0, False
    zone = (m.group(4) or "").upper()
    if zone == "Z":
        tz = timezone.utc
    elif zone:
        sign = -1 if zone[0] == "-" else 1
        tz = timezone(sign * timedelta(hours=int(zone[1:3]), minutes=int(zone[-2:])))
    else:
        tz = TW_TZ
    return dt.replace(tzinfo=tz).timestamp(), tz.utcoffset(None) == timedelta(0)


def page_time(raw_html):
    """從網頁原始碼找發布時間（meta 欄位優先，再找 JSON-LD 的 datePublished），格式同 parse_page_time。"""
    for tag in _META_RE.findall(raw_html or ""):
        if _NAME_RE.search(tag):
            m = _CONTENT_RE.search(tag)
            found = parse_page_time(m.group(1)) if m else (0, False)
            if found[0]:
                return found
    m = _JSONLD_RE.search(raw_html or "")
    if m:
        try:
            return parse_page_time(json.loads(m.group(1)))
        except ValueError:
            pass
    return 0, False


def is_midnight(ts):
    """台灣時間 00:00、00:01：只有日期、沒有時間時的預設值，不能當成半夜發稿。"""
    return int(ts + UTC_SLIP) % DAY < 120


def _from_page(page, rss_ts, now):
    """網頁時間能不能用。有些網站把台灣時間標成 UTC，會晚 8 小時：標 UTC、而且減 8 小時剛好對上 RSS 才照改。"""
    page_ts, utc = page
    def matches(ts):
        return any(abs(ts - t) <= NEAR for t in (rss_ts, rss_ts + SHIFT))

    if not page_ts or is_midnight(page_ts):
        return 0
    if utc and not is_midnight(rss_ts) and not matches(page_ts) and matches(page_ts - UTC_SLIP):
        return page_ts - UTC_SLIP
    # 離 RSS 時間太遠的，多半抓到相關報導、網站本身的日期或沒填的預設值（0001-01-01）
    return page_ts if rss_ts - DAY <= page_ts <= min(now + FUTURE_OK, rss_ts + SHIFT + DAY) else 0


def _set(a, ts):
    a["timestamp"] = ts
    a["time_str"] = datetime.fromtimestamp(ts, TW_TZ).strftime("%Y-%m-%d %H:%M") if ts else UNKNOWN


def correct(articles, page_times, now, title_key):
    """就地校正 time_from 是 bing 的報導，回傳各種處理的篇數。page_times：{網址: page_time 的結果}。"""
    stats = {"page": 0, "shifted": 0, "kept": 0, "unknown": 0}
    google = {}
    for a in articles:
        if a.get("time_from") == "google" and a.get("timestamp", 0) > 0:
            google.setdefault(title_key(a["title"]), []).append(a["timestamp"])
    for a in articles:
        if a.get("time_from") != "bing" or a.get("timestamp", 0) <= 0:
            continue
        ts = a["timestamp"]
        page_ts = _from_page(page_times.get(a.get("direct_url"), (0, False)), ts, now)
        if page_ts:
            _set(a, page_ts)
            stats["page"] += 1
        elif any(abs(g - ts - SHIFT) <= 120 for g in google.get(title_key(a["title"]), []) if title_key(a["title"])):
            _set(a, ts + SHIFT)
            stats["shifted"] += 1
        elif ts + SHIFT > now + FUTURE_OK and not is_midnight(ts):
            stats["kept"] += 1
        else:
            _set(a, 0)
            stats["unknown"] += 1
    return stats


def date_note(now_tw):
    """提示詞用：今天的日期和年份換算。原本沒寫，AI 會把「明年」「114年」換算成錯的年份。"""
    y = now_tw.year
    return (f"今天是 {y} 年 {now_tw.month} 月 {now_tw.day} 日（民國 {y - 1911} 年）。民國年加 1911 才是西元年。"
            f"報導寫「今年」「明年」「去年」時，以那篇報導的發布日期換算；換算不出來就照原文寫，不要自己補年份。")
