import os
import re
import sys
import html
import json
import time
import urllib.parse
import xml.etree.ElementTree as ET
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone, timedelta
import requests

import blindspot
import cite_check
import evidence
import grounding
import news_time

API_KEY = os.environ.get("GEMINI_API_KEY")
TW_TZ = timezone(timedelta(hours=8))
DATA_FILE = "news_history.json"
# 每期報告的永久封存（news_history.json 只留最新 30 期）：官網單期報告頁 /r/<id> 和網站地圖讀這裡
ARCHIVE_DIR = "archive"

# 主分析模型設定（每天僅跑 3 次；若未來想更進一步提升文筆可改為 gemini-2.5-pro）
# 可用 GitHub Secrets／環境變數 GEMINI_MODEL 一次切換模型（換模型前請先手動跑一次 workflow 確認輸出格式）
TOPIC_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
ANALYSIS_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
ANALYSIS_THINKING_BUDGET = 4096
GEMINI_MAX_ATTEMPTS = 3
GEMINI_BACKOFF_SECONDS = [10, 30]  # 限流（429）或暫時錯誤時的等待秒數
# 輸出上限（含思考 token）：防止 AI 暴衝輸出空白（曾單期輸出 200 萬個空白、報告被截斷）
TOPIC_MAX_OUTPUT_TOKENS = 512
ANALYSIS_MAX_OUTPUT_TOKENS = 16384  # 思考 4096＋報告；正常報告約 4～6 千 token
# 手動執行 workflow 時勾選 force 才會在同一時段重跑
FORCE_RUN = os.environ.get("FORCE_RUN", "").strip().lower() == "true"
# 試跑（--dry-run 或 DRY_RUN=true）：完整跑一次抓取＋AI 分析＋檢查，但不寫入 news_history.json，結果只顯示在 Summary
DRY_RUN = os.environ.get("DRY_RUN", "").strip().lower() == "true"

# 內文抓取上限（跨 4 陣營各最多 3 篇、總計最多 12 篇；20261204 由 2 篇／8 篇提高）
MAX_FULLTEXT_PER_CAMP = 3
MAX_FULLTEXT_TOTAL = 12
MAX_EXCERPT_CHARS = 2000  # 20261228：750 → 2000，發言多半在內文後段，抓太短就找不到原文根據

# 內文抓取：單頁最多讀取位元組數、並行執行緒數、每陣營最多嘗試幾家媒體
MAX_PAGE_BYTES = 400_000
FETCH_WORKERS = 8
MAX_CANDIDATES_PER_CAMP = 8

# 保留 30 篇清單時，優先留下「拿得到原始網址」的報導（才抓得到內文）：最多優先幾篇、最舊幾小時
MAX_FETCHABLE_PRIORITY = 15
FETCHABLE_PRIORITY_MAX_AGE_HOURS = 72

# 一致性檢查（20261204 新增）：報告產生後，檢查同一句引述的發言者前後是否一致
# 環境變數 CONSISTENCY_CHECK=off 可關掉 AI 檢查（程式內建的比對仍會執行，不花 AI 費用）
CONSISTENCY_CHECK_AI = os.environ.get("CONSISTENCY_CHECK", "on").strip().lower() != "off"
CHECK_THINKING_BUDGET = 1024
CHECK_MAX_OUTPUT_TOKENS = 2048

# 原文根據檢查（evidence.py，20261228）：找不到報導原句就不寫；環境變數 EVIDENCE_CHECK=off 可關閉
EVIDENCE_CHECK = os.environ.get("EVIDENCE_CHECK", "on").strip().lower() != "off"
EVIDENCE_THINKING_BUDGET = 4096
EVIDENCE_MAX_OUTPUT_TOKENS = 16384
CITE_TOTAL_SECONDS = 150        # 出處核對（cite_check.py）另外最多用這麼久
EVIDENCE_TOTAL_SECONDS = 240   # 整個檢查最多用這麼久：流程上限 25 分鐘，不能為了檢查害整期沒發

BROAD_QUERY = "(政治 OR 立法院 OR 行政院 OR 總統府 OR 國民黨 OR 民進黨 OR 民眾黨) when:18h"

# 每次執行的抓取統計，會存進 news_history.json 的 fetch_stats，方便之後追蹤全文比例
FETCH_STATS = {}

# 較友善、易成功抓取純文字內文的台灣主流媒體網域（優先抽取內文）
SCRAPER_FRIENDLY_DOMAINS = [
    "cna.com.tw", "news.pts.org.tw", "rti.org.tw",
    "news.ltn.com.tw", "udn.com", "ettoday.net",
    "nownews.com", "news.tvbs.com.tw", "setn.com",
    "ftvnews.com.tw", "newtalk.tw", "cnews.com.tw",
    "taisounds.com", "chinatimes.com", "storm.mg",
    "mirrormedia.mg", "upmedia.mg", "rwnews.tw"
]

# 過濾網頁雜訊與版權頁尾段落
BOILERPLATE_HINTS = [
    "版權所有", "copyright", "下載app", "下載 app", "加入會員", "訂閱",
    "延伸閱讀", "推薦閱讀", "看更多", "相關新聞", "點我", "追蹤我們",
    "cookie", "隱私權", "授權轉載", "未經授權", "更多新聞", "精彩內容",
    "按讚", "加入line", "官方line", "掃描qr"
]

# ==========================================
# 媒體光譜共用規則（官網 app.py、本程式、LINE 機器人 worker.js 共用 media_spectrum.json）
# 轉載入口黑名單、媒體光譜字典、陣營關鍵字都在該檔維護，修改分類只要改一處
# ==========================================
RULES_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "media_spectrum.json")


def load_media_rules(path=RULES_FILE):
    if not os.path.exists(path):
        raise FileNotFoundError(
            f"找不到 {os.path.basename(path)}（媒體光譜共用規則檔），請放在 GitHub 專案根目錄、與本程式同一層。"
        )
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


MEDIA_RULES = load_media_rules()
CAMP_LABELS = MEDIA_RULES["camp_labels"]
AGGREGATOR_BLACKLIST = MEDIA_RULES["aggregator_blacklist"]
# 名稱長的優先比對，確保「中天新聞網」優先於「中天新聞」、「TVBS新聞網」優先於「TVBS」
MEDIA_KEYS_LONGEST_FIRST = sorted(MEDIA_RULES["media"].keys(), key=len, reverse=True)

BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "zh-TW,zh;q=0.9,en-US;q=0.8",
}

# 共用連線（Session）：重複利用 TCP/TLS 連線，減少 Google／Bing／Gemini 的連線開銷
SESSION = requests.Session()
SESSION.headers.update(BROWSER_HEADERS)


def is_aggregator(source_name):
    s_lower = (source_name or "").lower()
    return any(b.lower() in s_lower for b in AGGREGATOR_BLACKLIST)


def match_media(source_name):
    """回傳 media_spectrum.json 中「名稱最長」且包含於媒體名稱的那一筆；找不到回傳 None。"""
    s = source_name or ""
    for key in MEDIA_KEYS_LONGEST_FIRST:
        if key in s:
            return MEDIA_RULES["media"][key]
    return None


def match_media_key(source_name):
    s = source_name or ""
    for key in MEDIA_KEYS_LONGEST_FIRST:
        if key in s:
            return key
    return None


def canonical_outlet(source_name):
    """回傳這家媒體在 media_spectrum.json 的代表名稱；別名條目可用選填欄位 alias_of 指向本名。"""
    key = match_media_key(source_name)
    if not key:
        return None
    return MEDIA_RULES["media"][key].get("alias_of") or key


_NAME_SUFFIXES = ("新聞網", "電子報", "新聞雲", "新聞")


def _strip_media_name(name):
    s = re.sub(r"\s+", "", name or "").lower()
    for suf in _NAME_SUFFIXES:
        if s.endswith(suf) and len(s) > len(suf):
            return s[: -len(suf)]
    return s


def _name_contains(a, b):
    a, b = _strip_media_name(a), _strip_media_name(b)
    return len(a) >= 2 and len(b) >= 2 and (a in b or b in a)


def same_outlet(name_a, name_b):
    """兩個媒體名稱是不是同一家的不同寫法（例：TVBS新聞網／TVBS新聞、自由時報電子報／自由時報、Rti 中央廣播電臺／中央廣播電臺）。"""
    ca, cb = canonical_outlet(name_a), canonical_outlet(name_b)
    if ca and cb:
        return ca == cb or _name_contains(ca, cb)
    if ca or cb:
        return False  # 一家在名單內、另一家不在，不當成同一家
    return _name_contains(name_a, name_b)


def normalize_title(title):
    """去掉「 - 媒體名」尾巴、空白與標點，用來比對 Google 和 Bing 抓到的是不是同一篇。"""
    t = (title or "").split(" - ")[0]
    return re.sub(r"[\W_]+", "", t).lower()


def title_key(title):
    t = normalize_title(title)
    return t[:24] if len(t) >= 10 else ""


def get_media_bias_tag(source_name):
    m = match_media(source_name)
    return m["desc"] if m else MEDIA_RULES["default_desc"]


def classify_camp_bucket(source_name, bias_tag=""):
    """與官網 app.py、LINE 機器人 worker.js 同一套規則（bias_tag 參數保留以相容舊呼叫）。"""
    m = match_media(source_name)
    if m:
        return CAMP_LABELS[m["camp"]]
    s = source_name or ""
    for camp in ("green", "blue", "white"):
        if any(k in s for k in MEDIA_RULES["keyword_fallback"][camp]):
            return CAMP_LABELS[camp]
    return CAMP_LABELS["neutral"]


def parse_pub_date(pub_raw):
    """RSS pubDate → (台灣時間字串, timestamp)；解析失敗回傳 ("未知時間", 0)。"""
    try:
        dt = parsedate_to_datetime(pub_raw).astimezone(TW_TZ)
        return dt.strftime("%Y-%m-%d %H:%M"), dt.timestamp()
    except Exception:
        return "未知時間", 0


def unwrap_bing_url(bing_link):
    """從 Bing News 跳轉連結中直接萃取出未加密的媒體原始網址。"""
    try:
        parsed = urllib.parse.urlparse(bing_link)
        qs = urllib.parse.parse_qs(parsed.query)
        if "url" in qs and qs["url"]:
            return qs["url"][0]
    except Exception:
        pass
    return bing_link


def clean_html_text(raw):
    text = re.sub(r"<[^>]+>", " ", raw or "")
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def fetch_rss(query, max_items=45):
    encoded = urllib.parse.quote(query)
    url = (
        f"https://news.google.com/rss/search?"
        f"q={encoded}&hl=zh-TW&gl=TW&ceid=TW:zh-Hant"
    )
    try:
        resp = SESSION.get(url, timeout=20)
        resp.raise_for_status()
        root = ET.fromstring(resp.content)
    except Exception as e:
        print(f"Google RSS 抓取異常 ({query}): {e}")
        return []

    articles = []
    for item in root.findall(".//item"):
        source = (item.findtext("source") or "").strip() or "未知媒體"
        if is_aggregator(source):
            continue

        title = item.findtext("title") or ""
        link = item.findtext("link") or ""
        ts_str, ts_val = parse_pub_date(item.findtext("pubDate") or "")

        articles.append({
            "source": source,
            "bias_tag": get_media_bias_tag(source),
            "title": title.strip(),
            "link": link.strip(),
            "direct_url": "",
            "snippet": "",
            "time_str": ts_str,
            "timestamp": ts_val,
            "time_from": "google"
        })
        if len(articles) >= max_items:
            break
    return articles


def fetch_bing_rss(query, max_items=25, sort_by_date=False):
    """補充抓取 Bing News 台灣繁中 RSS，取得未加密原始網址與導言摘要。
    sort_by_date=True 時請 Bing 依時間排序，比較容易對上 Google 那邊的最新報導。"""
    encoded = urllib.parse.quote(query)
    url = f"https://www.bing.com/news/search?q={encoded}&format=rss&mkt=zh-TW&setlang=zh-Hant"
    if sort_by_date:
        url += "&qft=" + urllib.parse.quote('sortbydate="1"')
    root = None
    for attempt in range(2):
        try:
            resp = SESSION.get(url, timeout=15)
            resp.raise_for_status()
            root = ET.fromstring(resp.content)
            break
        except Exception as e:
            print(f"Bing RSS 抓取異常 ({query}，第 {attempt + 1} 次): {e}")
            if attempt == 0:
                time.sleep(2)
    if root is None:
        return []

    now_ts = time.time()
    max_age_sec = 7 * 24 * 3600
    articles = []

    for item in root.findall(".//item"):
        source = ""
        for child in item:
            if child.tag.lower().endswith("source") and child.text:
                source = child.text.strip()
                break
        if not source:
            source = "未知媒體"
        if is_aggregator(source):
            continue

        title = (item.findtext("title") or "").strip()
        raw_link = (item.findtext("link") or "").strip()
        direct_url = unwrap_bing_url(raw_link)
        snippet = clean_html_text(item.findtext("description") or "")[:220]
        ts_str, ts_val = parse_pub_date((item.findtext("pubDate") or "").strip())

        if ts_val > 0 and (now_ts - ts_val) > max_age_sec:
            continue

        articles.append({
            "source": source,
            "bias_tag": get_media_bias_tag(source),
            "title": f"{title} - {source}" if source not in title else title,
            "link": direct_url,
            "direct_url": direct_url,
            "snippet": snippet,
            "time_str": ts_str,
            "timestamp": ts_val,
            "time_from": "bing"  # Bing 的時間常差 14 小時，抓完內文後由 news_time.correct 校正
        })
        if len(articles) >= max_items:
            break
    return articles


# ==========================================
# 20261206：來源和議題的相關性篩選
# 12/6 早報「奶昔大哥 入黨」30 篇裡約 25 篇和議題無關（Google News 搜尋混進氣溫、槍擊、公益募款等新聞），
# 其中 22 篇是綠營媒體，官網光譜條和交給 AI 的陣營篇數都被灌水。
# 做法：標題或導言含議題關鍵字的直接保留；不含的有 RELEVANCE_AI_MIN 篇以上時，多一次 AI 判斷是不是同一事件；
# 篇數不夠就少收，不用無關報導補滿 30 篇。
# ==========================================
RELEVANCE_AI_MIN = 3       # 標題、導言都沒有關鍵字的報導達到這個篇數，才請 AI 判斷（1～2 篇直接保留）
RELEVANCE_AI_MAX_ITEMS = 60
RELEVANCE_LOW_WARN = 10    # 相關報導少於這個篇數時，在 Summary 提醒
_FW_DIGITS = str.maketrans("０１２３４５６７８９", "0123456789")


def _norm_for_match(text):
    t = (text or "").translate(_FW_DIGITS).replace("臺", "台")
    t = re.sub(r"[兩二]萬", "2萬", t)
    t = t.replace("一萬", "1萬")
    return re.sub(r"\s+", "", t)


def _topic_grams(word):
    w = _norm_for_match(word)
    if len(w) <= 2:
        return [w] if w else []
    return [w[i:i + 2] for i in range(len(w) - 1)]


def topic_match(article, hot_topic):
    """標題（去掉「 - 媒體名」）或導言是否含議題關鍵字。
    每個關鍵字切成兩字一組，命中一半以上就算含有，例如「立委補選」也認得「補選立委」、「普發2萬」也認得「普發兩萬」；
    「奶昔大哥」要命中 2 組，只有「大哥」兩個字不算。"""
    text = _norm_for_match((article.get("title") or "").split(" - ")[0] + " " + (article.get("snippet") or ""))
    for word in [w for w in (hot_topic or "").split() if w]:
        grams = _topic_grams(word)
        if not grams:
            continue
        hit = sum(1 for g in grams if g in text)
        if hit >= max(1, -(-len(grams) // 2)):
            return True
    return False


def topic_cooccur_titles(hot_topic, pool):
    """選題檢查（20261209，《中文報告瑕疵交接單20261207v3》第 1 項）：
    兩個關鍵字時，回傳標題池裡「同時含兩個關鍵字」的標題（只看標題、去掉媒體名，比對規則同 topic_match）；
    只有一個關鍵字時回傳 None（不用檢查）。
    回傳空清單＝沒有任何一則標題同時提到兩個詞，很可能是兩件不同的事（12/7 午報「蔣萬安 曠世智能」、
    12/6 午報「林廷翰 普發2萬」），或關鍵字選得不好（12/8 晚報「核能 政策」抓進香港的「查冊政策」）。"""
    words = [w for w in (hot_topic or "").split() if w]
    if len(words) < 2:
        return None
    return [a for a in pool if all(topic_match({"title": a.get("title", "")}, w) for w in words)]


def judge_relevance_ai(hot_topic, matched, unmatched):
    """請 AI 判斷標題沒有關鍵字的報導是不是同一事件。回傳 (相關的 unmatched 索引集合, 是否完成)。"""
    examples = "\n".join(f"- {a['title'].split(' - ')[0]}" for a in matched[:12]) or "（無）"
    items = []
    for i, a in enumerate(unmatched[:RELEVANCE_AI_MAX_ITEMS], 1):
        snip = f"｜導言：{a['snippet'][:80]}" if a.get("snippet") else ""
        items.append(f"{i}. [{a['source']}] {a['title'].split(' - ')[0]}{snip}")
    prompt = f"""你是新聞編輯。本期要分析的台灣政治事件，搜尋關鍵字是【{hot_topic}】。
「已確認相關」是標題含有關鍵字的報導，代表這個事件；「待判斷」是標題沒有關鍵字的報導。
請判斷每一篇待判斷的報導，和這個議題有沒有關係。
- 算相關：同一事件、它的後續發展、當事人或各陣營的回應、同一爭議引發的修法或調查、評論這件事的分析。
- 不算相關：在講另一件事的新聞（例如其他選舉的結果或驗票、其他人事、社會案件、天氣、生活消費、公益活動），即使是同一個政黨或同一個人。
- 拿不準的時候算相關。

【已確認相關】
{examples}

【待判斷】
{chr(10).join(items)}

請只輸出 JSON：{{"related":[相關報導的編號]}}；都不相關就輸出 {{"related":[]}}。
"""
    try:
        raw = call_gemini(prompt, model=TOPIC_MODEL, thinking_budget=0, max_output_tokens=512, json_mode=True)
        data = parse_json_loose(raw)
        related = set()
        for x in data.get("related") or []:
            try:
                n = int(x)
            except (TypeError, ValueError):
                continue
            if 1 <= n <= len(items):
                related.add(n - 1)
        return related, True
    except Exception as e:
        print(f"⚠️ 相關性 AI 判斷未完成（{e}），改用關鍵字比對結果")
        return set(), False


def filter_relevant(articles, hot_topic):
    """回傳 (相關報導, 統計)。統計：method＝all_match／kept_few／ai／rule／no_key，dropped＝篩掉篇數。"""
    matched = [a for a in articles if topic_match(a, hot_topic)]
    unmatched = [a for a in articles if not topic_match(a, hot_topic)]
    if not unmatched:
        return articles, {"method": "all_match", "dropped": 0}
    if len(unmatched) < RELEVANCE_AI_MIN:
        return articles, {"method": "kept_few", "dropped": 0}
    if API_KEY:
        related, ok = judge_relevance_ai(hot_topic, matched, unmatched)
        if ok:
            keep_ids = {id(a) for a in matched} | {id(unmatched[i]) for i in related}
            kept = [a for a in articles if id(a) in keep_ids]
            dropped = [a for a in articles if id(a) not in keep_ids]
            for a in dropped[:40]:
                print(f"  篩掉（AI 判斷無關）：[{a['source']}] {a['title'][:50]}")
            return kept, {"method": "ai", "dropped": len(dropped)}
        method = "rule"
    else:
        method = "no_key"
    # AI 沒有完成：關鍵字比對有 3 篇以上才篩，否則維持原樣（避免只剩 1、2 篇）
    if len(matched) >= 3:
        return matched, {"method": method, "dropped": len(unmatched)}
    return articles, {"method": method + "_kept", "dropped": 0}


def fetch_topic_articles(hot_topic, pool):
    """
    結合 Google News RSS 與 Bing News RSS 抓取原生媒體報導。
    Google 的連結是加密轉址、抓不到內文；Bing 才有原始網址，所以合併時要盡量把 Bing 的網址對回 Google 的同一篇報導。
    """
    words = [w for w in hot_topic.split() if w]
    short_topic = " ".join(words[:2]) if len(words) >= 2 else hot_topic

    queries_to_try = [f"{hot_topic} when:24h"]
    if short_topic != hot_topic:
        queries_to_try.append(f"{short_topic} when:24h")
    queries_to_try.append(f"{short_topic} when:48h")
    queries_to_try.append(f"{short_topic} when:72h")

    merged_map = {}
    title_index = {}  # 正規化標題 → 已收錄的報導（用來對回「同一家媒體、名稱寫法不同」的同一篇）

    def fill(existing, a):
        # 新來源有原始網址或導言摘要時，補進既有紀錄
        if not existing.get("direct_url") and a.get("direct_url"):
            existing["direct_url"] = a["direct_url"]
        if not existing.get("snippet") and a.get("snippet"):
            existing["snippet"] = a["snippet"]
        if existing.get("timestamp", 0) == 0 and a.get("timestamp", 0) > 0:
            existing["timestamp"] = a["timestamp"]
            existing["time_str"] = a["time_str"]
            existing["time_from"] = a.get("time_from", "")

    def merge_batch(batch):
        added = matched = 0
        for a in batch:
            clean_title = a["title"].split(" - ")[0].strip()
            dedup_key = (a["source"], clean_title[:16])
            tkey = title_key(a["title"])
            existing = merged_map.get(dedup_key)
            if existing is None and tkey:
                # 同一篇報導在 Google 和 Bing 的媒體名稱常常不同（TVBS新聞／TVBS新聞網、自由時報／自由時報電子報），
                # 舊版因此對不上：原始網址沒補進去，清單裡還多一篇重複的
                for cand in title_index.get(tkey, []):
                    if same_outlet(cand["source"], a["source"]):
                        existing = cand
                        break
            if existing is None:
                merged_map[dedup_key] = a
                if tkey:
                    title_index.setdefault(tkey, []).append(a)
                added += 1
            else:
                fill(existing, a)
                matched += 1
        return added, matched

    for q in queries_to_try:
        merge_batch(fetch_rss(q, max_items=35))
        # 20261206：改用「標題含關鍵字」的篇數判斷夠不夠，無關報導多的時候會繼續放寬時間範圍多找一些
        n_match = sum(1 for a in merged_map.values() if topic_match(a, hot_topic))
        print(f"Google 查詢「{q}」後，累計不重複原生報導：{len(merged_map)} 篇（標題含關鍵字 {n_match} 篇）")
        if n_match >= 15:
            break
    FETCH_STATS["google"] = len(merged_map)

    # 補撈 Bing News RSS（提供原始網址與導言摘要）：依關聯、依時間各查一次
    bing_counts, bing_added, bing_matched = [], 0, 0
    for by_date in (False, True):
        bing_batch = fetch_bing_rss(short_topic, max_items=25, sort_by_date=by_date)
        added, matched = merge_batch(bing_batch)
        bing_counts.append(len(bing_batch))
        bing_added += added
        bing_matched += matched
        print(f"Bing 查詢（{'依時間' if by_date else '依關聯'}）：{len(bing_batch)} 篇，"
              f"對上既有報導 {matched} 篇、新增 {added} 篇")
    FETCH_STATS["bing"] = bing_counts
    FETCH_STATS["bing_new"] = bing_added
    print(f"合併 Bing News 備援與直連網址後，累計不重複原生報導：{len(merged_map)} 篇")

    merged = list(merged_map.values())
    merged, rel = filter_relevant(merged, hot_topic)
    FETCH_STATS["relevant"] = len(merged)
    FETCH_STATS["dropped"] = rel["dropped"]
    FETCH_STATS["relevance"] = rel["method"]
    print(f"相關性篩選（{rel['method']}）：保留 {len(merged)} 篇，篩掉 {rel['dropped']} 篇")

    if len(merged) < 6:
        # 相關報導太少：只補綜合政治新聞池裡標題含關鍵字的報導，不拿無關報導補滿
        seen = {normalize_title(a["title"]) for a in merged}
        added = 0
        for a in pool:
            nt = normalize_title(a["title"])
            if nt and nt not in seen and topic_match(a, hot_topic):
                merged.append(a)
                seen.add(nt)
                added += 1
        if added:
            FETCH_STATS["pool_added"] = added
            FETCH_STATS["relevant"] = len(merged)
            print(f"相關報導不足 6 篇，從綜合政治新聞池補上 {added} 篇含關鍵字的報導")
    if len(merged) < 3:
        print("相關報導不到 3 篇，回退採用綜合政治新聞池前 25 篇")
        FETCH_STATS["fetchable"] = 0
        FETCH_STATS["fallback"] = "pool"
        return pool[:25]

    # 保留 30 篇：先留「有原始網址、72 小時內」的報導（最多 15 篇），其餘名額依時間由新到舊補滿。
    # 舊版只留最新 30 篇，Bing 找到的報導常常整批被擠掉（12/3 晚報：38 篇裡有原始網址的 3 篇全被擠掉，內文 0 篇）
    merged.sort(key=lambda x: x.get("timestamp", 0), reverse=True)
    now_ts = time.time()
    max_age = FETCHABLE_PRIORITY_MAX_AGE_HOURS * 3600
    priority = [
        a for a in merged
        if a.get("direct_url") and a.get("timestamp", 0) > 0 and (now_ts - a["timestamp"]) <= max_age
    ][:MAX_FETCHABLE_PRIORITY]
    priority_ids = {id(a) for a in priority}
    rest = [a for a in merged if id(a) not in priority_ids]
    keep = priority + rest[: max(0, 30 - len(priority))]
    keep.sort(key=lambda x: x.get("timestamp", 0), reverse=True)
    FETCH_STATS["fetchable"] = sum(1 for a in keep if a.get("direct_url"))
    print(f"保留 {len(keep)} 篇，其中有原始網址（可嘗試抓內文）{FETCH_STATS['fetchable']} 篇")
    return keep


def extract_article_excerpt(raw_html, max_chars=MAX_EXCERPT_CHARS):
    """純標準庫 HTML 內文段落萃取器（零額外相依套件）。"""
    cleaned = re.sub(
        r"<(script|style|noscript|nav|header|footer|aside|form)[^>]*>[\s\S]*?</\1>",
        " ",
        raw_html,
        flags=re.IGNORECASE
    )
    # 用 <p(?:\s[^>]*)?> 而非 <p[^>]*>，避免誤配 <path>、<picture>、<param> 等標籤
    paragraphs = re.findall(r"<p(?:\s[^>]*)?>([\s\S]*?)</p>", cleaned, flags=re.IGNORECASE)
    good_lines = []
    total_len = 0

    for p in paragraphs:
        text = clean_html_text(p)
        if len(text) < 22:
            continue
        low = text.lower()
        if any(h in low for h in BOILERPLATE_HINTS):
            continue
        good_lines.append(text)
        total_len += len(text)
        if total_len >= max_chars:
            break

    return " ".join(good_lines)[:max_chars].strip()


def decode_html_bytes(raw, declared_encoding):
    """依 HTTP 標頭 → <meta charset> → UTF-8 → Big5 的順序解碼，避免亂碼。"""
    enc = (declared_encoding or "").lower()
    if enc and enc != "iso-8859-1":
        try:
            return raw.decode(enc, errors="replace")
        except LookupError:
            pass
    m = re.search(rb'charset=["\']?\s*([A-Za-z0-9_\-]+)', raw[:4096], flags=re.IGNORECASE)
    if m:
        try:
            return raw.decode(m.group(1).decode("ascii"), errors="replace")
        except LookupError:
            pass
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("big5", errors="replace")


def extract_jsonld_body(raw_html, max_chars=MAX_EXCERPT_CHARS):
    """部分網站的內文不在 <p> 裡（前端渲染），但結構化資料（JSON-LD）的 articleBody 有全文。"""
    m = re.search(r'"articleBody"\s*:\s*"((?:[^"\\]|\\.){80,})"', raw_html)
    if not m:
        return ""
    try:
        body = json.loads('"' + m.group(1) + '"')
    except Exception:
        return ""
    return clean_html_text(body)[:max_chars].strip()


PAGE_TIMES = {}  # {網址: news_time.page_time 的結果}，抓內文時順便記下


def fetch_page_excerpt(url):
    """回傳 (文字, 種類, 狀態)。種類 page＝抓到網頁內文；og＝只拿到網頁的摘要欄位；空字串＝失敗。"""
    if not url or "news.google.com" in url:
        return "", "", "no_url"
    try:
        # stream=True：只讀前 MAX_PAGE_BYTES，不必把整個大網頁下載完；timeout=(連線逾時, 讀取逾時)
        with requests.get(url, headers=BROWSER_HEADERS, timeout=(4, 6),
                          allow_redirects=True, stream=True) as resp:
            if resp.status_code != 200:
                return "", "", f"http_{resp.status_code}"
            raw_bytes = resp.raw.read(MAX_PAGE_BYTES, decode_content=True) or b""
            declared = resp.encoding
        raw_html = decode_html_bytes(raw_bytes, declared)
        PAGE_TIMES[url] = news_time.page_time(raw_html)
        excerpt = extract_article_excerpt(raw_html, MAX_EXCERPT_CHARS)
        if len(excerpt) >= 80:
            return excerpt, "page", "ok"
        body = extract_jsonld_body(raw_html, MAX_EXCERPT_CHARS)
        if len(body) >= 80:
            return body, "page", "ok"
        # 若 <p> 抓不到（部分 CSR 網頁），退回抓 og:description（這只是摘要，不算內文）
        og_m = re.search(
            r'<meta[^>]+(?:property|name)=["\'](?:og:description|description)["\'][^>]+content=["\']([^"\']+)["\']',
            raw_html,
            flags=re.IGNORECASE
        )
        if og_m:
            text = clean_html_text(og_m.group(1))[:300]
            if text:
                return text, "og", "og_only"
        return "", "", "no_text"
    except requests.exceptions.Timeout:
        return "", "", "timeout"
    except Exception:
        return "", "", "error"


def enrich_cross_camp_excerpts(articles):
    """
    依四大立場群組均衡挑選具直連網址的報導抓取內文摘錄（每群組最多 3 篇、總計最多 12 篇），
    確保 AI 看得到真實數字、法條與完整引述，而非只憑標題推測。
    每筆摘錄會標 kind：page＝網頁內文；og／snippet＝只有摘要或導言（不算內文）。
    """
    buckets = {
        "公媒／通訊社與商業綜合": [],
        "泛藍傾向": [],
        "泛綠傾向": [],
        "泛白／第三勢力": [],
    }
    for idx, a in enumerate(articles):
        direct = a.get("direct_url", "")
        if not direct or "news.google.com" in direct:
            continue
        camp = classify_camp_bucket(a["source"], a.get("bias_tag", ""))
        friendly_rank = 0 if any(d in direct.lower() for d in SCRAPER_FRIENDLY_DOMAINS) else 1
        buckets[camp].append((friendly_rank, idx, a))

    # 每陣營依「友善網域優先、原排序」挑出前幾家不重複媒體作為候選
    plan = {}
    for camp, candidates in buckets.items():
        candidates.sort(key=lambda x: (x[0], x[1]))
        seen, picked = set(), []
        for _, _, art in candidates:
            if art["source"] in seen:
                continue
            seen.add(art["source"])
            picked.append(art)
            if len(picked) >= MAX_CANDIDATES_PER_CAMP:
                break
        plan[camp] = picked

    # 並行抓取所有候選網址
    unique_urls = list(dict.fromkeys(art["direct_url"] for arts in plan.values() for art in arts))
    results = {}
    if unique_urls:
        with ThreadPoolExecutor(max_workers=min(FETCH_WORKERS, len(unique_urls))) as executor:
            for url, res in zip(unique_urls, executor.map(fetch_page_excerpt, unique_urls)):
                results[url] = res

    # 記錄每個網址的結果，之後才知道全文比例卡在哪（被擋、逾時、還是抓不到段落）
    fail_counter = Counter()
    for url, (_, kind, status) in results.items():
        domain = urllib.parse.urlparse(url).netloc
        print(f"  內文抓取 {domain}：{status}")
        if kind != "page":
            fail_counter[status] += 1

    # Bing 給的時間常差 14 小時：用網頁時間校正，分不出來的標「未知時間」（要在組摘錄之前做）
    before = {id(a): a["time_str"] for a in articles}
    try:
        FETCH_STATS["bing_time"] = news_time.correct(articles, PAGE_TIMES, time.time(), title_key)
    except Exception as e:  # noqa: BLE001  校正出錯不影響本期報告
        FETCH_STATS["bing_time"] = {"error": str(e)[:120] or type(e).__name__}
    print(f"Bing 時間校正：{json.dumps(FETCH_STATS['bing_time'], ensure_ascii=False)}")
    for a in articles:
        if a.get("time_from") == "bing":
            print(f"  {before[id(a)]} → {a['time_str']}｜{a['source']}｜{a['title'][:30]}")

    # 每陣營最多 MAX_FULLTEXT_PER_CAMP 篇、總計最多 MAX_FULLTEXT_TOTAL 篇；先挑真的抓到內文的，名額沒滿才用摘要補
    excerpts = []
    used_sources = set()
    for camp, arts in plan.items():
        picked_in_camp = 0
        for want_page in (True, False):
            for art in arts:
                if len(excerpts) >= MAX_FULLTEXT_TOTAL or picked_in_camp >= MAX_FULLTEXT_PER_CAMP:
                    break
                if art["source"] in used_sources:
                    continue
                text, kind, _ = results.get(art["direct_url"], ("", "", "no_url"))
                if want_page != (kind == "page"):
                    continue
                if kind != "page" and not text and art.get("snippet"):
                    text, kind = art["snippet"], "snippet"
                if len(text) >= 60:
                    excerpts.append({
                        "camp": camp,
                        "source": art["source"],
                        "time_str": art["time_str"],
                        "title": art["title"].split(" - ")[0].strip(),
                        "excerpt": text,
                        "kind": kind
                    })
                    used_sources.add(art["source"])
                    picked_in_camp += 1

    page_count = sum(1 for e in excerpts if e["kind"] == "page")
    FETCH_STATS["tried"] = len(unique_urls)
    FETCH_STATS["page"] = page_count
    FETCH_STATS["summary_only"] = len(excerpts) - page_count
    if fail_counter:
        FETCH_STATS["fail"] = dict(fail_counter)
    print(f"成功取得跨陣營代表性內文摘錄：{len(excerpts)} 篇（網頁內文 {page_count} 篇、只有摘要 {len(excerpts) - page_count} 篇；"
          f"嘗試 {len(unique_urls)} 個網址）")
    return excerpts


class GeminiError(RuntimeError):
    """可重試的 Gemini 錯誤（限流、暫時故障、空白回應）。"""


def call_gemini(prompt, model=ANALYSIS_MODEL, thinking_budget=0, max_output_tokens=None, json_mode=False,
                timeout=300, attempts=GEMINI_MAX_ATTEMPTS):
    """呼叫 Gemini：金鑰放在 x-goog-api-key 標頭（官方寫法）；限流或暫時錯誤時退避重試。"""
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    headers = {"x-goog-api-key": API_KEY, "Content-Type": "application/json"}
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.2,
            "thinkingConfig": {"thinkingBudget": thinking_budget}
        }
    }
    if max_output_tokens:
        payload["generationConfig"]["maxOutputTokens"] = max_output_tokens
    if json_mode:
        payload["generationConfig"]["responseMimeType"] = "application/json"

    last_err = None
    for attempt in range(attempts):
        try:
            resp = SESSION.post(url, json=payload, headers=headers, timeout=timeout)
            if resp.status_code in (429, 500, 502, 503, 504):
                raise GeminiError(f"Gemini 暫時無法服務（HTTP {resp.status_code}）：{resp.text[:200]}")
            if resp.status_code != 200:
                # 400／403 等設定錯誤，重試也不會好，直接中止
                raise ValueError(f"Gemini 請求失敗（HTTP {resp.status_code}）：{resp.text[:300]}")

            data = resp.json()
            candidates = data.get("candidates") or []
            if not candidates:
                block = (data.get("promptFeedback") or {}).get("blockReason", "未知")
                raise GeminiError(f"Gemini 未回傳內容（blockReason={block}）")
            parts = (candidates[0].get("content") or {}).get("parts") or []
            # 開啟思考模式時自動過濾 thought 內部草稿，僅回傳正式報告本文
            output_texts = [p.get("text", "") for p in parts if not p.get("thought") and p.get("text")]
            text = "\n".join(output_texts).strip()
            if not text:
                reason = candidates[0].get("finishReason", "未知")
                raise GeminiError(f"Gemini 回傳空白內容（finishReason={reason}）")
            return text
        except (requests.exceptions.RequestException, GeminiError) as e:
            last_err = e
            if attempt < attempts - 1:
                wait = GEMINI_BACKOFF_SECONDS[min(attempt, len(GEMINI_BACKOFF_SECONDS) - 1)]
                print(f"Gemini 第 {attempt + 1} 次呼叫失敗，{wait} 秒後重試…（{e}）")
                time.sleep(wait)
    raise last_err


def report_summary(report_md, limit=160):
    """事實摘要的前段（官網單期頁的 meta description、封存目錄用）。抓不到就回空字串。"""
    # 新格式「【多方對照事實摘要】：」；11 月的舊格式是「【中立客觀事實摘要】：」或標題下第一段
    m = re.search(r"【(?:多方對照|中立客觀)?事實摘要】\**\s*[：:]\s*\**\s*(.+)", report_md or "") or \
        re.search(r"###\s*🎯[^\n]*\n+([^\n#【|*][^\n]*)", report_md or "")
    if not m:
        return ""
    text = re.sub(r"\*\*|`", "", m.group(1))
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit]


def write_archive(history, archive_dir=ARCHIVE_DIR):
    """把 history 裡每一期寫成永久封存檔，並更新封存目錄。
    - archive/YYYYMM/<id>.json：整期資料（和 news_history.json 的一筆相同）。內容沒變就不重寫，git 不會多出差異。
    - archive/index.json：所有期數的目錄（新到舊），每筆 id、日期、時段、議題、摘要、報導篇數。
    舊期數只要寫過一次就一直留著；還在最新 30 期裡的，每次執行都用清理過的版本更新（例如欄位名稱修正）。
    回傳 (新增, 更新) 的期數。"""
    index_path = os.path.join(archive_dir, "index.json")
    index = {}
    if os.path.exists(index_path):
        with open(index_path, encoding="utf-8") as f:
            index = {e["id"]: e for e in json.load(f) if isinstance(e, dict) and e.get("id")}
    added = updated = 0
    for e in history:
        eid = str(e.get("id", ""))
        if not re.fullmatch(r"\d{8}_\d{4}", eid):
            continue
        path = os.path.join(archive_dir, eid[:6], f"{eid}.json")
        data = json.dumps(e, ensure_ascii=False, indent=1) + "\n"
        old = None
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                old = f.read()
        if old != data:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path + ".tmp", "w", encoding="utf-8") as f:
                f.write(data)
            os.replace(path + ".tmp", path)
            added += old is None
            updated += old is not None
        index[eid] = {
            "id": eid,
            "date_str": e.get("date_str", ""),
            "period": e.get("period", ""),
            "topic": e.get("topic", ""),
            "summary": report_summary(e.get("report", "")),
            "article_count": e.get("article_count") or len(e.get("sources") or []),
        }
    rows = sorted(index.values(), key=lambda r: r["id"], reverse=True)
    os.makedirs(archive_dir, exist_ok=True)
    with open(index_path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(index_path + ".tmp", index_path)
    return added, updated


def load_history():
    if not os.path.exists(DATA_FILE):
        return []
    # 解析失敗時直接報錯中止：舊版會回傳空清單，接著用 1 期新資料覆蓋掉既有 30 期紀錄
    with open(DATA_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data if isinstance(data, list) else []


def clean_topic(raw_topic):
    """清掉引號、括號與 Markdown 符號，只保留前 2 個詞。"""
    text = re.sub(r"[\"'「」『』【】*#`]", "", raw_topic or "")
    return " ".join(text.split()[:2])


# 20261206：12/5 晚報出現「第二句同時…」「第二句亦…」，舊規則只認「第二句補充／指出…」所以漏掉；
# 改成第 2 段（盲點）句首的「第一句／第二句／第三句」一律拿掉。第 3 段引號裡的「第二句歌詞」這類正常用法不受影響。
LEAK_RE = re.compile(r"(^|[。：:！？\n]\**\s*)第[一二三]句(?:具體)?(?:指出|補充|說明)?[：:，,、]?")
# AI 偶爾把欄位名稱寫錯（12/2、12/4 晚報「風總評」「風総評」；12/4 晚報「真正消息源頭]」；12/6 午報「消息源頭判定」），改回標準寫法
MISSING_PUZZLE_LABEL = "**🧩 各陣營都沒講的「缺失拼圖」（事實基準線）**"
LABEL_FIXES = [
    (re.compile(r"\*\*🧭\s*風[向]?[總総总]評\*\*"), "**🧭 風向總評**"),
    (re.compile(r"\*\*🔗\s*(?:真正)?消息源頭(?:判定)?\s*[\]］】]?\*\*"), "**🔗 真正消息源頭判定**"),
    # 20261209：「缺失拼圖」標籤被插字或改字，官網第 3 段原樣顯示會看到。實例：
    #   12/3 晚報「設施拼圖」、12/4 午報「環節（缺失拼圖）」、12/7 晚報「專屬「缺失拼圖」」、
    #   12/7 午報「礦世智能「缺失拼圖」」、12/8 早報「黃國昌藍白合「缺失拼圖」」、12/9 晚報「篩選與缺失拼圖」
    # 只改粗體標籤本身（**…** 之內），後面的冒號和內容不動；標準寫法改了還是自己，清幾次結果都一樣。
    (re.compile(r"\*\*(?:🧩\s*)?各陣營都沒講的[^*\n]{0,16}?拼圖[」）)]?(?:[（(]事實基準線[）)])?\*\*"), MISSING_PUZZLE_LABEL),
]


def fix_leaks_and_labels(text):
    """第 2 段句首的「第一句／第二句」拿掉；已知的欄位名稱變體改回標準寫法。"""
    m = re.search(r"###\s*2\.(.*?)(?=\n###\s*\d\.|\Z)", text, re.S)
    if m:
        s2 = LEAK_RE.sub(lambda mm: mm.group(1), m.group(1))
        text = text[:m.start(1)] + s2 + text[m.end(1):]
    for pat, rp in LABEL_FIXES:
        text = pat.sub(rp, text)
    return text


BLIND_WRAP_RE = re.compile(r"^(\s*[-*]\s*\**只看泛[藍綠][^：:\n]*?[：:]\**\s*)（(.+)）\s*$", re.M)


def unwrap_blindspot_parens(text):
    """盲點整段被包在全形括號裡（照抄提示詞的「（寫…，附出處）」格式，12/14 試跑發生過）：拿掉最外層括號。
    只在最外層括號真的包住整段時才拿（中間括號不會先歸零）。"""
    def repl(m):
        inner, depth = m.group(2), 0
        for ch in inner:
            depth += (ch == "（") - (ch == "）")
            if depth < 0:
                return m.group(0)
        return m.group(1) + inner if depth == 0 else m.group(0)
    return BLIND_WRAP_RE.sub(repl, text)


def sanitize_report(text):
    """清除 AI 暴衝輸出的連續空白（曾單期塞入 200 萬個空白，官網資料膨脹到 11MB），並去除行尾空白。"""
    text = re.sub(r"[ \t　]{8,}", " ", text or "")
    text = "\n".join(line.rstrip() for line in text.split("\n"))
    text = re.sub(r"\n{4,}", "\n\n\n", text)
    # AI 偶爾照抄提示詞裡的「第一句具體指出」「第二句補充」寫作指示（12/2 晚報發生過），這裡拿掉
    text = re.sub(r"第[一二三]句(?=具體|指出|補充|說明|[：:])(?:具體)?(?:指出|補充|說明)?[：:，,]?", "", text)
    text = fix_leaks_and_labels(text)
    text = unwrap_blindspot_parens(text)
    return text.strip()


# 與官網 app.py 解析評分用同一個規則，確保存進去的報告官網一定讀得到分數
SCORE_PATTERN = r"可靠度評分(?:\s*[\(（][^\)）]*[\)）])?[\*\s]*[：:]\s*\*?(\d{1,3})\s*分"


def validate_report(report_md):
    """回傳問題描述；空字串代表通過。避免把空白或被截斷的報告寫進官網。"""
    text = (report_md or "").strip()
    if len(text) < 600:
        return f"長度僅 {len(text)} 字"
    for n in ("1", "2", "3"):
        if not re.search(rf"###\s*{n}\.", text):
            return f"缺少第 {n} 段（### {n}.）"
    if not re.search(SCORE_PATTERN, text):
        return "缺少消息可靠度評分"
    return ""


def _report_section(report_md, num):
    m = re.search(rf"###\s*{num}\.(.*?)(?=\n###\s*\d\.|\Z)", report_md or "", re.S)
    return m.group(1) if m else ""


def find_missing_markers(report_md):
    """
    回傳報告缺少（或被 AI 改字）的必要欄位。官網、Threads 圖卡、英文版都靠這些欄位名稱抽內容，規則與 threads_post.py 相同。
    實例：12/3 晚報把「缺失拼圖」寫成「設施拼圖」，Threads 那一期沒發、官網也少一張卡；
    另有 4 期漏寫【多方對照事實摘要】這個欄位名稱。缺了就附上原因請 AI 重寫一次。
    """
    text = report_md or ""
    sec2, sec3 = _report_section(text, 2), _report_section(text, 3)

    def has(pattern, where):
        m = re.search(pattern, where)
        return bool(m and len(m.group(1).strip()) >= 15)

    missing = []
    if not has(r"【多方對照事實摘要】\**\s*[：:]\s*\**\s*(.+)", text):
        missing.append("【多方對照事實摘要】")
    if not has(r"只看泛藍[^：:\n]*?[：:]\**\s*(.+)", sec2):
        missing.append("只看泛藍／泛白媒體的受眾盲點")
    if not has(r"只看泛綠[^：:\n]*?[：:]\**\s*(.+)", sec2):
        missing.append("只看泛綠媒體的受眾盲點")
    if not has(r"缺失拼圖[^：:\n]*?[：:]\**\s*(.+)", sec3):
        missing.append("各陣營都沒講的「缺失拼圖」（事實基準線）")
    return missing


# ==========================================
# 一致性檢查：同一句引述的發言者前後要一致
# （12/3 午報的「殺人誅心」一處寫綠委說的、兩處寫藍委說的）
# ==========================================
QUOTE_RE = re.compile(r"「([^「」\n]{4,40})」")
CLAUSE_BREAK_RE = re.compile(r"[，。；！？｜|\n（(]")
CAMP_SPEAKER_TOKENS = {
    "綠": ("綠委", "民進黨立委", "民進黨籍立委", "綠營立委"),
    "藍": ("藍委", "國民黨立委", "國民黨籍立委", "藍營立委"),
    "白": ("白委", "民眾黨立委", "民眾黨籍立委", "白營立委"),
}


def find_quote_conflicts(report_md):
    """程式內建比對（不花 AI 費用）：同一句引述在報告不同位置，被寫成不同陣營的立委說的。"""
    report_md = report_md or ""
    seen = {}
    for m in QUOTE_RE.finditer(report_md):
        quote = m.group(1).strip()
        window = report_md[max(0, m.start() - 60): m.start()]
        clause = CLAUSE_BREAK_RE.split(window)[-1]  # 引號前面、同一個子句裡的文字
        camps = {camp for camp, tokens in CAMP_SPEAKER_TOKENS.items() if any(t in clause for t in tokens)}
        if len(camps) == 1:
            seen.setdefault(quote, set()).update(camps)
    conflicts = []
    for quote, camps in seen.items():
        if len(camps) >= 2:
            who = "、".join(f"{c}委" for c in sorted(camps))
            conflicts.append({
                "quote": quote,
                "problem": f"同一句引述在報告中分別被寫成{who}說的",
                "source_says": "",
                "by": "rule",
            })
    return conflicts


# ==========================================
# 20261206 新增的程式比對（不花 AI 費用），結果和引述問題一起送回重寫
# - 職稱：12/5 早報同一篇裡李慧芝三處寫「行政院發言人」、一處寫「行政院秘書長」（行政院官網：秘書長是張惇涵）
# - 媒體陣營：12/5 早報「泛綠媒體如《自由時報》與《公視新聞》」、12/4 午報「泛藍媒體（如中時新聞網、東森新聞）」，
#   公視、東森在媒體光譜都是公媒／商業綜合，和同一篇的表格矛盾
# ==========================================
TITLE_WORDS = ["副秘書長", "秘書長", "發言人", "副院長", "院長", "副主席", "主席", "書記長", "幹事長", "總召", "召委",
               "副部長", "部長", "政務次長", "次長", "副主委", "主委", "副市長", "市長", "副縣長", "縣長", "議長",
               "副總統", "總統"]
TITLE_NAME_RE = re.compile(
    "(" + "|".join(TITLE_WORDS) + r")([\u4e00-\u9fff]{2,3}?)"
    r"(?=[說表指強批回稱認提質坦呼重透則曾也已並將在與和、，。；「『：:（(）)\s]|$)"
)


def find_title_conflicts(report_md):
    """同一個人名前面出現兩種以上的職稱，就列為可疑。"""
    seen = {}
    for m in TITLE_NAME_RE.finditer(report_md or ""):
        seen.setdefault(m.group(2), {}).setdefault(m.group(1), 0)
        seen[m.group(2)][m.group(1)] += 1
    issues = []
    for name, titles in seen.items():
        if len(titles) >= 2:
            listed = "、".join(f"{t}（{n} 處）" for t, n in titles.items())
            issues.append({
                "quote": name,
                "problem": f"同一人「{name}」在報告中被寫成不同職稱：{listed}",
                "source_says": "",
                "by": "rule",
                "kind": "title",
            })
    return issues


CAMP_WORD = {"藍": "blue", "綠": "green", "白": "white"}
CAMP_CLAIM_RE = re.compile(
    r"泛(藍|綠|白)(?:[與和及、／/]泛?(藍|綠|白))?(?:傾向)?(?:媒體|陣營媒體|陣營|報導)?[（(]?(?:如|例如|包括)[《〈（(]?([^）)。；\n]{2,40})"
)
CAMP_NAME_CUT_RE = re.compile(r"[）)]|則|多|聚焦|強調|大篇幅|將|引述|報導|均|皆|都|主打|著重|側重|偏重|著墨|公媒|中立|通訊社|商業")


def find_camp_label_mismatches(report_md):
    """文中寫「泛綠媒體如○○」，但○○在媒體光譜不是泛綠，就列為可疑。光譜沒有的媒體不判斷。"""
    issues, seen = [], set()
    for m in CAMP_CLAIM_RE.finditer(report_md or ""):
        claimed = {CAMP_WORD[m.group(1)]} | ({CAMP_WORD[m.group(2)]} if m.group(2) else set())
        rest = CAMP_NAME_CUT_RE.split(m.group(3))[0]
        while rest:
            hit = None
            for key in MEDIA_KEYS_LONGEST_FIRST:
                i = rest.find(key)
                if i >= 0 and (hit is None or i < hit[0]):
                    hit = (i, key)
            if not hit:
                break
            key = hit[1]
            rest = rest[hit[0] + len(key):]
            camp = MEDIA_RULES["media"][key]["camp"]
            if camp in claimed or (key, camp) in seen:
                continue
            seen.add((key, camp))
            claimed_text = "與".join(CAMP_LABELS[c] for c in sorted(claimed))
            issues.append({
                "quote": key,
                "problem": f"報告把「{key}」寫成{claimed_text}媒體，但媒體光譜（第 1 段表格同一套分類）是「{CAMP_LABELS[camp]}」",
                "source_says": "",
                "by": "rule",
                "kind": "camp",
            })
    return issues


NON_BIG5_WHITELIST = set("崐")  # 傅崐萁的「崐」不在 Big5，但是正確的人名用字


def find_non_traditional_chars(text):
    """列出不在 Big5 的漢字（例：12/4 晚報的日文漢字「総」），只寫進 Summary 提醒，不改內容。"""
    out = []
    for ch in sorted(set(re.findall(r"[\u4e00-\u9fff\u3400-\u4dbf]", text or ""))):
        if ch in NON_BIG5_WHITELIST:
            continue
        try:
            ch.encode("big5")
        except UnicodeEncodeError:
            out.append(ch)
    return out


# 20261206：12/6 早報出現「單一來源風險控管（30/25分）」，四項加總 70 也等於總分，所以舊檢查沒抓到。
# 分項寫法和官網 app.py 解析分項的規則一致（例：「具名來源（25/25分）」）
SUBSCORE_NAMES = ("具名來源", "跨陣營共識", "具體數據與文本", "單一來源風險控管")
SUBSCORE_RE = re.compile(r"(具名來源|跨陣營共識|具體數據與文本|單一來源風險控管)\s*[\(（]\s*(\d{1,3})\s*[/／]\s*25\s*分?\s*[\)）]")


def parse_scores(report_md):
    """回傳 (總分或 None, {分項名稱: 分數})；同一分項只取第一次出現。"""
    m = re.search(SCORE_PATTERN, report_md or "")
    total = int(m.group(1)) if m else None
    subs = {}
    for mm in SUBSCORE_RE.finditer(report_md or ""):
        subs.setdefault(mm.group(1), int(mm.group(2)))
    return total, subs


# ==========================================
# 20261214 新增（《中文報告全面稽核20261214v1》第四節第 1、2 項）
# 112 期稽核：A 類最多的是職稱、黨籍、說話的人寫錯；盲點每期平均 2.1 個被挑出問題（該陣營其實有報）。
# - 人物現任職務表 roles_zh.json＋英文版對照表 glossary_en.json 的黨籍 → 放進提示詞，並用程式檢查
# - 當事人表態的 🟦🟩⬜ 和黨籍不合 → 程式直接改正（12/13 午報江和樹、12/14 晚報黃國昌被標成藍營）
# - 「職位＋別人的名字」（例：民眾黨主席柯文哲）→ 退回重寫
# - 盲點的出處括號寫了同陣營媒體（例：12/10 早報藍營盲點引中時）→ 退回重寫
# ==========================================
ROLES_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "roles_zh.json")
GLOSSARY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "glossary_en.json")
PARTY_EMOJI = {"KMT": "🟦", "DPP": "🟩", "TPP": "⬜"}
PARTY_ZH = {"KMT": "國民黨", "DPP": "民進黨", "TPP": "民眾黨"}


def _load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError) as e:
        print(f"⚠️ 讀不到 {os.path.basename(path)}（{e}），這項檢查略過")
        return default


ROLES = _load_json(ROLES_FILE, {"positions": [], "former": []})
PEOPLE_PARTY = {p["zh"]: p.get("party", "") for p in _load_json(GLOSSARY_FILE, {"people": []}).get("people", [])
                if p.get("zh") and p.get("party") in PARTY_EMOJI}


def active_positions(today=None):
    """過了 review_by 的職位不檢查（可能已經換人），由 Summary 提醒更新 roles_zh.json。回傳 (有效, 過期)。"""
    today = today or datetime.now(TW_TZ).strftime("%Y-%m-%d")
    act, stale = [], []
    for p in ROLES.get("positions", []):
        (act if str(p.get("review_by", "9999")) >= today else stale).append(p)
    return act, stale


def roles_context(text, today=None):
    """資料（標題、導言、摘錄）裡出現的人物 → 提示詞用的「職務；黨籍（表態符號）」清單，最多 40 人。"""
    text = text or ""
    act, _ = active_positions(today)
    role = {p["holder"]: f"現任{p['position']}" for p in act}
    role.update({f["name"]: f["now"] for f in ROLES.get("former", [])})
    names = [n for n in list(role) + list(PEOPLE_PARTY) if n in text]
    out, seen = [], set()
    for n in names:
        if n in seen:
            continue
        seen.add(n)
        parts = [role[n]] if n in role else []
        if n in PEOPLE_PARTY:
            party = PEOPLE_PARTY[n]
            parts.append(f"{PARTY_ZH[party]}（當事人表態用 {PARTY_EMOJI[party]}）")
        out.append(f"- {n}：{'；'.join(parts)}")
    return "\n".join(out[:40]) if out else "（本期資料沒有對照表裡的人物）"


STANCE_LINE_RE = re.compile(r"^(\s*[-*]\s*)(🟦|🟩|⬜|🏛️|🏛)(\s*)([^：:\n]{1,40})([：:])", re.M)


def fix_party_emoji(report_md):
    """當事人表態那一段：人名在對照表、黨籍確定，標示和黨籍不合就改正。🏛️（機關）不動。回傳 (新報告, 改了幾處, 說明)。"""
    text = report_md or ""
    m = re.search(r"【當事人表態對照】[\s\S]*?(?=\n---|\n###|\Z)", text)
    if not m:
        return text, 0, []
    block = m.group(0)
    notes = []

    def repl(mm):
        emoji, who = mm.group(2), mm.group(4)
        if emoji.startswith("🏛"):
            return mm.group(0)
        hits = [n for n in PEOPLE_PARTY if n in who]
        if len(hits) != 1:  # 一行寫了兩個人、或對照表沒有這個人：不判斷
            return mm.group(0)
        want = PARTY_EMOJI[PEOPLE_PARTY[hits[0]]]
        if emoji == want:
            return mm.group(0)
        notes.append(f"{hits[0]} {emoji}→{want}")
        return f"{mm.group(1)}{want}{mm.group(3)}{who}{mm.group(5)}"

    new_block = STANCE_LINE_RE.sub(repl, block)
    return text[:m.start()] + new_block + text[m.end():], len(notes), notes


def find_role_problems(report_md, today=None):
    """「現任職位＋別人的名字」或「已卸任者＋現任職稱」就列為問題（程式確定，不必問 AI）。"""
    text = report_md or ""
    act, _ = active_positions(today)
    issues, seen = [], set()
    for p in act:
        for pos in [p["position"]] + list(p.get("aliases", [])):
            for mm in re.finditer(r"(?<!前)(?<!副)(?<!代理)(?<!時任)(?<!曾任)(?<!卸任)" + re.escape(pos) + r"([一-鿿]{2,3})", text):
                name = mm.group(1)
                cand = [n for n in PEOPLE_PARTY if name.startswith(n) or n.startswith(name)]
                if not cand or any(c == p["holder"] or p["holder"].startswith(c) for c in cand):
                    continue
                key = (pos, cand[0])
                if key in seen:
                    continue
                seen.add(key)
                issues.append({"quote": f"{pos}{cand[0]}", "by": "rule", "kind": "role", "source_says": p["holder"],
                               "problem": f"報告寫「{pos}{cand[0]}」，但現任{p['position']}是{p['holder']}（roles_zh.json，{p.get('source', '')}）"})
    for f in ROLES.get("former", []):
        titles = sorted(f.get("wrong_titles", []), key=len, reverse=True)  # 長的先比，「前民眾黨主席」不會被「黨主席」誤判
        for mm in re.finditer(re.escape(f["name"]), text):
            before = text[max(0, mm.start() - 12):mm.start()]
            t = next((t for t in titles if before.endswith(t)), None)
            if not t or before[:-len(t)].endswith(FORMER_OK_PREFIX):
                continue
            key = (t, f["name"])
            if key in seen or any(k[1] == f["name"] and k[0].endswith(t) for k in seen):
                continue
            seen.add(key)
            issues.append({"quote": f"{t}{f['name']}", "by": "rule", "kind": "role", "source_says": f["now"],
                           "problem": f"報告寫「{t}{f['name']}」，但{f['name']}是{f['now']}"})
    return issues


FORMER_OK_PREFIX = ("前", "前任", "創", "榮譽", "代理", "時任", "曾任", "卸任")


CITE_RE = re.compile(r"見([^（）()。\n]{2,60}?)(?:等)?報導")
BLUE_BLIND_RE = re.compile(r"只看泛藍[^：:\n]*?[：:]\**\s*(.+)")
GREEN_BLIND_RE = re.compile(r"只看泛綠[^：:\n]*?[：:]\**\s*(.+)")


# 報告出處括號常用的簡稱（光譜表只有全名）
SHORT_OUTLETS = {"中時": "中時新聞網", "三立": "三立新聞網", "民視": "民視新聞網", "中天": "中天新聞",
                 "聯合": "聯合報", "自由": "自由時報", "公視": "公視新聞網", "壹蘋": "壹蘋新聞網", "匯流": "匯流新聞網"}
_CITE_KEYS = sorted([k for k in list(MEDIA_RULES["media"]) + list(SHORT_OUTLETS)
                     if SHORT_OUTLETS.get(k, k) in MEDIA_RULES["media"]], key=len, reverse=True)


def _media_in(name_text):
    """一段媒體名稱文字 → [(媒體名稱, 陣營)]，同一位置長名稱優先。"""
    out, rest = [], name_text
    while rest:
        hit = None
        for key in _CITE_KEYS:
            i = rest.find(key)
            if i >= 0 and (hit is None or i < hit[0]):
                hit = (i, key)
        if not hit:
            break
        out.append((hit[1], MEDIA_RULES["media"][SHORT_OUTLETS.get(hit[1], hit[1])]["camp"]))
        rest = rest[hit[0] + len(hit[1]):]
    return out


def fix_former_titles(report_md, issues):
    """重寫後仍把卸任者寫成現任職稱（例：民眾黨主席柯文哲）：在職稱前加「前」。只處理 roles_zh.json former 的人。"""
    text = report_md or ""
    formers = {f["name"] for f in ROLES.get("former", [])}
    for it in issues:
        q = it.get("quote", "")
        if it.get("kind") == "role" and any(q.endswith(n) for n in formers):
            text = re.sub(r"(?<!前)(?<!創黨)" + re.escape(q), "前" + q, text)
    return text


def find_blindspot_citation_problems(report_md):
    """盲點的出處括號應該是「其他陣營有報這件事」的媒體。藍白盲點引泛藍／泛白媒體、綠營盲點引泛綠媒體，
    等於拿同陣營有報的證據說同陣營漏掉，列為問題。"""
    sec2 = _report_section(report_md, 2)
    issues = []
    for label, rx, own in (("只看泛藍／泛白媒體的受眾盲點", BLUE_BLIND_RE, {"blue", "white"}),
                           ("只看泛綠媒體的受眾盲點", GREEN_BLIND_RE, {"green"})):
        m = rx.search(sec2)
        if not m:
            continue
        bad = []
        for c in CITE_RE.finditer(m.group(1)):
            for key, camp in _media_in(c.group(1)):
                if camp in own and key not in bad:
                    bad.append(key)
        if bad:
            issues.append({"quote": label, "by": "rule", "kind": "blindspot", "source_says": "",
                           "problem": f"的出處寫了{'、'.join(bad)}，這些是同陣營媒體；同陣營媒體有報，就不能說這個陣營的受眾看不到"})
    return issues


def find_score_problems(report_md):
    """每個分項不能超過 25 分，四項加總要等於總分。四項沒寫齊時不判斷（格式由其他檢查負責）。"""
    total, subs = parse_scores(report_md)
    if total is None or len(subs) < len(SUBSCORE_NAMES):
        return []
    problems = []
    over = [f"{n} {v}/25" for n, v in subs.items() if v > 25]
    if over:
        problems.append("分項超過滿分 25 分：" + "、".join(over))
    s = sum(subs.values())
    if s != total:
        problems.append(f"四項加總 {s} 分，和總分 {total} 分不同")
    if not problems:
        return []
    return [{"quote": "消息可靠度評分", "problem": "；".join(problems), "source_says": "", "by": "rule", "kind": "score"}]


def fix_scores(report_md):
    """最後手段：重寫後評分仍有誤，把超過 25 的分項改成 25，總分改成四項加總。"""
    total, subs = parse_scores(report_md)
    if total is None or len(subs) < len(SUBSCORE_NAMES):
        return report_md
    capped = {n: min(v, 25) for n, v in subs.items()}
    done = set()

    def rep_sub(mm):
        name = mm.group(1)
        if name in done:
            return mm.group(0)
        done.add(name)
        return mm.group(0)[:mm.start(2) - mm.start(0)] + str(capped[name]) + mm.group(0)[mm.end(2) - mm.start(0):]

    text = SUBSCORE_RE.sub(rep_sub, report_md)
    m = re.search(SCORE_PATTERN, text)
    if m:
        text = text[:m.start(1)] + str(sum(capped.values())) + text[m.end(1):]
    return text


# 20261206：第 1 段表格「本次上榜媒體」欄改由程式依媒體光譜填入（交接單 v2 第 3 項，採做法 A）。
# 舊版讓 AI 依當篇用詞調整陣營，12/6 早報把壹蘋放進泛綠列、12/6 晚報把三立放進公媒列，
# 和官網光譜條、LINE 機器人、英文版（都照 media_spectrum.json 算）不一致。
CAMP_KEY_BY_LABEL = {v: k for k, v in CAMP_LABELS.items()}


def camp_key_of(source_name):
    """媒體名稱 → blue／green／white／neutral。"""
    return CAMP_KEY_BY_LABEL.get(classify_camp_bucket(source_name), "neutral")


CAMP_ROW_HINTS = (
    ("blue", ("泛藍",)),
    ("green", ("泛綠",)),
    ("white", ("泛白", "第三勢力")),
    ("neutral", ("公媒", "通訊社", "商業綜合", "中立")),
)
NO_MEDIA_TEXT = "（本期無）"


def camp_groups(articles):
    """依媒體光譜分組：{camp: [媒體名稱, ...]}，同一家媒體只列一次（別名合併），篇數多的排前面。"""
    counts = {k: Counter() for k in CAMP_LABELS}
    raw_names = {}
    first_seen = {}
    for i, a in enumerate(articles):
        raw = (a.get("source") or "").strip() or "未知媒體"
        camp = CAMP_KEY_BY_LABEL.get(classify_camp_bucket(raw), "neutral")
        key = canonical_outlet(raw) or raw
        counts[camp][key] += 1
        raw_names.setdefault((camp, key), Counter())[raw] += 1
        first_seen.setdefault((camp, key), i)

    def display(camp, key):
        # 顯示報導上實際的媒體名稱（例：光譜代表名稱「東森」→「東森新聞」）；別名（news.nextapple）不顯示
        names = raw_names[(camp, key)]
        good = [n for n, _ in names.most_common() if key in n]
        return good[0] if good else key

    return {
        camp: [display(camp, k) for k in sorted(c, key=lambda k: (-c[k], first_seen[(camp, k)]))]
        for camp, c in counts.items()
    }


def camp_groups_text(groups):
    return "\n".join(
        f"- {CAMP_LABELS[camp]}：{'、'.join(groups[camp]) or NO_MEDIA_TEXT}"
        for camp in ("blue", "green", "white", "neutral")
    )


def _row_camps(cell):
    t = re.sub(r"[*\s]", "", cell or "")
    return [camp for camp, hints in CAMP_ROW_HINTS if any(h in t for h in hints)]


GROUP_LEAK_RE = re.compile(r"^\s*(?:[-*]\s*)?\**\s*(?:泛藍傾向|泛綠傾向|泛白／第三勢力|公媒／通訊社與商業綜合)\s*\**\s*[：:]")


def strip_group_leak(report_md):
    """拿掉 AI 照抄在第 1 段表格前面的分組清單（12/6 試跑發生過）。只看表格前面的行。回傳 (新報告, 拿掉幾行)。"""
    m = re.search(r"###\s*1\.(.*?)(?=\n###\s*\d\.|\Z)", report_md or "", re.S)
    if not m:
        return report_md, 0
    out, removed, in_table_or_after = [], 0, False
    for line in m.group(1).split("\n"):
        if line.lstrip().startswith("|"):
            in_table_or_after = True
        if not in_table_or_after and GROUP_LEAK_RE.match(line):
            removed += 1
            continue
        out.append(line)
    if not removed:
        return report_md, 0
    s1 = re.sub(r"\n{3,}", "\n\n", "\n".join(out))
    return report_md[:m.start(1)] + s1 + report_md[m.end(1):], removed


def fill_table_media(report_md, groups):
    """把第 1 段表格每一列的【本次上榜媒體】換成程式分組。表頭第 2 欄不是「上榜媒體」時不動。回傳 (新報告, 改了幾列)。"""
    m = re.search(r"###\s*1\.(.*?)(?=\n###\s*\d\.|\Z)", report_md or "", re.S)
    if not m:
        return report_md, 0
    lines = m.group(1).split("\n")
    header_ok, changed = None, 0
    for i, line in enumerate(lines):
        if not line.lstrip().startswith("|"):
            if header_ok is not None:
                break  # 表格結束
            continue
        cells = line.split("|")
        if len(cells) < 4:
            continue
        if header_ok is None:
            header_ok = "上榜" in cells[2] or "媒體" in cells[2]
            if not header_ok:
                return report_md, 0
            continue
        if re.fullmatch(r"\s*:?-{3,}:?\s*", cells[1]):
            continue  # 分隔列
        camps = _row_camps(cells[1])
        if not camps:
            continue
        names = [n for c in camps for n in groups.get(c, [])]
        old = cells[2]
        lead = old[: len(old) - len(old.lstrip())]
        trail = old[len(old.rstrip()):]
        new = lead + ("、".join(names) or NO_MEDIA_TEXT) + trail
        if new != old:
            cells[2] = new
            lines[i] = "|".join(cells)
            changed += 1
    if not changed:
        return report_md, 0
    s1 = "\n".join(lines)
    return report_md[:m.start(1)] + s1 + report_md[m.end(1):], changed


def parse_json_loose(text):
    t = (text or "").strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    try:
        return json.loads(t)
    except Exception:
        m = re.search(r"\{[\s\S]*\}", t)
        if not m:
            raise
        return json.loads(m.group(0))


def check_consistency_ai(report_md, timeline_text, excerpts_text, suspects):
    """多一次便宜的 AI 呼叫，檢查引述與發言者是否一致。回傳 (問題清單, 是否完成)；呼叫或解析失敗時不擋報告。"""
    suspects_text = "\n".join(f"- 「{s['quote']}」：{s['problem']}" for s in suspects) or "（無）"
    prompt = f"""你是報告校對員。下面是一份台灣政治新聞分析報告，以及產生這份報告所依據的資料。
請只檢查「引述與發言者」以及「人物職稱」是否一致，不要評論其他內容，也不要改寫報告。

只找這三種問題：
A. 同一句引述或同一個說法，在報告的不同地方被歸給不同的人或不同陣營（例如一處寫綠委說、另一處寫藍委說）。
B. 報告寫的發言者，和資料中的標題或內文明顯矛盾（例如資料標題寫「綠委」，報告寫成「藍委」）。
C. 同一個人在報告不同地方被寫成不同職稱（例如一處寫「行政院發言人」、另一處寫「行政院秘書長」），或報告寫的職稱和資料明顯矛盾。

以下不算問題：措辭不同但發言者相同；不同的人各自說了類似的話，而且資料支持；資料沒有提到、無法判斷的情況；同一人同時具有兩種身分而資料也這樣寫（例如立委兼黨團總召）。

請輸出 JSON，格式如下，沒有問題就輸出 {{"issues":[]}}：
{{"issues":[{{"type":"A、B 或 C","quote":"A、B 類：報告中有問題的引述，逐字照抄引號內的文字；C 類：那個人的姓名","problem":"一句話說明哪裡矛盾","source_says":"資料顯示的發言者或職稱；資料無法確認就寫「無法確認」"}}]}}

【程式初步比對發現的可疑項目】
{suspects_text}

【報告】
{report_md}

【資料一：媒體標題清單】
{timeline_text}

【資料二：報導摘錄】
{excerpts_text}
"""
    try:
        raw = call_gemini(prompt, model=TOPIC_MODEL, thinking_budget=CHECK_THINKING_BUDGET,
                          max_output_tokens=CHECK_MAX_OUTPUT_TOKENS, json_mode=True)
        data = parse_json_loose(raw)
        issues = []
        for it in (data.get("issues") or [])[:5]:
            if not isinstance(it, dict):
                continue
            problem = str(it.get("problem") or "").strip()
            if not problem:
                continue
            issues.append({
                "quote": str(it.get("quote") or "").strip().strip("「」")[:40],
                "problem": problem[:120],
                "source_says": str(it.get("source_says") or "").strip()[:60],
                "by": "ai",
                "kind": "title" if str(it.get("type") or "").strip().upper().startswith("C") else "quote",
            })
        return issues, True
    except Exception as e:
        print(f"⚠️ 一致性 AI 檢查未完成（{e}），改用程式內建比對結果")
        return [], False


def blindspot_plain_names():
    """盲點對照時不算數的詞：人名、職稱、政黨和機關名。"""
    names = set(PEOPLE_PARTY) | set(PARTY_ZH.values()) | {"行政院", "立法院", "總統府", "主席", "小內閣", "內閣", "局長", "部長", "院長", "立委", "議員", "市長", "縣長", "發言人"}
    for p in ROLES.get("positions", []):
        names |= {p["position"], p["holder"], *p.get("aliases", [])}
    return names | {f["name"] for f in ROLES.get("former", [])}


def find_blindspot_seen_problems(report_md, camp_texts, topic=""):
    """20261226：盲點說某陣營的受眾看不到，但該陣營自己的標題、導言或摘錄就有寫。檢查出錯不擋報告。"""
    try:
        found = blindspot.find_seen(_report_section(report_md, 2), camp_texts or {}, topic, blindspot_plain_names())
    except Exception as e:  # noqa: BLE001
        print(f"⚠️ 盲點對照未完成：{e}")
        return []
    return [{"quote": f["label"], "by": "rule", "kind": "blindspot_seen",
             "source_says": f"[{f['source']}] {f['text']}",
             "problem": f"寫「{f['sentence'][:60]}」，但同陣營的{f['source']}有報「{'、'.join(f['shared'])}」"} for f in found]


def run_consistency(report_md, timeline_text, excerpts_text, camp_texts=None, topic=""):
    """回傳 (問題清單, AI 檢查是否完成)。程式內建比對一定會跑；AI 檢查可關閉，失敗也不擋報告。"""
    suspects = find_quote_conflicts(report_md) + find_title_conflicts(report_md)
    camp_issues = find_camp_label_mismatches(report_md)  # 依媒體光譜判斷，結果確定，不必再問 AI
    camp_issues += find_score_problems(report_md)          # 評分分項超過 25 或加總不符，也是程式就能確定
    camp_issues += find_role_problems(report_md)           # 20261214：現任職位寫成別人、卸任者寫成現任
    camp_issues += find_blindspot_citation_problems(report_md)  # 20261214：盲點引同陣營媒體當證據
    camp_issues += find_blindspot_seen_problems(report_md, camp_texts, topic)  # 20261226：同陣營其實有報
    if not CONSISTENCY_CHECK_AI or not API_KEY:
        return suspects + camp_issues, False
    ai_issues, ok = check_consistency_ai(report_md, timeline_text, excerpts_text, suspects)
    if not ok:
        return suspects + camp_issues, False
    ai_quotes = {it["quote"] for it in ai_issues if it["quote"]}
    return ai_issues + [s for s in suspects if s["quote"] not in ai_quotes] + camp_issues, True


def build_feedback(missing, issues):
    lines = ["", "", "【上一版草稿被退回的原因——請重寫整份報告並修正以下問題，其餘格式要求完全不變】"]
    for mk in missing:
        lines.append(f"- 找不到規定的欄位「{mk}」（漏寫、內容太短，或欄位名稱被改字）：請逐字使用上方格式中的欄位名稱，並把內容寫完整。")
    for it in issues:
        kind = it.get("kind", "quote")
        says = it.get("source_says") or ""
        says_text = f"資料顯示：{says}。" if says and says != "無法確認" else ""
        if kind == "title":
            lines.append(
                f"- 職稱前後不一致：{it['problem']}。{says_text}"
                "請以資料一、資料二的寫法為準，全篇統一用同一個職稱；資料沒寫職稱就只寫姓名，不要自行加上職稱。"
            )
            continue
        if kind == "score":
            lines.append(
                f"- 消息可靠度評分有誤：{it['problem']}。四個分項每項最高 25 分，請依給分說明重新評分，"
                "總分必須等於四項加總。"
            )
            continue
        if kind == "role":
            lines.append(
                f"- 職稱寫錯：{it['problem']}。請照上方【人物現任職務與黨籍】和資料一、資料二的寫法；"
                "已卸任的人要寫「前○○」，不要寫成現任。"
            )
            continue
        if kind == "blindspot_seen":
            lines.append(
                f"- 盲點不成立：「{it['quote']}」{it['problem']}（{says}）。請刪掉這一點，改寫該陣營報導真的都沒提到的事實；"
                "找不到就寫「本期兩邊報導重點相近，未見明顯資訊落差。」"
            )
            continue
        if kind == "blindspot":
            lines.append(
                f"- 盲點寫錯：「{it['quote']}」{it['problem']}。盲點只能寫該陣營報導（資料一的標題與導言、資料二的摘錄）都沒提到的內容，"
                "出處括號要寫「其他陣營」有報導這件事的媒體；不能確定時改寫成「本次收集到的○○報導較少提到」，"
                "找不到真正的落差就寫「本期兩邊報導重點相近，未見明顯資訊落差。」"
            )
            continue
        if kind == "camp":
            lines.append(
                f"- 媒體陣營寫錯：{it['problem']}。文中提到某家媒體屬於哪個陣營時，要和「預設背景光譜」及第 1 段表格一致；"
                "公媒、通訊社或商業綜合媒體請寫「公媒」或「中立媒體」，不要歸進藍、綠、白。"
            )
            continue
        q = f"「{it['quote']}」" if it.get("quote") else "某句引述"
        lines.append(
            f"- 引述{q}的發言者有問題：{it['problem']}。{says_text}"
            "請回到資料一、資料二確認是誰說的，全篇寫法要一致；"
            "資料無法確認發言者屬於哪個陣營時，改用不指明陣營的寫法（例如「有立委」），或刪除這句引述。"
        )
    return "\n".join(lines)


REMOVED_NOTE = "（此處引述因發言者前後不一致已移除）"


def remove_quote_sentences(report_md, quotes):
    """最後手段：重寫後仍前後不一致時，把含有問題引述的句子拿掉。回傳 (新報告, 拿掉的句數)。"""
    quotes = [q for q in quotes if q and len(q) >= 2]
    if not quotes:
        return report_md, 0
    removed = 0

    def strip_text(text):
        nonlocal removed
        kept = []
        for part in re.split(r"(?<=。)", text):
            if part and any(q in part for q in quotes):
                removed += 1
            else:
                kept.append(part)
        return "".join(kept).strip()

    out = []
    for line in report_md.split("\n"):
        if not any(q in line for q in quotes):
            out.append(line)
        elif line.lstrip().startswith("|"):
            cells = []
            for cell in line.split("|"):
                if any(q in cell for q in quotes):
                    cells.append(strip_text(cell) or REMOVED_NOTE)
                else:
                    cells.append(cell)
            out.append("|".join(cells))
        else:
            m = re.match(r"^(\s*(?:[-*]\s+)?(?:\*\*[^*\n]+\*\*\s*[：:]\s*)?)(.*)$", line)
            head, body = m.group(1), m.group(2)
            out.append(head + (strip_text(body) or REMOVED_NOTE))
    return "\n".join(out), removed


def generate_report(analysis_prompt, timeline_text, excerpts_text, camp_texts=None, topic=""):
    """
    產生報告並檢查。回傳 (報告, 一致性紀錄)。
    - 格式不完整（太短、缺段落、缺評分）：重新產生，連續兩次不完整就中止、保留上一期（與舊版相同）。
    - 缺必要欄位名稱或引述前後不一致：附上問題請 AI 重寫一次；
      重寫後同一句引述仍不一致，就把那句拿掉並留紀錄。
    主分析最多呼叫 3 次（舊版 2 次）。
    """
    valid = None  # 格式完整的版本：(報告, 缺少欄位, 一致性問題, AI 檢查是否完成)
    first_issue_quotes = set()
    hard_fails, calls, feedback, problem = 0, 0, "", ""
    rewritten = False

    while calls < 3:
        calls += 1
        try:
            raw_report = call_gemini(
                analysis_prompt + feedback,
                model=ANALYSIS_MODEL,
                thinking_budget=ANALYSIS_THINKING_BUDGET,
                max_output_tokens=ANALYSIS_MAX_OUTPUT_TOKENS
            )
        except Exception as e:  # noqa: BLE001
            if valid is None:
                raise
            # 重寫時 Gemini 失敗：第一版格式完整，照樣採用，不可以整期缺刊
            print(f"⚠️ 重寫時呼叫失敗（{e}），改用前一版")
            rewritten = False
            break
        report_md = sanitize_report(raw_report)
        if len(raw_report) - len(report_md) > 2000:
            print(f"⚠️ 偵測到 AI 輸出暴衝空白，已清除 {len(raw_report) - len(report_md):,} 個字元")
        problem = validate_report(report_md)
        if problem:
            hard_fails += 1
            if valid is not None:
                print(f"重寫版格式不完整（{problem}），改用前一版")
                break
            if hard_fails >= 2:
                raise RuntimeError(f"報告連續兩次格式不完整（{problem}），本次不更新 news_history.json，保留上一期內容")
            print(f"報告格式檢查未通過（{problem}），重新產生一次…")
            feedback = ""
            continue

        missing = find_missing_markers(report_md)
        issues, ai_done = run_consistency(report_md, timeline_text, excerpts_text, camp_texts, topic)
        cand = (report_md, missing, issues, ai_done)
        if not missing and not issues:
            valid = cand
            break
        for it in issues:
            print(f"⚠️ 一致性問題：「{it['quote']}」{it['problem']}")
        if missing:
            print(f"⚠️ 缺少必要欄位名稱：{'、'.join(missing)}")
        if valid is not None:
            # 這已經是重寫版，仍有問題：留問題比較少的那一版
            def score(c):
                # 盲點對照的問題算得很輕：不可以為了它丟掉已改正引述或職稱的重寫版
                return len(c[1]) * 10 + sum(0.1 if it.get("kind") == "blindspot_seen" else 1 for it in c[2])
            valid = cand if score(cand) <= score(valid) else valid
            break
        valid = cand
        first_issue_quotes = {it["quote"] for it in issues if it["quote"] and it.get("kind", "quote") == "quote"}
        feedback = build_feedback(missing, issues)
        rewritten = True
        print("附上問題，請 AI 重寫一次…")

    report_md, missing, issues, ai_done = valid
    info = {"status": "ok", "ai_checked": ai_done}
    # 盲點對照只留在自己的欄位：flagged 會讓英文版登「誰說了什麼可能不一致」的警語、LINE 每週精選跳過這一期
    blindspot_left = [it["problem"][:140] for it in issues if it.get("kind") == "blindspot_seen"]
    if blindspot_left:
        print(f"⚠️ 仍有 {len(blindspot_left)} 點盲點和同陣營的報導矛盾，只留紀錄")
        info["blindspot_left"] = blindspot_left[:3]
        issues = [it for it in issues if it.get("kind") != "blindspot_seen"]
    if any(it.get("kind") == "score" for it in issues):
        # 最後手段：評分仍有誤，把超過 25 的分項改成 25、總分改成四項加總
        fixed = fix_scores(report_md)
        if fixed != report_md and not find_score_problems(fixed) and not validate_report(fixed):
            print("重寫後評分仍有誤，已把分項上限改回 25 分、總分改成四項加總")
            report_md = fixed
            issues = [it for it in issues if it.get("kind") != "score"]
            info["score_fixed"] = True
    if any(it.get("kind") == "role" for it in issues):
        fixed = fix_former_titles(report_md, issues)
        if fixed != report_md and not validate_report(fixed):
            left = {it["quote"] for it in find_role_problems(fixed)}
            print("重寫後仍把卸任者寫成現任職稱，已在職稱前加「前」")
            report_md = fixed
            issues = [it for it in issues if it.get("kind") != "role" or it["quote"] in left]
            info["former_title_fixed"] = True
    # 當事人表態的 🟦🟩⬜ 照黨籍改正（程式確定，不必重寫）
    report_md, n_emoji, emoji_notes = fix_party_emoji(report_md)
    if n_emoji:
        print(f"當事人表態有 {n_emoji} 處陣營符號和黨籍不合，已改正：{'、'.join(emoji_notes)}")
        info["party_emoji_fixed"] = emoji_notes
    if rewritten:
        info["status"] = "rewritten" if not issues and not missing else "flagged"
    elif issues or missing:
        info["status"] = "flagged"

    if issues:
        # 只拿掉「重寫前後都有問題」或程式比對確定前後矛盾的引述，避免 AI 檢查一次誤判就刪句子
        persistent = [
            it["quote"] for it in issues
            if it.get("kind", "quote") == "quote"
            and it["quote"] and it["quote"] in report_md and (it["by"] == "rule" or it["quote"] in first_issue_quotes)
        ]
        trimmed, removed = remove_quote_sentences(report_md, persistent) if rewritten else (report_md, 0)
        if removed and not validate_report(trimmed) and not find_missing_markers(trimmed):
            report_md = trimmed
            info["status"] = "trimmed"
            info["removed"] = removed
            print(f"重寫後仍前後不一致，已拿掉 {removed} 句含問題引述的句子")
        info["issues"] = [f"「{it['quote']}」{it['problem']}"[:140] for it in issues[:3]]
    if missing:
        info["missing"] = missing
    return report_md, info


def enforce_evidence(report_md, articles, excerpts, trace=None):
    """拿掉找不到報導原文根據的句子（evidence.py）。"""
    return _enforce("原文根據檢查", report_md, lambda ask, check: evidence.enforce(
        report_md, articles, excerpts, ask, same_outlet, PEOPLE_PARTY, check, trace))


def enforce_cites(report_md, articles, excerpts, trace=None):
    """引的媒體沒寫那件事：改寫，仍對不上就拿掉（cite_check.py，20270102 使用者決定）。"""
    return _enforce("出處核對", report_md, lambda ask, check: cite_check.enforce(
        report_md, articles, excerpts, ask, same_outlet, camp_key_of, check, trace), CITE_TOTAL_SECONDS)


def _enforce(name, report_md, run, seconds=EVIDENCE_TOTAL_SECONDS):
    """回傳 (報告, 紀錄)；檢查失敗時報告照原樣，不讓整期缺刊。"""
    if not EVIDENCE_CHECK or not API_KEY:
        return report_md, {"mode": "off", "error": "已關閉或沒有金鑰"}

    deadline = time.monotonic() + seconds

    def ask(prompt):
        left = deadline - time.monotonic()
        if left < 20:
            raise TimeoutError("檢查時間用完")
        return call_gemini(prompt, model=ANALYSIS_MODEL, thinking_budget=EVIDENCE_THINKING_BUDGET,
                           max_output_tokens=EVIDENCE_MAX_OUTPUT_TOKENS, json_mode=True, timeout=min(120, left), attempts=1)

    def check(text):
        missing = find_missing_markers(text)
        return validate_report(text) or (f"缺少{'、'.join(missing)}" if missing and not find_missing_markers(report_md) else "")

    last = ""
    for _ in range(2):  # 回答格式壞掉或暫時連不上時再問一次，總時間有上限
        try:
            return run(ask, check)
        except Exception as e:  # noqa: BLE001
            last = str(e)[:120] or type(e).__name__
            print(f"⚠️ {name}未完成：{last}")
    return report_md, {"mode": "enforce", "error": last}


def write_summary(lines):
    """把重點寫到 GitHub Actions 的 Summary（本機執行時只印出來）。"""
    text = "\n".join(lines)
    print(text)
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(text + "\n")


def period_of(dt):
    return "早報" if dt.hour < 11 else ("午報" if dt.hour < 17 else "晚報")


# GitHub 的備用排程（schedule）有時會遲到好幾小時：2026-12-22 有一次在 03:58 才啟動，被當成早報，
# 07:45 的正式觸發因此略過，早報少了清晨的新聞；2026-12-20 也有一次 18:13 搶在 18:45 的晚報前面。
# 所以備用排程只在「該時段的正式觸發時間之後」才產報告；cron-job.org 和手動執行（workflow_dispatch）不受限。
BACKUP_WINDOWS = [((7, 45), (11, 0)), ((11, 45), (17, 0)), ((18, 45), (24, 0))]


def backup_schedule_ok(dt):
    """備用排程在台北時間 dt 啟動時，可不可以產報告。"""
    return any(start <= (dt.hour, dt.minute) < end for start, end in BACKUP_WINDOWS)


TOPIC_REPICK_NOTE = """
【重選】你上一次回傳「{first}」，但上方清單沒有任何一則標題同時包含這兩個關鍵字，這兩個詞很可能分屬兩件不同的事，或其中一個詞太籠統。
請重新選擇（規則 1～4 仍然適用）：兩個關鍵字必須屬於同一個新聞事件，而且清單中至少有一則標題同時包含這兩個詞；找不到這樣的兩個詞時，只回傳 1 個關鍵字。
"""


def select_topic(pool, recent_topics_str):
    """請 AI 選本期議題（1～2 個關鍵字），再做選題檢查：
    兩個關鍵字卻沒有任何一則標題同時包含 → 附上原因請 AI 重選一次；重選後還是一樣，只用第一個關鍵字。
    檢查結果記在 FETCH_STATS["topic_check"]（會存進 news_history.json 的 fetch_stats）。"""
    headlines_text = "\n".join([f"- [{a['source']}] {a['title']}" for a in pool])

    topic_prompt = f"""
以下是台灣過去 18 小時內的最新政治新聞標題清單（已排除入口轉載平台，均為原生媒體）：
{headlines_text}

我們在前幾期已經分析過以下議題：【{recent_topics_str}】

請依照以下規則選出本期要分析的單一新聞事件：
1. 優先挑選在清單中「有多家不同陣營媒體共同報導」、最具討論熱度的前 3 名政治事件。
2. 優先選擇第 1 名；但如果第 1 名與【{recent_topics_str}】是同一個新聞事件（即使字面用詞略有不同），請直接排除它，改選第 2 名或第 3 名的全新事件。
3. 唯一例外：如果舊議題發生了「重大結果翻轉」（例如：三讀通過、官員請辭、宣判出爐），才允許再次選擇。
4. 【關鍵字長度嚴格限制】：請只回傳 **1 到 2 個核心專有名詞**（以 1 個空白分隔，總字數 2～6 字），**絕對不要加上第 3 個細節動詞**（例如寫「軍公教 加薪」即可，不要寫「軍公教 加薪 入帳」；寫「財劃法 協商」即可，不要寫「財劃法 朝野協商 破局」），以免搜尋條件太嚴苛導致漏抓新聞。

請只回傳最終選定的關鍵字，不要加上任何標點符號或解釋文字。
"""
    hot_topic = ""
    for _ in range(2):
        raw_topic = call_gemini(topic_prompt, model=TOPIC_MODEL, thinking_budget=0,
                                max_output_tokens=TOPIC_MAX_OUTPUT_TOKENS)
        hot_topic = clean_topic(raw_topic)
        if hot_topic:
            break
        print(f"選題結果無法使用（{raw_topic[:40]!r}），重新選題一次…")
    if not hot_topic:
        raise RuntimeError("Gemini 連續兩次未回傳有效議題關鍵字，本次不更新 news_history.json")

    both = topic_cooccur_titles(hot_topic, pool)
    if both is None or both or not pool:
        if both is not None and pool:
            FETCH_STATS["topic_check"] = {"both": len(both)}
        return hot_topic

    first = hot_topic
    print(f"⚠️ 選題檢查：標題池 {len(pool)} 則裡，沒有一則同時含「{first}」兩個關鍵字，請 AI 重選一次…")
    check = {"first": first, "both": 0}
    try:
        raw = call_gemini(topic_prompt + TOPIC_REPICK_NOTE.format(first=first), model=TOPIC_MODEL,
                          thinking_budget=0, max_output_tokens=TOPIC_MAX_OUTPUT_TOKENS)
        repick = clean_topic(raw)
    except Exception as e:  # noqa: BLE001  重選失敗不影響本期：退回第一個關鍵字
        print(f"重選失敗（{e}），改用第一個關鍵字")
        repick = ""
        check["error"] = str(e)[:80]
    check["repick"] = repick
    repick_both = topic_cooccur_titles(repick, pool) if repick else []
    if repick and (repick_both is None or repick_both):
        hot_topic = repick
        check["result"] = "repick"
        if repick_both is not None:
            check["repick_both"] = len(repick_both)
    else:
        hot_topic = (repick or first).split()[0]
        check["result"] = "first_word"
    check["final"] = hot_topic
    FETCH_STATS["topic_check"] = check
    result_name = {"repick": "改用重選結果", "first_word": "重選後仍不在同一則標題，只用第一個關鍵字"}[check["result"]]
    write_summary([f"- 選題檢查：「{first}」沒有任何一則標題同時包含兩個詞 → 重選「{repick or '（失敗或空白）'}」→ {result_name}：「{hot_topic}」"])
    return hot_topic


def main():
    if not API_KEY:
        raise ValueError("找不到 GEMINI_API_KEY，請確認已在 GitHub Secrets 設定！")

    history = load_history()

    # 同一時段只產一份：cron-job.org 與 GitHub 排程都會觸發（曾每個時段各跑兩次、Gemini 費用加倍）
    started_tw = datetime.now(TW_TZ)
    current_period = period_of(started_tw)
    if os.environ.get("GITHUB_EVENT_NAME") == "schedule" and not backup_schedule_ok(started_tw):
        write_summary([f"⏭️ 備用排程在 {started_tw:%Y-%m-%d %H:%M} 才啟動，不在任何一期的時段內，本次略過，等正式觸發。"])
        return
    if history and not FORCE_RUN and not DRY_RUN:
        latest = history[0]
        if (str(latest.get("date_str", ""))[:10] == started_tw.strftime("%Y-%m-%d")
                and latest.get("period") == current_period):
            print(f"⏭️ {started_tw:%Y-%m-%d} {current_period}已有報告（{latest.get('date_str')}），本次略過以免重複。"
                  "如需重跑，請在 GitHub Actions 手動執行並勾選 force。")
            return

    recent_topics = [item["topic"] for item in history[:3]]
    recent_topics_str = "、".join(recent_topics) if recent_topics else "無"
    print(f"近期已分析過的議題：{recent_topics_str}")

    pool = fetch_rss(BROAD_QUERY, max_items=60)
    hot_topic = select_topic(pool, recent_topics_str)
    print(f"鎖定本時段分析議題：{hot_topic}")

    topic_articles = fetch_topic_articles(hot_topic, pool)
    def by_time(x):
        return x["timestamp"] if x["timestamp"] > 0 else 9999999999

    topic_articles.sort(key=by_time)

    # 跨陣營抓內文摘錄（讓 AI 看得到真實數據、法條與完整引述）
    fulltext_excerpts = enrich_cross_camp_excerpts(topic_articles)
    topic_articles.sort(key=by_time)  # 抓內文時校正過 Bing 的時間，要重排

    # 統計各陣營真實篇數，避免單邊聲量時 AI 硬湊偽均衡
    camp_counts = Counter(
        classify_camp_bucket(a["source"], a.get("bias_tag", ""))
        for a in topic_articles
    )
    camp_stats_str = (
        f"泛藍傾向 {camp_counts['泛藍傾向']} 篇｜"
        f"泛綠傾向 {camp_counts['泛綠傾向']} 篇｜"
        f"泛白／第三勢力 {camp_counts['泛白／第三勢力']} 篇｜"
        f"公媒／通訊社與商業綜合 {camp_counts['公媒／通訊社與商業綜合']} 篇"
    )
    groups = camp_groups(topic_articles)
    table_groups_str = camp_groups_text(groups)
    relevant_note = ""
    if len(topic_articles) < RELEVANCE_LOW_WARN:
        relevant_note = (
            f"\n⚠️【報導篇數提醒】：本時段和議題相關的原生報導只有 {len(topic_articles)} 篇，"
            "請依實際篇數下結論，不要寫成大規模報導或延燒。"
        )
    dominance_guardrail = ""
    if camp_counts["泛藍傾向"] < 2 or camp_counts["泛綠傾向"] < 2:
        dominance_guardrail = (
            "\n⚠️【單邊聲量特別警告】：目前有一方主要陣營媒體報導不到 2 篇，"
            "切勿為了表面平衡而憑空捏造對方立場或硬湊不存在的盲點；請在對應盲點中誠實註明「本時段屬單邊陣營推動熱度，另一方尚未大規模跟進」。"
        )

    timeline_lines = []
    for a in topic_articles:
        snip = f"｜導言：{a['snippet'][:110]}" if a.get("snippet") else ""
        timeline_lines.append(
            f"時間：{a['time_str']} | 媒體：{a['source']} 【{a['bias_tag']}】 | 標題：{a['title']}{snip}"
        )
    timeline_text = "\n".join(timeline_lines)

    # 只有 kind == "page" 才是真的抓到網頁內文；og／snippet 只是摘要或導言
    page_count = sum(1 for e in fulltext_excerpts if e.get("kind") == "page")
    if fulltext_excerpts:
        excerpts_text = "\n\n".join([
            f"[{e['camp']}] {e['source']}（{e['time_str']}）\n標題：{e['title']}\n"
            + (f"內文摘錄：{e['excerpt']}" if e.get("kind") == "page"
               else f"摘要（只有導言，不是內文）：{e['excerpt']}")
            for e in fulltext_excerpts
        ])
    else:
        excerpts_text = "（本時段未能取得額外內文，請嚴格依據上方清單標題與導言進行分析，切勿腦補未出現的數字或細節。）"

    # 20261214：盲點要有根據——把各陣營自己的標題列在一起，AI 寫「某陣營漏掉」前先對照
    # 20261226：每個陣營的標題全部列出（原本最多 15 則、每則 40 字），並用程式對照盲點
    camp_titles_text = blindspot.titles_by_camp(topic_articles, camp_key_of, CAMP_LABELS)
    camp_texts = blindspot.camp_texts(topic_articles, fulltext_excerpts, camp_key_of)
    roles_text = roles_context(timeline_text + "\n" + excerpts_text)

    if page_count > 0:
        headline_rule = (
            "- **📰 標題 vs. 內文落差抓包**：比對資料二中標示「內文摘錄」的報導與資料一標題，點出是否有「標題情緒激化或斷章取義，"
            "但內文原話其實相對平緩／附帶前提條件」的案例（若各家標題皆大致符合內文，請直接誠實註記「本期跨陣營標題大致符合內文原意，未見明顯標題黨扭曲」；"
            "只有摘要、沒有內文的報導不要拿來下這個結論）。"
        )
    else:
        headline_rule = (
            "- **📰 標題 vs. 內文落差抓包**：本期沒有取得任何報導內文，請直接寫「本期未取得報導內文，無法比對標題與內文是否有落差」，不要推測。"
        )

    analysis_prompt = f"""
你是一位專精台灣政治生態、公共政策與媒體識讀的資深查核分析師。
本時段鎖定分析的重大政治新聞議題為：【{hot_topic}】
本時段和議題相關的原生報導共 {len(topic_articles)} 篇，陣營分布：{camp_stats_str}{dominance_guardrail}{relevant_note}
【第 1 段表格分組（程式依預設背景光譜算好，只供填表用，不要另外列在報告裡）】
{table_groups_str}

【資料一：依發布時間由早到晚排序之原生媒體清單（已排除轉載入口）】
{timeline_text}

【資料二：跨陣營代表性報導摘錄（共 {len(fulltext_excerpts)} 篇，其中網頁內文 {page_count} 篇，其餘只有導言摘要）】
{excerpts_text}

【資料三：各陣營本期報導標題（寫盲點前先對照：某陣營自己的標題或摘錄已經提到的事，就不是它的盲點）】
{camp_titles_text}

【人物現任職務與黨籍（程式對照表，2026-12 查證；資料一、資料二寫法不同時以資料為準，資料沒寫職稱時才用這裡）】
{roles_text}

【日期換算】
{news_time.date_note(started_tw)}

【核心寫作鐵律（務必嚴格遵守，否則報告不合格）】
1. **零空話原則**：禁止寫出「藍媒強調在野監督、綠媒強調執政說明」這類套話。每一項盲點、框架對照都必須盡可能引用上述資料中的**具體數字、法條／預算名稱、人名原話或時間點**。
2. **禁止腦補原則**：所有數據與引述必須來自上方資料一或資料二；資料中未提及的細節不得自行編造。
3. **強制出處括號**：所有資訊落差與盲點句尾，一律附上實際有報導該資訊的媒體出處，例如 `（見中央社、自由時報報導）`，把主觀評論轉化為客觀可查證的「資訊覆蓋差」。
4. **拒絕貼標籤與偽均衡**：不預設任何媒體絕對中立，亦不各打五十大板。誰的標題煽動、誰平實引述數據、誰刻意省略關鍵前提，皆依實際文本客觀點出。
5. **引述與發言者前後一致**：同一句引述在全篇只能歸給同一位發言者或同一個陣營；資料無法確認發言者屬於哪個陣營時，寫「有立委」「有黨內人士」等不指明陣營的說法，不要自行推測。
6. **欄位名稱逐字保留**：下方格式中的粗體欄位名稱（例如【多方對照事實摘要】、「只看泛藍／泛白媒體的受眾盲點」、「🧭 風向總評」、「🔗 真正消息源頭判定」、各陣營都沒講的「缺失拼圖」）必須一字不改地寫出來，網站靠這些名稱顯示內容。
7. **媒體陣營與光譜一致**：全文任何地方提到某家媒體屬於哪個陣營（例如「泛綠媒體如…」），都必須和上方「預設背景光譜」以及第 1 段表格的分類一致；公媒、通訊社或商業綜合媒體（例如公視、中央社、東森、ETtoday）請寫「公媒」或「中立媒體」，不要歸進藍、綠、白。
8. **人物職稱前後一致**：同一人在全篇只能用同一個職稱，並以資料一、資料二的寫法為準；資料沒寫職稱就只寫姓名，或用上方【人物現任職務與黨籍】的職稱，不要自己推測。已卸任的人一律寫「前○○」（例：柯文哲是民眾黨創黨主席、前主席，現任民眾黨主席是黃國昌）。
9. **說話的人要寫對**：引述只能歸給資料中明確寫出的發言者；發言人代表機關說的話，要寫「總統府發言人○○表示」「行政院發言人○○說」，不要寫成總統或院長本人說的。資料看不出是誰說的，就寫「府方」「政院」「有立委」，不要猜。
10. **當事人陣營符號看黨籍，不看立場**：🟦＝國民黨、🟩＝民進黨、⬜＝民眾黨（含第三勢力政黨）、🏛️＝政府機關、無黨籍或民間團體。民眾黨的人即使和國民黨同一陣線，也標 ⬜；上方【人物現任職務與黨籍】有寫的人，照那裡的符號。
11. **盲點要有根據（第 2 段）**：
   - 寫每一點之前，先逐則看完資料三裡「該陣營」的全部標題；程式會拿你寫的盲點和這些文字比對，同陣營有報就退回重寫。
   - 只有在某陣營的報導（資料三的標題、資料一的導言、資料二的摘錄）**都沒提到**時，才能說它的受眾看不到；該陣營任何一家有提到，就換別的事實寫。
   - 出處括號要寫「其他陣營或公媒」有報導這件事的媒體，**不可以**拿同陣營媒體當出處（藍白盲點不引泛藍／泛白媒體，綠營盲點不引泛綠媒體）。
   - 我們只看得到標題、導言和少數摘錄，看不到全文：沒把握時寫「本次收集到的○○報導較少提到…」，不要寫成「完全沒報」。資料沒有寫出查證過程，就不要寫「公媒查證」「經查證」。
   - 找不到真正的落差，就直接寫「本期兩邊報導重點相近，未見明顯資訊落差。」，不要硬湊。
12. **找不到原句就不寫**：完成後會逐句核對，誰說了什麼、數字、出處，在資料一、資料二找不到原文的句子會被刪掉。
   - 當事人表態只列資料裡明確寫出「這個人說了什麼」的人，優先選資料二內文有原話的；意思和語氣照原文，不要寫得更絕對，也不要把不同場合的話接在一起。
   - 引號「」只能放資料裡逐字出現的字；自己濃縮的說法不要加引號。
   - 一句只寫一件事；出處只寫資料裡真的有寫這件事的媒體。

請嚴格依照以下標題與格式輸出繁體中文 Markdown 報告（不要在開頭加任何問候語）：

### 🎯 本時段焦點政治議題：{hot_topic}
**【多方對照事實摘要】**：抽離政黨情緒字眼，用 100～125 字精準還原已確認的核心事實、關鍵數字與真正爭點（請寫成單一段落，不要換行）。
**【議題主導陣營】**：請用「陣營名稱｜一句話原因（15字內）」格式填寫（例：🟦 藍營主導戰場｜以稅收超徵為由力拚法案三讀，或 ⚔️ 朝野攻防拉鋸｜雙方針對預算違憲與民生補貼交鋒）。
**【當事人表態對照】**（嚴格規則：只允許列出實際參與事件的政治人物、政黨、政府機關或民間團體；**嚴禁將任何新聞媒體名稱列入當事人**；實際明確表態者若只有 2 位就只列 2 行）：
- 🟦/🟩/⬜/🏛️ 實際當事人A姓名或機關名稱：用 35 字以內濃縮其最新具體主張或數據。
- 🟦/🟩/⬜/🏛️ 實際當事人B姓名或機關名稱：用 35 字以內濃縮其核心反駁或法理依據。
- 🟦/🟩/⬜/🏛️ 實際當事人C姓名或機關名稱（選填，無明確第3位請省略）：用 35 字以內濃縮其立場或關鍵表態。

---

### 1. 🧭 政黨風向與媒體立場光譜分析
報導分為 **泛藍傾向、泛綠傾向、泛白／第三勢力、公媒／通訊社與商業綜合** 四大類。分組已由程式依「預設背景光譜」算好（見上方「第 1 段表格分組」），表格【本次上榜媒體】欄請照抄那份分組，不要把媒體移到別的列，也不要把分組清單另外列在表格前面；某家媒體本篇的寫法和它平常的立場不同時，請在【主打敘事框架與具體引述】欄註明「（本篇偏○○）」。寫「（本期無）」的分類請省略那一列。
- 請建立一個 Markdown 比較表格，欄位包含：【立場分類】、【本次上榜媒體】、【主打敘事框架與具體引述】、【試圖引導受眾相信的結論】。
- **表格格式鐵律**：請用最精簡的 Markdown 表格寫法，每個儲存格前後只留 1 個半形空白，**嚴禁用空白補齊欄寬或對齊**，分隔列只寫 `|---|---|---|---|`。
- **🔍 同一事實，兩邊怎麼切？（敘事框架對照）**：從資料中挑出 1～2 個「同一個數字、法條或當事人原話」，並列呈現藍白媒體與綠營媒體分別怎麼剪輯與詮釋（附上媒體名稱）。
{headline_rule}
- **🧭 風向總評**：2～3 句總結目前是哪一方掌握議題設定權（Agenda Setting）與實質攻防焦點。

### 2. 🕳️ 同溫層盲點分析（Blindspot Analysis）
交叉比對不同陣營報導的「資訊覆蓋差」，揪出選擇性揭露的具體事實（**格式鐵律**：請務必嚴格保留以下兩個粗體子標題，每個盲點寫成 **同一行內 1～2 句具體事實，以句號「。」分隔**，每句都帶 `（見OO媒體報導）` 出處括號，不要另開次層換行清單；冒號後面括號裡是寫作說明，**請直接寫內容，不要照抄括號裡的說明**）。
- **只看泛藍／泛白媒體的受眾盲點**：（寫綠營或公媒有報、但藍白報導沒提到的執政方數據、法理依據或完整原話，附出處）
- **只看泛綠媒體的受眾盲點**：（寫藍白或公媒有報、但綠營報導沒提到的在野黨質疑、預算／程序細節或民間反彈依據，附出處）

### 3. 🕵️‍♂️ 源頭追蹤、缺失拼圖與可查證度檢核
- **🕒 傳播時間軸還原**：哪一家原生媒體在幾點幾分率先發布第一篇報導？隨後各陣營媒體如何接力擴散、改寫標題或發動反擊？日期和時間照資料一抄；標「未知時間」的報導不要寫時間，也不要說它率先或較晚報導。時間軸寫的是媒體發稿的時間，不要當成事情發生的時間。
- **🔗 真正消息源頭判定**：這波新聞的最原始起點為何？（如官方記者會／立院公開質詢／特定政治人物公開貼文／匿名「知情人士」放話等）
- **🧩 各陣營都沒講的「缺失拼圖」（事實基準線）**：指出藍綠雙方忙著口水攻防時，都刻意省略或沒講清楚的 1～2 個關鍵前提（例如現行法規原本怎麼規定、該筆金額佔總預算比例、後續仍須經過哪些法定程序，或單一消息來源尚未獲第三方證實）。
- **🛡️ 消息可靠度評分**：80分（請直接將此處的「80分」替換為下方四項加總後的 0～100 實際總分，例如「84分」，切勿在冒號前加上任何數字）
  - **具名來源（X/25分）**：說明核心說法是否來自具名機關、公開會議紀錄或本人表態，而非匿名放話。
  - **跨陣營共識（X/25分）**：說明核心事件本身是否獲至少兩大不同立場群組（或公媒）共同證實。
  - **具體數據與文本（X/25分）**：說明報導是否附有可核對的金額、法條、公文或完整原話脈絡。
  - **單一來源風險控管（X/25分）**：評估是否過度依賴單一媒體獨家爆料或未經證實的政黨推論。
  - **查證結論**：簡潔區分哪些屬於「已確認事實」，哪些屬於「政黨推論或待查證放話」。
"""

    report_md, consistency = generate_report(analysis_prompt, timeline_text, excerpts_text, camp_texts, hot_topic)
    # 表格【本次上榜媒體】欄以程式分組為準，確保和官網光譜條、LINE 機器人、英文版一致
    report_md, leak_removed = strip_group_leak(report_md)
    if leak_removed:
        print(f"拿掉 AI 照抄在表格前面的分組清單 {leak_removed} 行")
    report_md, table_rows_fixed = fill_table_media(report_md, groups)
    if table_rows_fixed:
        print(f"第 1 段表格有 {table_rows_fixed} 列的上榜媒體改成依媒體光譜分組")
    table_note = f"{table_rows_fixed} 列" + (f"；拿掉照抄的分組清單 {leak_removed} 行" if leak_removed else "")

    # 20261228：找不到報導原文根據的句子不寫（使用者決定）
    before_evidence, trace = report_md, [] if DRY_RUN else None
    report_md, evidence_info = enforce_evidence(report_md, topic_articles, fulltext_excerpts, trace)
    evidence_lines = evidence.summary_lines(evidence_info)
    if DRY_RUN:  # 試跑：印出每一句的原文根據，再故意改錯幾句，看抓不抓得到
        print("【原文根據明細】\n" + "\n".join(trace))
        wrong, planted = evidence.plant_errors(before_evidence, PEOPLE_PARTY)
        trace2 = []
        after_wrong, _ = enforce_evidence(wrong, topic_articles, fulltext_excerpts, trace2)
        kept_wrong = evidence.still_wrong(planted, after_wrong)
        evidence_lines.append(f"- 故意改錯測試：改錯 {len(planted)} 句，抓到 {len(planted) - len(kept_wrong)} 句"
                              + "".join(f"\n  - 沒抓到：{p[:100]}" for p in kept_wrong))
        print("【故意改錯明細】\n" + "\n".join(trace2))

    # 20270102：引的媒體沒寫那件事就重寫，仍對不上就刪掉（使用者決定，原本只記錄）
    before_cites, trace = report_md, [] if DRY_RUN else None
    report_md, cite_info = enforce_cites(report_md, topic_articles, fulltext_excerpts, trace)
    evidence_lines += cite_check.summary_lines(cite_info)
    if DRY_RUN:
        print("【出處核對明細】\n" + "\n".join(trace))
        wrong, planted = cite_check.plant_errors(before_cites, topic_articles, fulltext_excerpts, same_outlet)
        trace2 = []
        after_wrong, _ = enforce_cites(wrong, topic_articles, fulltext_excerpts, trace2)
        kept_wrong = [p for p in planted if p in after_wrong]
        evidence_lines.append(f"- 故意引錯媒體測試：改錯 {len(planted)} 句，抓到 {len(planted) - len(kept_wrong)} 句"
                              + "".join(f"\n  - 沒抓到：{p[:140]}" for p in kept_wrong))
        print("【故意引錯媒體明細】\n" + "\n".join(trace2))

    # 20261226：出處檢查（數字、職稱、「見○○報導」有沒有本期資料佐證）：上面擋過之後還剩下的，留紀錄
    try:
        grounding_info = grounding.check_grounding(report_md, topic_articles, fulltext_excerpts, same_outlet)
        grounding_line = grounding.summary_line(grounding_info)
    except Exception as e:  # noqa: BLE001  檢查本身出錯不影響本期報告
        print(f"⚠️ 出處檢查未完成：{e}")
        grounding_info = {"mode": "record", "error": str(e)[:120] or type(e).__name__}
        grounding_line = f"- 出處檢查（只記錄）：未完成（{grounding_info['error']}）"

    now_tw = datetime.now(TW_TZ)
    period = current_period  # 以開始執行的時段為準，與上方防重複檢查一致

    # 存入 JSON 前清除暫存欄位，維持 news_history.json 輕量高速
    compact_sources = [
        {
            "source": a["source"],
            "bias_tag": a["bias_tag"],
            "title": a["title"],
            "link": a.get("direct_url") or a["link"],
            "time_str": a["time_str"],
            "timestamp": a["timestamp"]
        }
        for a in topic_articles
    ]

    new_entry = {
        "id": now_tw.strftime("%Y%m%d_%H%M"),
        "date_str": now_tw.strftime("%Y-%m-%d %H:%M"),
        "period": period,
        "topic": hot_topic,
        "article_count": len(compact_sources),
        # 20261204 起 fulltext_count 只算「真的抓到網頁內文」的篇數（舊版把只有導言摘要的也算進去）
        "fulltext_count": page_count,
        "excerpt_count": len(fulltext_excerpts),
        "fetch_stats": dict(FETCH_STATS),
        "consistency": consistency,
        "grounding": grounding_info,
        "evidence": evidence_info,
        "cite_check": cite_info,
        "report": report_md,
        "sources": compact_sources
    }

    method_name = {"all_match": "全部含關鍵字", "kept_few": "不含關鍵字的只有 1～2 篇，直接保留",
                   "ai": "AI 判斷", "rule": "AI 未完成，改用關鍵字比對", "no_key": "關鍵字比對",
                   "rule_kept": "AI 未完成，含關鍵字的不到 3 篇，未篩", "no_key_kept": "含關鍵字的不到 3 篇，未篩"}
    relevance_line = (
        f"- 來源相關性：保留 {len(compact_sources)} 篇、篩掉 {FETCH_STATS.get('dropped', 0)} 篇無關報導"
        f"（{method_name.get(FETCH_STATS.get('relevance'), FETCH_STATS.get('relevance') or '—')}）"
        + (f"｜⚠️ 相關報導不到 {RELEVANCE_LOW_WARN} 篇" if len(compact_sources) < RELEVANCE_LOW_WARN else "")
        + ("｜⚠️ 相關報導不到 3 篇，改用綜合政治新聞池" if FETCH_STATS.get("fallback") == "pool" else "")
    )

    _, stale_roles = active_positions()
    roles_line = ("- ⚠️ roles_zh.json 有職位過了檢查日期、本期不檢查，請查證後更新："
                  + "、".join(f"{p['position']}（{p['review_by']}）" for p in stale_roles)) if stale_roles else ""

    if DRY_RUN:
        write_summary([
            f"### 🧪 試跑（不寫入 news_history.json）：{hot_topic}",
            f"- 報導 {len(compact_sources)} 篇；網頁內文 {page_count} 篇、只有摘要 {len(fulltext_excerpts) - page_count} 篇",
            relevance_line,
            f"- 抓取統計：{json.dumps(FETCH_STATS, ensure_ascii=False)}",
            f"- 一致性檢查：{json.dumps(consistency, ensure_ascii=False)}",
            *evidence_lines,
            grounding_line,
            f"- 表格上榜媒體依光譜改寫：{table_note}",
            roles_line,
            f"- 缺少的必要欄位：{'、'.join(find_missing_markers(report_md)) or '無'}",
            f"- 非繁體字（不在 Big5）：{'、'.join(find_non_traditional_chars(report_md)) or '無'}",
            "",
            "<details><summary>報告全文</summary>",
            "",
            report_md,
            "",
            "</details>",
        ])
        return

    # 順便清理舊紀錄中 AI 暴衝的空白（官網資料曾因此膨脹到 11MB，拖慢官網與 LINE 機器人）
    for old_entry in history:
        if isinstance(old_entry.get("report"), str):
            old_entry["report"] = sanitize_report(old_entry["report"])

    history.insert(0, new_entry)
    history = history[:30]

    # 先寫暫存檔再替換，避免中途失敗留下壞掉的 JSON（官網與 LINE 機器人都讀這個檔）
    tmp_path = DATA_FILE + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(history, f, ensure_ascii=False, indent=2)
    os.replace(tmp_path, DATA_FILE)
    print(f"✅ 已寫入 {DATA_FILE}（共 {len(history)} 期）")
    try:
        added, updated = write_archive(history)
        print(f"✅ 封存：新增 {added} 期、更新 {updated} 期（{ARCHIVE_DIR}/）")
    except Exception as e:  # noqa: BLE001  封存失敗不影響本期報告
        print(f"⚠️ 封存失敗：{e}")
        write_summary([f"- ⚠️ 封存失敗：{e}"])
    write_summary([
        f"### {now_tw:%Y-%m-%d} {period}：{hot_topic}",
        f"- 報導 {len(compact_sources)} 篇；網頁內文 {page_count} 篇、只有摘要 {len(fulltext_excerpts) - page_count} 篇",
        relevance_line,
        f"- 抓取統計：{json.dumps(FETCH_STATS, ensure_ascii=False)}",
        f"- 一致性檢查：{json.dumps(consistency, ensure_ascii=False)}",
        *evidence_lines,
        grounding_line,
        f"- 表格上榜媒體依光譜改寫：{table_note}",
        roles_line,
        f"- 非繁體字（不在 Big5）：{'、'.join(find_non_traditional_chars(report_md)) or '無'}",
    ])


# ==========================================
# 診斷模式（手動執行，不產生報告、不寫入 news_history.json）
#   python fetch_and_analyze.py --diagnose [議題]      只跑抓取，看全文比例卡在哪；不呼叫 AI
#   python fetch_and_analyze.py --check-entry <期別id>  對已存的某一期跑一致性檢查；有金鑰才會呼叫 AI
#   python fetch_and_analyze.py --dry-run               完整試跑一期（會呼叫 AI），但不寫入
# ==========================================
def diagnose_fetch(topic):
    history = load_history()
    topic = (topic or "").strip() or (history[0]["topic"] if history else "")
    if not topic:
        raise ValueError("請提供議題關鍵字，例如：--diagnose 普發2萬")
    pool = fetch_rss(BROAD_QUERY, max_items=60)
    articles = fetch_topic_articles(topic, pool)
    excerpts = enrich_cross_camp_excerpts(articles)
    camp_counts = Counter(classify_camp_bucket(a["source"]) for a in articles)
    unlisted = Counter(a["source"] for a in articles if not match_media_key(a["source"]))
    lines = [
        f"### 抓取診斷：{topic}",
        f"- 保留報導 {len(articles)} 篇；各分類：{json.dumps(dict(camp_counts), ensure_ascii=False)}",
        f"- 抓取統計：{json.dumps(FETCH_STATS, ensure_ascii=False)}",
        f"- 摘錄 {len(excerpts)} 篇：" + "、".join(f"{e['source']}（{e['kind']}，{len(e['excerpt'])} 字）" for e in excerpts),
        f"- 不在媒體光譜名單內的來源：{json.dumps(dict(unlisted.most_common(20)), ensure_ascii=False)}",
    ]
    write_summary(lines)


def diagnose_topic():
    """選題檢查試跑（不寫入）：抓目前的標題池、請 AI 選題（選題模型 1～2 次，不開思考），印出檢查結果。"""
    if not API_KEY:
        raise ValueError("找不到 GEMINI_API_KEY")
    history = load_history()
    recent = "、".join(item["topic"] for item in history[:3]) or "無"
    pool = fetch_rss(BROAD_QUERY, max_items=60)
    topic = select_topic(pool, recent)
    both = topic_cooccur_titles(topic, pool)
    lines = [
        "### 選題檢查試跑（不寫入）",
        f"- 標題池 {len(pool)} 則；近期議題：{recent}",
        f"- 選題結果：{topic}",
        f"- 檢查紀錄：{json.dumps(FETCH_STATS.get('topic_check', '單一關鍵字，不用檢查'), ensure_ascii=False)}",
    ]
    if both:
        lines += [f"  - 同時含兩個關鍵字：[{a.get('source', '')}] {a.get('title', '')[:60]}" for a in both[:5]]
    write_summary(lines)


def check_entry(entry_id):
    history = load_history()
    matches = [e for e in history if e.get("id") == entry_id]
    if not matches:
        raise ValueError(f"news_history.json 裡找不到 {entry_id}")
    entry = matches[0]
    timeline_text = "\n".join(
        f"時間：{a.get('time_str', '')} | 媒體：{a.get('source', '')} | 標題：{a.get('title', '')}"
        for a in entry.get("sources", [])
    )
    camp_texts = blindspot.camp_texts(entry.get("sources", []), [], camp_key_of)  # 封存只有標題
    issues, ai_done = run_consistency(entry.get("report", ""), timeline_text, "（未保存當期摘錄）",
                                      camp_texts, entry.get("topic", ""))
    lines = [f"### 一致性檢查：{entry_id} {entry.get('topic', '')}",
             f"- AI 檢查：{'已完成' if ai_done else '未執行（沒有金鑰或已關閉）'}",
             f"- 缺少的必要欄位：{'、'.join(find_missing_markers(entry.get('report', ''))) or '無'}"]
    if issues:
        kind_name = {"quote": "引述", "title": "職稱", "camp": "媒體陣營", "score": "評分", "role": "現任職務", "blindspot": "盲點出處",
                     "blindspot_seen": "盲點對照"}
        lines += [f"- ⚠️（{it['by']}／{kind_name.get(it.get('kind', 'quote'), '引述')}）「{it['quote']}」{it['problem']}｜資料顯示：{it.get('source_says') or '—'}" for it in issues]
    else:
        lines.append("- 沒有發現引述、職稱、現任職務、媒體陣營、盲點或評分的問題")
    _, emoji_notes = fix_party_emoji(entry.get("report", ""))[1:]
    lines.append(f"- 當事人表態陣營符號和黨籍不合：{'、'.join(emoji_notes) or '無'}")
    lines.append(f"- 非繁體字（不在 Big5）：{'、'.join(find_non_traditional_chars(entry.get('report', ''))) or '無'}")
    # 試算來源相關性（不改資料）：這一期如果用新的篩選規則，會篩掉哪些報導
    srcs = [dict(a) for a in entry.get("sources", [])]
    kept, rel = filter_relevant(srcs, entry.get("topic", ""))
    kept_ids = {id(a) for a in kept}
    dropped = [a for a in srcs if id(a) not in kept_ids]
    before = Counter(classify_camp_bucket(a.get("source", "")) for a in srcs)
    after = Counter(classify_camp_bucket(a.get("source", "")) for a in kept)
    lines.append(f"- 來源相關性試算（{rel['method']}，不改資料）：{len(srcs)} 篇 → 保留 {len(kept)} 篇、篩掉 {len(dropped)} 篇")
    lines.append(f"  - 陣營篇數 篩選前：{json.dumps(dict(before), ensure_ascii=False)}｜篩選後：{json.dumps(dict(after), ensure_ascii=False)}")
    lines += [f"  - 篩掉：[{a.get('source', '')}] {a.get('title', '')[:60]}" for a in dropped[:30]]
    # 出處核對試跑（不改資料）：重新抓當期有原始網址的報導內文，看這一期會擋下哪些句子
    for a in srcs:
        a.setdefault("direct_url", "" if "news.google.com" in a.get("link", "") else a.get("link", ""))
    trace = []
    _, cite_info = enforce_cites(entry.get("report", ""), srcs, enrich_cross_camp_excerpts(srcs), trace)
    lines += cite_check.summary_lines(cite_info)
    print("【出處核對明細】\n" + "\n".join(trace))
    write_summary(lines)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--diagnose":
        diagnose_fetch(" ".join(sys.argv[2:]))
    elif len(sys.argv) > 1 and sys.argv[1] == "--topic-check":
        diagnose_topic()
    elif len(sys.argv) > 2 and sys.argv[1] == "--check-entry":
        check_entry(sys.argv[2])
    elif len(sys.argv) > 1 and sys.argv[1] == "--dry-run":
        DRY_RUN = True
        main()
    else:
        main()
