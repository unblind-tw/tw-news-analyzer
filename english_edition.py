# -*- coding: utf-8 -*-
"""
政治解盲英文版（Unblind Taiwan）產出步驟 v5.5（20261215）

接在 fetch_and_analyze.py 後面執行：讀 news_history.json 最新一期的中文報告，
請 AI 改寫成英文簡報，存到 news_history_en.json。這一步只產檔、不發布。

開關：環境變數 ENGLISH_EDITION（GitHub Variables）
  off（或不設）：不產生
  preview：產生英文版、寫入 news_history_en.json，結果顯示在 Summary
  on：同 preview（之後接 Bluesky、電子報時才會不同）

手動用法：
  python english_edition.py                    依開關處理最新一期
  python english_edition.py --entry 20261203_1145 --dry-run
                                               指定某一期試產，不寫檔（診斷流程用）
  python english_edition.py --entry <id> --force   已有英文版也重新產生

v5（20261207，依 12/4–12/7 試跑品質報告）：
  - 人名：對照表有的人照抄；AI 列為「對照表沒有」但其實對照表有的，程式直接換成對照表寫法；
    擋中國大陸拼音（例：秦慧珠 Qin Huizhu）；對照表沒有的人或機構，正文第一次出現時由程式補上中文名，例：Lin Chia-hsing (林家興)
  - 背景說明改成完整句子，正文只能用短稱；「網路民調」說明只在中文真的提到網路民調時才給
  - glossary 的 checks：容易寫反、寫錯的說法（例：廢除非核家園公投不可寫成 anti-nuclear referendum）
  - 盲點三欄逐段對照中文原文
  - 產出後多一次「英文對照中文」的 AI 檢查（環境變數 ENGLISH_REVIEW=off 可關掉）；3 次都沒通過時，
    只剩 AI 檢查意見的那一版仍存檔但標為 review.status=flagged，網站不顯示
  - 標題每字大寫；可靠度分項超過滿分或加總不符時不顯示分項；原文連結同一家媒體只放一次

v5.2（20261209，依 12/8–12/9 再試跑抽查）：
  - 黨務機關歸屬：中文只寫某一黨的中常會、中執會、黨團時，英文寫成別黨就退回（12/9 早報把民進黨中常會寫成 KMT）
  - 外國人名：對照表沒有、中文也沒寫英文拼法的外國人，不准 AI 自己拼，改寫成身分（例 a Japanese scholar），
    程式在後面補中文名（12/9 午報把小笠原欣幸編成 Koike Koichi）
  - 標題：非開頭、非結尾的 and、to、for 等小字改回小寫（up 除外，常是片語動詞的一部分）
  - 產生提示詞與 AI 對照檢查：個人說法不可寫成整個政黨或多數人；不同對象的批評不可合併；提出者不可模糊；
    逐一核對黨務機關與外國人名
  - 對照表 v5：小笠原欣幸、陳以信、各黨中常會與中執會

v5.5（20261215，S11 試跑：12/15 早報把柯文哲寫成 TPP chair，A 類；使用者 12/15 09:49 選「修好後看 3 期」）：
  - 提示詞加 CURRENT ROLES（讀中文 v6 的 roles_zh.json：現任職位＋卸任者），第 22 條規定職稱照表、卸任者寫 former
  - 程式檢查 role_problems_en：「現任職稱＋別人名字」（例：TPP chair Ko Wen-je）退回重寫；前面有 former、founding 等不算
  - AI 對照檢查也拿到 CURRENT ROLES
v5.4（20261212，使用者 12/12 20:52：「放寬人名拼音的審查，並且在人名後面放括號＋中文名」）：
  - 每個人名（對照表有的人也一樣）在正文第一次出現時，程式在後面補上中文名，例 Cho Jung-tai (卓榮泰)；標題不加
  - 人名拼法不再退回重寫，改成 Summary 的「人名提醒」：台灣人用了中國大陸拼音、英文名和對照表上另一個人一樣
  - 仍會退回的：英文寫了中文沒有的人（對錯人）、日韓等外國人名自己拼、對照表沒有的人沒列進 names_not_in_glossary
    （要列進去，程式才知道要補哪個中文名）
v5.3.1（20261212）：英文裡混進長得像英文字母的特殊符號（12/11 午報試產：Yeh Yuan-cℎih，ℎ 是物理符號），
  程式先換回一般英文字母；換不掉的（例如俄文、希臘字母）退回重寫。
v5.3（20261212，依 12/10–12/11 試跑抽查）：
  - 因果連結：英文用 prompting、led to、in response to 等因果字眼連起兩件事，中文卻沒有在同一句講出這個因果，就退回
    （12/11 午報把「沈伯洋收逾 200 萬抖內」寫成「促使內政部開 13 次跨部會會議」，中文只說內政部已開 13 次會議）
  - 同音不同人：英文出現對照表上某人的英文名，中文卻沒有這個人，就退回；對照表加第 11 屆立委官方英文名與前立委許毓仁
    （12/11 晚報把許宇甄寫成前立委許毓仁的 Hsu Yu-jen）
  - 中立組（公媒／通訊社與商業綜合）：中文表格有哪些陣營，英文 framing 就要有哪些陣營，少了就退回；
    提示詞不再寫「通常只有藍綠」（12/10 三期、12/11 午報漏掉中立組）
  - 外國人名：母語用拉丁字母拼寫的人（美國、歐洲等，origin: Western）可以寫英文原名，交給 AI 對照檢查核對；
    日本、韓國等仍不准自己拼（12/10 晚報因 Vance、Rubio 被擋三次而沒產出）；對照表加常見美國政治人物
  - AI 對照檢查加第 10 項：中文沒講的因果、先後關係
  - 對照表 v6

設計原則：
  - 英文版只改寫中文報告，不另外分析，避免中英文說法不一致。
  - 篇數、立場分布、全文比例、可靠度分數由程式計算或從中文報告抽出，不交給 AI。
  - 任何錯誤都不會讓整個流程失敗（中文報告與 Threads 照常）；錯誤只顯示在 Summary。
"""
import os
import re
import sys
import json
import time
import difflib
import unicodedata
from datetime import datetime, timezone, timedelta

import requests

TW_TZ = timezone(timedelta(hours=8))
HERE = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = os.path.join(HERE, "news_history.json")
EN_FILE = os.path.join(HERE, "news_history_en.json")
RULES_FILE = os.path.join(HERE, "media_spectrum.json")
GLOSSARY_FILE = os.path.join(HERE, "glossary_en.json")
ROLES_FILE = os.path.join(HERE, "roles_zh.json")  # v5.5：中文 v6 的人物現任職務表（同一份，英文版只讀）

API_KEY = os.environ.get("GEMINI_API_KEY")
MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
THINKING_BUDGET = 1024
REVIEW_THINKING_BUDGET = 512
REVIEW_MAX_OUTPUT_TOKENS = 2048
MAX_OUTPUT_TOKENS = 8192
MAX_EN_ENTRIES = 90          # 保留約 30 天（每天三期）
PUBLICATION = "Unblind Taiwan"  # 暫定刊名，還沒查是否重名

PERIOD_EN = {"早報": "morning edition", "午報": "midday edition", "晚報": "evening edition"}
CAMP_EN = {
    "blue": "blue-leaning",
    "green": "green-leaning",
    "white": "white-leaning (third force)",
    "neutral": "public, wire and commercial",
    "unclassified": "unclassified",
}
CAMP_ORDER = ["blue", "green", "white", "neutral", "unclassified"]
SCORE_PARTS = [
    ("具名來源", "Named sources"),
    ("跨陣營共識", "Cross-camp agreement"),
    ("具體數據與文本", "Concrete figures and documents"),
    ("單一來源風險控管", "Single-source risk"),
]
AI_DISCLOSURE = (
    "Compiled automatically from Taiwanese news coverage with AI assistance. "
    "Outlet leanings follow our published media-spectrum list. "
    "Check the linked originals before citing."
)
CJK_RE = re.compile(r"[㐀-鿿豈-﫿　-〿！-｠]")

# 金額：中文的「億、萬、兆」由程式換算好交給 AI，並檢查英文版寫的金額（12/4 試產時 857億 被寫成 NT$857 billion）
CN_NUMBER_RE = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(兆|億|萬)")
EN_MONEY_RE = re.compile(r"NT\$\s?(\d[\d,]*(?:\.\d+)?)\s*(trillion|billion|million)", re.I)
EN_SCALE = {"trillion": 1e12, "billion": 1e9, "million": 1e6}
CN_SCALE = {"兆": 1e12, "億": 1e8, "萬": 1e4}

# 人名：英文版出現的「姓 名-名」都要在對照表或待核對清單裡（12/4 試產時 Chiang Wan-an 被寫成 Chiang Wan-asia）
SURNAMES = set("""Chang Chao Chen Cheng Chiang Chien Chiu Chou Chu Chuang Chung Fan Fang Fu Han Ho Hou Hsiao Hsieh Hsu
Hu Huang Hung Jaw Jiang Kao Ke Ker Ko Kuo Lai Lee Li Liang Liao Lin Liu Lo Lu Ma Pan Peng Shen Shih Su Sun Tang Tsai
Tseng Tu Tung Wang Wei Weng Wu Yang Yao Yeh Yen Yu Zhang Zhao Zheng Zhou""".split())
NAME_RE = re.compile(r"\b([A-Z][a-z]+) ([A-Z][a-z]+-[a-z]+)\b")
EVALUATIVE_RE = re.compile(r"\b(objective(?:ly)?|factual(?:ly)?|unbiased|balanced|impartial(?:ly)?|accurate(?:ly)?|neutral(?:ly)?|"
                           r"straightforward(?:ly)?|without (?:any |added )?(?:commentary|spin|bias))\b", re.I)
# 音譯的中文詞（12/4 試產時「五虎將」被寫成 Wu-hu-chiang）：首字大寫、三段以上連字號
ROMANIZED_RE = re.compile(r"\b[A-Z][a-z]+(?:-[a-z]+){2,}\b")
# 中國大陸拼音的人名（12/7 午報：秦慧珠寫成 Qin Huizhu）。台灣人名用威妥瑪式，對岸人士用拼音是對的，
# 所以 AI 列在 names_not_in_glossary 時要標 origin；標 PRC 的才放行
PINYIN_SURNAMES = set("""Qin Qiu Qian Xu Xie Xiao Xia Xue Xiong Xing Zhang Zhao Zhou Zheng Zhu Zhuang Zhong Cai Cao Cui Zou Zeng
Zhan Zhai Xin Qi Que""".split())
PINYIN_NAME_RE = re.compile(r"\b([A-Z][a-z]+) ([A-Z][a-z]{3,})\b(?!-)")
PINYIN_GIVEN_RE = re.compile(r"q|x|zh", re.I)
_PY_INITIALS = ["", "b", "p", "m", "f", "d", "t", "n", "l", "g", "k", "h", "j", "q", "x", "zh", "ch", "sh", "r", "z", "c", "s", "y", "w"]
_PY_FINALS = ["a", "o", "e", "i", "u", "v", "ai", "ei", "ao", "ou", "an", "en", "ang", "eng", "ong", "er", "ia", "ie", "iao",
              "iu", "ian", "in", "iang", "ing", "iong", "ua", "uo", "uai", "ui", "uan", "un", "uang", "ue"]
PINYIN_SYLLABLES = {i + f for i in _PY_INITIALS for f in _PY_FINALS}


def is_pinyin_given(word):
    """名字能不能完整切成 2 個以上的拼音音節（Huizhu = hui + zhu；英文字 Quits、Criticises 切不出來）。"""
    w = word.lower()
    best = [None] * (len(w) + 1)
    best[0] = 0
    for i in range(len(w)):
        if best[i] is None:
            continue
        for j in range(i + 1, min(len(w), i + 6) + 1):
            if w[i:j] in PINYIN_SYLLABLES and (best[j] is None or best[j] < best[i] + 1):
                best[j] = best[i] + 1
    return best[len(w)] is not None and best[len(w)] >= 2
ENGLISH_HYPHEN_OK = {"Up-to-date", "Face-to-face", "Day-to-day", "State-of-the-art", "One-on-one", "Hand-to-hand", "Year-on-year"}
FRAMING_LEAD_RE = re.compile(r"^(?:the |these |such )?outlets\s+", re.I)
# 程式直接刪掉的評價副詞與片語（形容詞如 factual、balanced 仍退回重寫，因為刪掉後句子可能不通）
EVAL_ADVERB_RE = re.compile(r"\s*\b(?:objectively|factually|neutrally|impartially|accurately|straightforwardly)\b", re.I)
EVAL_PHRASE_RE = re.compile(r",?\s*without (?:any |added )?(?:commentary|spin|bias)\b", re.I)
# 評價形容詞直接刪掉（v5.1：12/5 晚報重跑時，AI 3 次都把公媒寫成 factual reporting，整期沒產生）。
# 只刪後面接名詞的 factual／unbiased／impartial（例：factual reporting → reporting），刪完修正 a／an
EVAL_ADJ_RE = re.compile(r"\b(?:factual|unbiased|impartial)\s+(?=[a-z])", re.I)
MAX_ATTEMPTS = 3
MISSED_LEAD_RE = re.compile(r"^(?:readers|those|audiences|people)\b[^:]{0,80}?\b(?:have\s+)?missed\s*(?::\s*)?", re.I)

TEXT_FIELDS = ["headline", "what_all_sides_report", "missed_if_blue_only", "missed_if_green_only",
               "nobody_explained", "source_trail", "reliability_verdict"]
FIELD_LIMITS = {"headline": 110, "what_all_sides_report": 900, "missed_if_blue_only": 500,
                "missed_if_green_only": 500, "nobody_explained": 500, "source_trail": 400,
                "reliability_verdict": 400}


# ==========================================
# 共用：讀檔、Summary
# ==========================================
def load_json(path, default):
    if not os.path.exists(path):
        return default
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def write_summary(lines):
    text = "\n".join(lines)
    print(text)
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(text + "\n")


# ==========================================
# 媒體名稱：立場與英文譯名
# ==========================================
class Outlets:
    def __init__(self, rules, glossary):
        self.media = rules["media"]
        self.keys = sorted(self.media.keys(), key=len, reverse=True)
        self.fallback = rules.get("keyword_fallback", {})
        self.names = glossary.get("outlets", {})

    def key_of(self, source):
        s = source or ""
        for k in self.keys:
            if k in s:
                return k
        return None

    def camp_of(self, source):
        k = self.key_of(source)
        if k:
            return self.media[k]["camp"]
        for camp in ("green", "blue", "white"):
            if any(w in (source or "") for w in self.fallback.get(camp, [])):
                return camp
        return "unclassified"

    def en_name(self, source):
        k = self.key_of(source)
        if k:
            canonical = self.media[k].get("alias_of") or k
            hit = self.names.get(k) or self.names.get(canonical)
            if hit:
                return hit["en"]
        return None


# ==========================================
# 從中文報告抽出的數字（不交給 AI）
# ==========================================
def extract_scores(report):
    total = None
    m = re.search(r"消息可靠度評分\**\s*[：:]\s*\**\s*(\d{1,3})\s*分", report or "")
    if m:
        total = int(m.group(1))
    parts = []
    for zh, en in SCORE_PARTS:
        pm = re.search(re.escape(zh) + r"[^（(\n]*[（(]\s*(\d{1,2})\s*/\s*(\d{1,2})\s*分?\s*[）)]", report or "")
        if pm:
            parts.append({"name": en, "got": int(pm.group(1)), "max": int(pm.group(2))})
    return {"score": total, "parts": parts}


def coverage_of(entry, outlets):
    counts = {c: 0 for c in CAMP_ORDER}
    for a in entry.get("sources", []):
        counts[outlets.camp_of(a.get("source", ""))] += 1
    return {"total": len(entry.get("sources", [])), "counts": counts}


def basis_of(entry):
    total = len(entry.get("sources", []))
    if entry.get("fetch_stats") is not None:
        page = int(entry.get("fulltext_count") or 0)
        note = (f"Full article text was read for {page} of {total} articles; "
                "the rest of the analysis relies on headlines and summaries.") if page else \
               "No full article text was available this time; the analysis relies on headlines and summaries."
        return {"fulltext": page, "total": total, "note": note}
    # 12/4 以前的舊資料：當時的全文數把只有摘要的也算進去，不能當成真的讀到全文
    return {"fulltext": None, "total": total,
            "note": "The analysis relies mainly on headlines and summaries."}


def _known_time(a):
    """報導時間；「未知時間」回空字串。"""
    t = a.get("time_str", "")
    return t if t[:1].isdigit() else ""


def pick_links(entry, outlets, per_camp=2, limit=8):
    """每個立場挑最新的幾篇附原文連結（優先有原始網址的）。"""
    by_camp = {c: [] for c in CAMP_ORDER}
    for a in entry.get("sources", []):
        by_camp[outlets.camp_of(a.get("source", ""))].append(a)
    links = []
    for camp in CAMP_ORDER:
        if camp == "unclassified":
            continue  # 未分類媒體沒有英文名稱，也無法標示立場，不放進連結
        # 先依時間由新到舊，再把有原始網址的排前面（sorted 是穩定排序，同組內維持時間順序）
        # 「未知時間」排最後：直接比字串，中文會排在數字前面，變成最新的
        arts = sorted(by_camp[camp], key=_known_time, reverse=True)
        arts = sorted(arts, key=lambda a: "news.google.com" in a.get("link", ""))
        seen = set()
        for a in arts:
            # 同一家媒體只放一次：用英文名判斷（12/6 早報「壹蘋新聞網」和「news.nextapple」都是 Nextapple News）
            key = outlets.en_name(a.get("source", "")) or a.get("source")
            if key in seen:
                continue
            seen.add(key)
            links.append({
                "camp": camp,
                "outlet": outlets.en_name(a.get("source", "")) or a.get("source", ""),
                "outlet_listed": outlets.key_of(a.get("source", "")) is not None,
                "title_zh": re.sub(r"\s+", " ", a.get("title", "").split(" - ")[0]).strip(),
                "url": a.get("link", ""),
                "time": _known_time(a),
            })
            if sum(1 for x in links if x["camp"] == camp) >= per_camp:
                break
    return links[:limit]


def fmt_amount(v):
    for word, scale in (("trillion", 1e12), ("billion", 1e9), ("million", 1e6)):
        if v >= scale:
            x = v / scale
            txt = f"{x:,.2f}".rstrip("0").rstrip(".")
            return f"{txt} {word}"
    return f"{v:,.0f}"


def number_table(entry):
    """中文報告與標題裡的「數字＋億／萬／兆」，換算成英文寫法。回傳 [(中文, 英文, 數值)]。"""
    text = (entry.get("report") or "") + "\n" + "\n".join(a.get("title", "") for a in entry.get("sources", []))
    rows, seen = [], set()
    for m in CN_NUMBER_RE.finditer(text):
        raw = m.group(0)
        if raw in seen:
            continue
        seen.add(raw)
        try:
            v = float(m.group(1).replace(",", "")) * CN_SCALE[m.group(2)]
        except ValueError:
            continue
        rows.append((raw, fmt_amount(v), v))
    return rows


def allowed_people(glossary):
    return {p["en"] for p in glossary.get("people", []) if p.get("en")}


def allowed_outlets(entry, outlets):
    """這一期出現的媒體：英文名稱 → 立場（依媒體光譜）。"""
    names = {}
    for a in entry.get("sources", []):
        en = outlets.en_name(a.get("source", ""))
        if en:
            names[en] = outlets.camp_of(a.get("source", ""))
    return names


# ==========================================
# 譯名對照：只給 AI 這一期用得到的條目
# ==========================================
def glossary_for(entry, glossary, outlets):
    text = (entry.get("report") or "") + "\n" + "\n".join(a.get("title", "") for a in entry.get("sources", []))
    lines = []
    for section in ("parties", "institutions", "terms"):
        for it in glossary.get(section, []):
            if it["zh"] in text:
                lines.append(f"{it['zh']} = {it['en']}")
    for it in glossary.get("people", []):
        if it["zh"] in text and it.get("en"):
            party = f"（{it['party']}）" if it.get("party") else ""
            lines.append(f"{it['zh']}{party} = {it['en']}")
    seen = set()
    for a in entry.get("sources", []):
        src = a.get("source", "")
        en = outlets.en_name(src)
        if en and src not in seen:
            seen.add(src)
            lines.append(f"{src} = {en}")
    return "\n".join(lines)


# ==========================================
# v5.5 人物職務（2026-12-15，S11 試跑：12/15 早報把柯文哲寫成 TPP chair，A 類）
# - 中文 v6 的 roles_zh.json（現任職位＋卸任者）照抄進提示詞的 CURRENT ROLES
# - 程式檢查：「現任職位的英文職稱＋別人的名字」就退回重寫（和中文 find_role_problems 同一套想法）
# - 職位過了 review_by 就不檢查（可能已換人），由中文流程的 Summary 提醒更新 roles_zh.json
# ==========================================
_PARTY_CHAIR = r"(?:chair|chairman|chairwoman|chairperson|leader)"
ROLE_EN = {
    # 中文職位：(英文職稱寫法, 比對用的英文職稱 regex)
    "總統": ("President", r"(?<![Vv]ice )(?<![Vv]ice-)President"),
    "副總統": ("Vice President", r"Vice[ -]President"),
    "行政院長": ("Premier", r"Premier"),
    "行政院發言人": ("Executive Yuan spokesperson", r"(?:Executive Yuan|Cabinet) spokes(?:person|woman|man)"),
    "立法院長": ("Legislative Speaker", r"(?:Legislative(?: Yuan)? Speaker|Speaker of the Legislative Yuan)"),
    "國民黨主席": ("KMT chair", r"(?:KMT|Kuomintang(?: \(KMT\))?) " + _PARTY_CHAIR),
    "民眾黨主席": ("TPP chair", r"(?:TPP|Taiwan People's Party(?: \(TPP\))?) " + _PARTY_CHAIR),
    "國民黨團總召": ("KMT caucus whip", r"(?:KMT|Kuomintang(?: \(KMT\))?) (?:legislative )?caucus (?:whip|convener|leader)"),
}
# 卸任者的英文寫法（roles_zh.json former 的 name）
FORMER_EN = {
    "柯文哲": "Taiwan People's Party (TPP) founder and former chair",
}
_FORMER_OK = re.compile(r"(?:former|ex-|founding|founder|honorary|then|late)[\s-]*(?:and\s+)?$", re.I)


def load_roles():
    return load_json(ROLES_FILE, {"positions": [], "former": []}) or {"positions": [], "former": []}


def _today():
    return datetime.now(TW_TZ).strftime("%Y-%m-%d")


def active_roles(roles, today=None):
    today = today or _today()
    return [p for p in roles.get("positions", []) if p.get("position") in ROLE_EN and str(p.get("review_by", "9999")) >= today]


def roles_context_en(entry, glossary, roles, today=None):
    """CURRENT ROLES：本期中文出現的人，照 roles_zh.json 寫現任職稱或「former」。"""
    zh_all = zh_text(entry)
    by_zh = glossary_people_by_zh(glossary)
    lines = []
    for p in active_roles(roles, today):
        en = by_zh.get(p["holder"])
        if en and p["holder"] in zh_all:
            lines.append(f"- {en}: current {ROLE_EN[p['position']][0]}")
    for f in roles.get("former", []):
        en = by_zh.get(f["name"])
        if en and f["name"] in zh_all and f["name"] in FORMER_EN:
            lines.append(f"- {en}: {FORMER_EN[f['name']]} — NOT the current holder of that office")
    return "\n".join(lines) or "- (none of the listed office holders appear in this story)"


def role_problems_en(text, glossary, roles, today=None):
    """英文裡「現任職稱＋人名」的人名不是現任者（而且是對照表上的人）就是問題。前面有 former、founding 等就不算。"""
    by_zh = glossary_people_by_zh(glossary)
    names = sorted({en for en in by_zh.values() if en}, key=len, reverse=True)
    problems, seen = [], set()
    for p in active_roles(roles, today):
        holder_en = by_zh.get(p["holder"])
        if not holder_en:
            continue
        title, pat = ROLE_EN[p["position"]]
        for m in re.finditer(r"\b(?:the\s+)?" + pat + r",?\s+(" + "|".join(re.escape(n) for n in names) + r")\b", text, re.I):
            who = m.group(1)
            if who.lower() == holder_en.lower():
                continue
            if _FORMER_OK.search(text[max(0, m.start() - 25):m.start()]):
                continue
            key = (title, who)
            if key in seen:
                continue
            seen.add(key)
            problems.append(f"職稱寫錯：「{m.group(0).strip()}」——現任 {title} 是 {holder_en}；"
                            f"{who} 不是。照 CURRENT ROLES 寫，已卸任的人要寫 former")
    return problems


def zh_text(entry):
    """中文報告加上標題（檢查「中文有沒有寫」時用）。"""
    return (entry.get("report") or "") + "\n" + "\n".join(a.get("title", "") for a in entry.get("sources", []))


def has_online_poll(entry, glossary):
    text = zh_text(entry)
    return any(k in text for k in glossary.get("poll_keywords", []))


def _bg_items(glossary, entry=None):
    """背景說明：[(名稱, 完整句子, 正文短稱)]。網路民調那一條只在中文真的提到網路民調時才給。"""
    items = []
    for k, v in (glossary.get("background") or {}).items():
        if isinstance(v, dict):
            items.append((k, v.get("note", ""), v.get("short", "")))
        else:  # v3 以前的舊格式（片語）
            items.append((k, str(v), ""))
    poll = glossary.get("online_poll_note")
    if poll and (entry is None or has_online_poll(entry, glossary)):
        items.append(("online poll", poll.get("note", ""), poll.get("short", "")))
    return items


def background_text(glossary, entry=None):
    lines = []
    for k, note, short in _bg_items(glossary, entry):
        lines.append(f"- {note}" + (f"  [short form for use inside a sentence: {short}]" if short else ""))
    return "\n".join(lines)


def background_predicates(glossary):
    """背景句子的後半段（例：a smaller opposition party that cooperated with the KMT...）。
    這種長片語出現在正文，代表 AI 把背景說明塞進句子（12/7 午報句子因此斷掉）。"""
    preds = []
    for k, note, short in _bg_items(glossary):
        m = re.search(r"\b(?:is|are)\s+(.+?)\.?$", note)
        if m and len(m.group(1).split()) >= 5:
            preds.append(m.group(1))
    return preds


ZH_FIELD_PATTERNS = {
    "missed_if_blue_only": r"只看泛藍[^：:\n]*[：:]\**\s*(.+)",
    "missed_if_green_only": r"只看泛綠[^：:\n]*[：:]\**\s*(.+)",
    "nobody_explained": r"拼圖[^：:\n]*[：:]\**\s*(.+)",
}


def field_sources(entry):
    """盲點三欄各自對應的中文原段（12/5–12/7 試跑：英文常把別段內容搬過來，或漏掉一點）。"""
    out = {}
    for field, pat in ZH_FIELD_PATTERNS.items():
        m = re.search(pat, entry.get("report") or "")
        if m:
            out[field] = re.sub(r"\*\*", "", m.group(1)).strip()
    return out


# ==========================================
# 提示詞
# ==========================================
def build_prompt(entry, glossary, outlets, basis, scores, caution):
    numbers = number_table(entry)
    number_text = "\n".join(f"- {zh} = {en}" for zh, en, _ in numbers) or "- (none)"
    outlet_text = "\n".join(f"- {n} ({CAMP_EN[c]})" for n, c in sorted(allowed_outlets(entry, outlets).items())) or "(none)"
    titles = "\n".join(
        f"- {a.get('time_str', '')} | {a.get('source', '')}（{CAMP_EN[outlets.camp_of(a.get('source', ''))]}）| {a.get('title', '')}"
        for a in entry.get("sources", [])
    )
    score_text = f"{scores['score']}/100" if scores["score"] is not None else "（中文報告沒有分數）"
    caution_text = "\n- 本期中文報告的自動檢查仍標記「引述與發言者可能不一致」：英文版不要寫出有疑問的引述，發言者無法確認時寫 \"a legislator\" 這類不指明陣營的說法。" if caution else ""
    poll = has_online_poll(entry, glossary)
    poll_rule = ("12. This story cites an online or reader poll: never present it as showing public opinion; say what share of "
                 "respondents answered a certain way, and that the poll is self-selected.") if poll else \
                ("12. No online poll is cited in this story. Do NOT call any poll self-selected, online or unrepresentative; "
                 "describe a poll only as the Chinese analysis does (for example 'a poll by My-Formosa').")
    src = field_sources(entry)
    src_text = "\n".join(f"[{k}] {v}" for k, v in src.items()) or "(not found)"
    camps_rule = framing_camps_rule(entry)
    unlisted_rule = ("" if "因此不列" not in (entry.get("report") or "") else
                     '\n23. Where the Chinese says 「找不到報導原文根據，因此不列」 or 「沒有找到能對照報導原文的資訊落差，因此不列」, the content was removed on purpose. '
                     'Never fill it in from other paragraphs or headlines. For a framing item write "Covered the story; no framing could be traced to a source article." '
                     'For "missed_if_blue_only" or "missed_if_green_only" write "nothing that could be traced to a source article in this edition". '
                     'For "nobody_explained" write "No missing piece could be traced to source articles in this edition."')
    return f"""You are the English editor of "{PUBLICATION}", a daily brief that compares how Taiwanese media outlets of different political leanings frame the same news story. Rewrite the Chinese analysis below into a concise English brief for foreign journalists, researchers and diplomats.

STRICT RULES
1. Use ONLY facts stated in the Chinese analysis or in the headline list. Do not add facts, numbers, dates, quotes or motives from your own knowledge. If the Chinese text is vague, stay vague.
2. Even-handedness: treat blue-leaning, green-leaning and white-leaning outlets with the same tone, length and level of detail. Describe what each side emphasised; never say which side is right. Do not use loaded labels (such as "pro-China" or "pro-independence") unless you are attributing them to a named speaker.
3. Names: use the glossary spellings exactly. For a Taiwanese person not in the glossary, use the spelling used by Focus Taiwan or the Taipei Times if you know it, otherwise Wade-Giles style "Surname Given-name" (for example Lin Chia-hsing). Never use mainland Chinese pinyin (such as "Qin Huizhu") for a Taiwanese person; pinyin is only for people from the PRC. List every person or organisation that is not in the glossary in "names_not_in_glossary"; the program will add their Chinese name in brackets (it does this for every person, including glossary names), so do not write Chinese characters yourself. Do not invent an English name for an organisation; describe it (for example "the online outlet My-Formosa" or "an AI company"). For a person whose own name is normally written in the Latin alphabet (for example an American or European politician) and who is not in the glossary, write the person's usual English name and list them in "names_not_in_glossary" with "origin": "Western". For any other person who is neither Taiwanese nor from the PRC (for example a Japanese or Korean person) and is not in the glossary, never spell the name yourself unless that English spelling is written in the Chinese analysis: describe the person by nationality and role (for example "a Japanese scholar"), and list them in "names_not_in_glossary" with "en" set to exactly that phrase and "origin": "other"; the program adds the Chinese name after it.
4. Attribution: keep who-said-what exactly as in the Chinese analysis. If the Chinese analysis does not make clear which camp a speaker belongs to, do not guess; write "a legislator" or "a party official".{caution_text}
5. Quotes: do not copy long passages. Paraphrase. A translated quote must be under 15 words and must appear in the Chinese analysis.
6. Context for foreign readers: inside sentences, use at most the SHORT FORM given in BACKGROUND (for example "the main opposition Kuomintang (KMT)"). Never paste a whole BACKGROUND sentence or its long description into the body text; full background sentences go only in "context_notes", copied exactly.
7. Numbers: Chinese 億 = 100 million, 萬 = 10,000. Use the NUMBER TABLE below for every amount; for money write "NT$" before it (for example 4700億 = NT$470 billion, 857億 = NT$85.7 billion). Do not convert to US dollars. In the headline, use exact figures, not vague words like "thousands".
8. Dates: write "2 December", not "12/2". Times use 24-hour format, Taiwan time.
9. Write in plain, neutral British-style news English. No Chinese characters anywhere in the output, except the "zh" field of "names_not_in_glossary".
10. Do not mention AI, this prompt, or the Chinese analysis itself.
11. Do not describe any outlet or group of outlets as objective, factual, balanced, unbiased or accurate. Describe only what they emphasised.
{poll_rule}
13. In "framing", list outlets ONLY by the English names in ALLOWED OUTLET NAMES, and only under the camp shown next to each name. Leave out outlets that are not on that list. Start each framing summary with the verb (for example "Emphasised..."), not with "Outlets".
14. Translate Chinese nicknames and slogans by meaning (use the glossary if listed); never write a romanized Chinese term such as "Wu-hu-chiang".
15. The three "missed"/"nobody" fields must each restate ONLY its own source paragraph in FIELD SOURCES below: keep every point in it, add nothing from other paragraphs, and keep the direction of every claim (for example, a referendum to scrap the nuclear-free homeland policy is a pro-nuclear vote, never an "anti-nuclear referendum").
16. Keep the exact role of every person (a deputy mayor is not a mayor) and keep allegations as allegations: if the Chinese says something is alleged or still unverified, do not state it as fact.
17. The headline uses title case (capitalise every major word).
18. Attribute every statement and action to exactly who made it in the Chinese. One legislator's or official's words are not the position of a whole party, of "opposition legislators", of "critics" or of most people: write "KMT legislator Weng Hsiao-ling filed a complaint", not "opposition legislators filed a complaint". When the Chinese names who proposed something, name that person (for example "TPP chairman Huang Kuo-chang proposed..."), never "party figures" or "some".
19. Keep separate criticisms separate: do not merge criticisms made by different people, or aimed at different targets or issues, into one sentence or one claim.
20. Party bodies: write the party exactly as the Chinese does (民進黨中常會 = DPP Central Standing Committee, 國民黨中常會 = KMT Central Standing Committee, 民進黨中執會 = DPP Central Executive Committee); never move a meeting, caucus or spokesperson to another party.
21. Cause and sequence: do not link two facts with words such as "prompting", "led to", "resulting in", "in response to", "because of", "sparked" or "after" unless the Chinese analysis itself states that link in the same sentence. If the Chinese simply lists two facts, write them as two separate facts.
22. Job titles: follow CURRENT ROLES below. Only the person listed as the current holder may be given that title; a person who no longer holds an office is written as "former ..." (for example "TPP founder and former chair Ko Wen-je"). Never give two different people the same single office (such as two TPP chairs).{unlisted_rule}

OUTPUT: a single JSON object with exactly these keys:
{{
  "headline": "news-style headline, max 90 characters, no outlet names",
  "what_all_sides_report": "2-4 sentences: the facts that outlets across camps agree on",
  "framing": [{{"camp": "blue|green|white|neutral", "outlets": ["English outlet names"], "summary": "1-2 sentences on how this group of outlets framed the story"}}],
  "missed_if_blue_only": "what a reader of only blue-leaning (and white-leaning) outlets would have missed. It is printed after the label 'If you only read blue-leaning media, you missed:' so start directly with the missing content (a noun phrase), not with 'Readers...'",
  "missed_if_green_only": "same, for green-leaning outlets (printed after 'If you only read green-leaning media, you missed:')",
  "nobody_explained": "1-2 sentences: the missing piece no camp explained",
  "source_trail": "1-2 sentences: where the story started and who reported it first, with date and time if given",
  "reliability_verdict": "1-2 sentences: what is confirmed and what is not, from the Chinese reliability section",
  "context_notes": ["0-2 background notes copied exactly from BACKGROUND (full sentences), for example: 'The Kuomintang (KMT) is Taiwan's main opposition party.'"],
  "names_not_in_glossary": [{{"zh": "中文名稱", "en": "spelling you used", "type": "person|organisation", "origin": "Taiwan|PRC|Western|other"}}]
}}
{camps_rule}

GLOSSARY (Chinese = English)
{glossary_for(entry, glossary, outlets)}

CURRENT ROLES (verified office holders; use these titles)
{roles_context_en(entry, glossary, load_roles())}

ALLOWED OUTLET NAMES
{outlet_text}

NUMBER TABLE (Chinese = English)
{number_text}

BACKGROUND (neutral descriptions you may use)
{background_text(glossary, entry)}

FIELD SOURCES (the Chinese paragraph each field must restate)
{src_text}

FACTS ALREADY COMPUTED (do not restate numbers that conflict with these)
- Reliability score: {score_text}
- {basis['note']}

CHINESE ANALYSIS ({entry.get('date_str', '')} {entry.get('period', '')}, topic: {entry.get('topic', '')})
{entry.get('report', '')}

HEADLINE LIST (time | outlet (leaning) | Chinese headline)
{titles}
"""


# ==========================================
# AI 呼叫與檢查
# ==========================================
class GeminiError(RuntimeError):
    pass


def call_gemini(prompt, thinking=None, max_tokens=None):
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
    headers = {"x-goog-api-key": API_KEY, "Content-Type": "application/json"}
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.2 if thinking is None else 0,
            "maxOutputTokens": max_tokens or MAX_OUTPUT_TOKENS,
            "responseMimeType": "application/json",
            "thinkingConfig": {"thinkingBudget": THINKING_BUDGET if thinking is None else thinking},
        },
    }
    last = None
    for attempt, wait in enumerate((0, 10, 30)):
        if wait:
            time.sleep(wait)
        try:
            resp = requests.post(url, json=payload, headers=headers, timeout=180)
            if resp.status_code in (429, 500, 502, 503, 504):
                raise GeminiError(f"HTTP {resp.status_code}")
            if resp.status_code != 200:
                raise ValueError(f"Gemini 請求失敗（HTTP {resp.status_code}）：{resp.text[:200]}")
            data = resp.json()
            cands = data.get("candidates") or []
            if not cands:
                raise GeminiError("沒有回傳內容")
            parts = (cands[0].get("content") or {}).get("parts") or []
            text = "\n".join(p.get("text", "") for p in parts if not p.get("thought") and p.get("text")).strip()
            if not text:
                raise GeminiError(f"空白回應（finishReason={cands[0].get('finishReason')}）")
            usage = data.get("usageMetadata") or {}
            return text, usage
        except (requests.exceptions.RequestException, GeminiError) as e:
            last = e
            print(f"Gemini 第 {attempt + 1} 次呼叫失敗：{e}")
    raise last


def entry_people(entry, glossary):
    """這一期中文報告或標題裡出現的人（對照表上的英文名稱）。"""
    text = (entry.get("report") or "") + "\n" + "\n".join(a.get("title", "") for a in entry.get("sources", []))
    return [p["en"] for p in glossary.get("people", []) if p.get("en") and p["zh"] in text]


def _walk_strings(data, fn):
    """對輸出裡所有英文字串套用 fn（names_not_in_glossary 的中文欄位除外）。"""
    for k in TEXT_FIELDS:
        if isinstance(data.get(k), str):
            data[k] = fn(data[k])
    for f in data.get("framing") or []:
        if isinstance(f, dict) and isinstance(f.get("summary"), str):
            f["summary"] = fn(f["summary"])
    if isinstance(data.get("context_notes"), list):
        data["context_notes"] = [fn(n) if isinstance(n, str) else n for n in data["context_notes"]]


def glossary_people_by_zh(glossary):
    return {p["zh"]: p["en"] for p in (glossary or {}).get("people", []) if p.get("en")}


def autofix_listed(data, glossary):
    """AI 把對照表有的人列進 names_not_in_glossary（拼法也不同）時，直接換成對照表的寫法。
    例：林家興 列成 Lin Chia-hing → 對照表 Lin Chia-hsing；秦慧珠 列成 Qin Huizhu → Chin Huei-chu。"""
    fixes = []
    if not isinstance(data, dict):
        return fixes
    by_zh = glossary_people_by_zh(glossary)
    keep, replace = [], {}
    for n in data.get("names_not_in_glossary") or []:
        if not isinstance(n, dict):
            continue
        zh, en = str(n.get("zh", "")).strip(), str(n.get("en", "")).strip()
        right = by_zh.get(zh)
        if right and en and not looks_like_proper_name(en):
            # 身分描述（例 a Japanese scholar）不換成人名，避免句子不通；留著讓程式補中文名
            keep.append(n)
        elif right:
            if en and en != right:
                replace[en] = (right, zh)
        else:
            keep.append(n)
    if replace:
        def fix(t):
            for wrong, (right, zh) in replace.items():
                # 對照表有的人不補中文名：連同後面的（中文）一起換掉
                if zh:
                    t = re.sub(r"\b" + re.escape(wrong) + r"\s*[（(]" + re.escape(zh) + r"[）)]", right, t)
                t = re.sub(r"\b" + re.escape(wrong) + r"\b", right, t)
            return t
        _walk_strings(data, fix)
        fixes += [f"人名 {w} → {r}（對照表寫法）" for w, (r, _) in sorted(replace.items())]
    if len(keep) != len(data.get("names_not_in_glossary") or []):
        data["names_not_in_glossary"] = keep
    return fixes


def autofix(data, present_people, people, listed=None):
    """
    程式能確定的小錯直接修，不必整份重寫。回傳修了什麼（寫進紀錄）。
    - 人名拼錯：只修「這一期出現的人」，而且姓相同、名字第一個音節相同、整體相似度 ≥ 0.6、只有一個候選
      （12/4 試產：Chiang Wan-asia、Chiang Wan-ahn → Chiang Wan-an）
    - framing 的評價副詞與「without commentary」片語：直接刪掉
    """
    fixes = []
    if not isinstance(data, dict):
        return fixes
    listed = listed if listed is not None else {
        str(n.get("en", "")).strip() for n in data.get("names_not_in_glossary", []) if isinstance(n, dict)}
    blob = json.dumps({k: data.get(k) for k in TEXT_FIELDS + ["framing", "context_notes"]}, ensure_ascii=False)
    replace = {}
    for sur, given in set(NAME_RE.findall(blob)):
        name = f"{sur} {given}"
        if sur not in SURNAMES or name in people or name in listed:
            continue
        first = given.split("-")[0]
        cands = [p for p in present_people
                 if p.split(" ")[0] == sur and len(p.split(" ")) == 2 and p.split(" ")[1].split("-")[0] == first
                 and difflib.SequenceMatcher(None, p, name).ratio() >= 0.6]
        if len(cands) == 1:
            replace[name] = cands[0]
    if replace:
        def fix_names(t):
            for wrong, right in replace.items():
                t = re.sub(r"\b" + re.escape(wrong) + r"\b", right, t)
            return t
        _walk_strings(data, fix_names)
        fixes += [f"人名 {w} → {r}" for w, r in sorted(replace.items())]
    removed = []
    for f in data.get("framing") or []:
        if isinstance(f, dict) and isinstance(f.get("summary"), str):
            new = EVAL_ADJ_RE.sub("", EVAL_PHRASE_RE.sub("", EVAL_ADVERB_RE.sub("", f["summary"])))
            new = re.sub(r"\b([Aa]) (?=[aeiouAEIOU])", r"\1n ", new)
            new = re.sub(r"\b([Aa])n (?=[b-df-hj-np-tv-zB-DF-HJ-NP-TV-Z])", r"\1 ", new)
            new = re.sub(r"\s{2,}", " ", new).replace(" ,", ",").replace(" .", ".").strip()
            if new != f["summary"]:
                removed.append(f.get("camp", ""))
                f["summary"] = new
    if removed:
        fixes.append("刪掉 framing 的評價副詞（" + "、".join(removed) + "）")
    return fixes


def _plain_letter(c):
    """長得像英文字母的特殊符號（ℎ、全形Ａ、數學粗體字母）→ 一般英文字母；其他字元不動。"""
    if ord(c) < 128 or not unicodedata.category(c).startswith("L"):
        return c
    n = unicodedata.normalize("NFKC", c)
    return n if n.isascii() and n.isalpha() else c


def normalize_letters(data):
    """v5.3.1：把英文欄位裡長得像英文字母的特殊符號換回一般字母（12/11 午報試產：Yeh Yuan-cℎih）。"""
    if not isinstance(data, dict):
        return []
    changed = set()

    def fix(t):
        out = "".join(_plain_letter(c) for c in t)
        changed.update(a for a, b in zip(t, out) if a != b)
        return out
    _walk_strings(data, fix)
    for n in data.get("names_not_in_glossary") or []:
        if isinstance(n, dict) and isinstance(n.get("en"), str):
            n["en"] = fix(n["en"])
    return ["特殊字母換回一般英文字母：" + "、".join(sorted(changed))] if changed else []


def odd_letters(text):
    """英文欄位裡不該出現的字母：不是英文、不是歐洲語言常見的重音字母、也不是中文（中文另外檢查）。"""
    return sorted({c for c in text if ord(c) > 0x24F and unicodedata.category(c).startswith("L")
                   and not CJK_RE.match(c)})


def parse_json_loose(text):
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", (text or "").strip())
    try:
        return json.loads(t)
    except Exception:
        m = re.search(r"\{[\s\S]*\}", t)
        if not m:
            raise
        return json.loads(m.group(0))


def listed_names(data):
    return [n for n in (data.get("names_not_in_glossary") or []) if isinstance(n, dict) and n.get("en")]


def strip_allowed_zh(text, data):
    """程式會在對照表沒有的名稱後面補「(中文)」；AI 自己寫了也不算違規。"""
    for n in listed_names(data):
        zh = str(n.get("zh", "")).strip()
        if zh:
            text = text.replace(f"({zh})", "").replace(f"（{zh}）", "")
    return text


# ==========================================
# v5.2：黨務機關歸屬、外國人名
# ==========================================
PARTY_ZH = {"國民黨": "KMT", "民進黨": "DPP", "民眾黨": "TPP"}
PARTY_EN = {"KMT": "KMT", "Kuomintang": "KMT", "DPP": "DPP", "Democratic Progressive Party": "DPP",
            "TPP": "TPP", "Taiwan People's Party": "TPP"}
ORGAN_ZH = {"中常會": "CSC", "中執會": "CEC", "黨團": "caucus", "團": "caucus"}
ORGAN_NAME = {"CSC": "中常會", "CEC": "中執會", "caucus": "黨團"}
# 「國民黨團」「民進黨團」是黨團的常見簡稱；「民進黨團結」之類的誤抓只會放寬，不會誤擋
ZH_ORGAN_RE = re.compile(r"(國民黨|民進黨|民眾黨)(?:籍)?(?:立院)?(中常會|中執會|黨團|團)")
_PARTY_EN_ALT = r"(KMT|Kuomintang|DPP|Democratic Progressive Party|TPP|Taiwan People's Party)"
_ORGAN_EN_ALT = r"(Central Standing Committee|Central Executive Committee|caucus)"
EN_ORGAN_RES = [
    # KMT Central Standing Committee、the DPP's caucus、Kuomintang (KMT) legislative caucus
    (re.compile(r"\b" + _PARTY_EN_ALT + r"(?: \((?:KMT|DPP|TPP)\))?(?:['’]s)?\s+(?:legislative\s+)?" + _ORGAN_EN_ALT + r"\b", re.I), 1, 2),
    # Central Standing Committee of the KMT
    (re.compile(r"\b" + _ORGAN_EN_ALT + r"\s+of\s+the\s+" + _PARTY_EN_ALT + r"\b", re.I), 2, 1),
]


def _organ_key(en_organ):
    t = en_organ.lower()
    return "CSC" if "standing" in t else "CEC" if "executive" in t else "caucus"


def party_organ_problems(entry, text):
    """中文只寫某一黨的中常會、中執會、黨團時，英文卻寫成另一黨（12/9 早報：民進黨中常會 → KMT Central Standing Committee）。
    中文沒有寫明是哪一黨的機關，就不判斷。"""
    zh = zh_text(entry)
    zh_parties = {}
    for party, organ in ZH_ORGAN_RE.findall(zh):
        zh_parties.setdefault(ORGAN_ZH[organ], set()).add(PARTY_ZH[party])
    problems = []
    for rx, pi, oi in EN_ORGAN_RES:
        for m in rx.finditer(text):
            party_word = next((k for k in PARTY_EN if k.lower() == m.group(pi).lower()), None)
            if not party_word:
                continue
            party, organ = PARTY_EN[party_word], _organ_key(m.group(oi))
            allowed = zh_parties.get(organ)
            if allowed and party not in allowed:
                zh_name = "、".join(f"{p}{ORGAN_NAME[organ]}" for p in sorted(allowed))
                problems.append(f"黨務機關寫錯黨：「{m.group(0)}」，中文只寫了 {zh_name}（{', '.join(sorted(allowed))}）")
    return sorted(set(problems))


def looks_like_proper_name(en):
    """兩個字以上、每個字都大寫開頭（例 Koike Koichi）；身分描述（例 a Japanese scholar）不算。"""
    words = [w for w in re.split(r"\s+", (en or "").strip()) if w]
    return len(words) >= 2 and all(w[:1].isupper() for w in words)


def foreign_name_problems(data, entry, glossary):
    """對照表沒有、中文也沒寫英文拼法的外國人（origin 不是 Taiwan、PRC），AI 自己拼了名字就退回
    （12/9 午報：小笠原欣幸 → Koike Koichi，origin: other）。origin 沒寫的不判斷（舊資料與台灣人）。
    v5.3：origin: Western（母語用拉丁字母的人，例 JD Vance）可以寫英文原名，交給 AI 對照檢查核對（12/10 晚報被擋三次）。"""
    zh = zh_text(entry)
    known = allowed_people(glossary or {})
    bad = []
    for n in listed_names(data):
        origin = str(n.get("origin", "")).strip().lower()
        kind = str(n.get("type", "person")).strip().lower()
        en = str(n.get("en", "")).strip()
        if not origin or origin in ("taiwan", "prc", "western") or kind not in ("person", ""):
            continue
        if not looks_like_proper_name(en) or en in known or en in zh:
            continue
        bad.append(f"{en}（{n.get('zh', '')}）")
    if not bad:
        return []
    return ["外國人名不要自己拼：" + "、".join(bad)
            + "。對照表沒有、中文也沒寫英文拼法的外國人，正文請寫身分（例如 a Japanese scholar），"
            + "names_not_in_glossary 的 en 填同一段身分文字（例如 \"en\": \"a Japanese scholar\"），程式會在後面補中文名"]


# ==========================================
# v5.3：中文表格的陣營、因果連結、同音不同人
# ==========================================
CAMP_ZH_LABEL = {"blue": "泛藍", "green": "泛綠", "white": "泛白／第三勢力", "neutral": "公媒／通訊社與商業綜合"}


def _camp_of_label(label):
    if any(k in label for k in ("公媒", "通訊社", "商業", "中立")):
        return "neutral"
    if "白" in label or "第三勢力" in label:
        return "white"
    if "綠" in label:
        return "green"
    if "藍" in label:
        return "blue"
    return None


def required_camps(entry):
    """中文「立場分類」表格裡有列媒體的陣營（照 CAMP_ORDER 排）。表格找不到時回傳 None（只要求藍綠）。
    媒體欄空白或寫（無…）的陣營不算（例 20261206_1145 泛白／第三勢力：（無專屬原生媒體上榜））。"""
    camps, found = [], False
    for line in (entry.get("report") or "").splitlines():
        line = line.strip()
        if not line.startswith("|") or line.startswith("|---") or line.startswith("| ---"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) < 2 or "立場分類" in cells[0]:
            continue
        camp = _camp_of_label(cells[0])
        if not camp:
            continue
        found = True
        outlets = cells[1].strip("（）() ")
        if not outlets or cells[1].startswith(("（", "(")) or outlets.startswith("無"):
            continue
        if camp not in camps:
            camps.append(camp)
    if not found:
        return None
    return [c for c in CAMP_ORDER if c in camps]


def framing_camps_rule(entry):
    camps = required_camps(entry)
    if not camps:
        return 'Include in "framing" the blue and green camps, plus white or neutral only if the Chinese analysis discusses them.'
    names = ", ".join(camps)
    neutral = (' For the neutral group (public broadcasters, wire services and commercial outlets), describe what it reported or '
               'emphasised; do not call it objective or factual.') if "neutral" in camps else ""
    return (f'"framing" must contain exactly one item for each of these camps, because the Chinese table lists them: {names}. '
            f'Do not leave any of them out.{neutral}')


def framing_camp_problems(data, entry):
    camps = required_camps(entry)
    if not camps:
        return []
    have = {f.get("camp") for f in (data.get("framing") or []) if isinstance(f, dict)}
    missing = [c for c in camps if c not in have]
    if not missing:
        return []
    return ["framing 少了中文表格有的陣營：" + "、".join(f"{c}（{CAMP_ZH_LABEL[c]}）" for c in missing)
            + "（中文表格列了哪些陣營，framing 就要各寫一項；中立組只描述報導了什麼，不要用 objective 這類評價字眼）"]


CAUSAL_RE = re.compile(r"\b(prompting|prompted|in response to|in reaction to|as a result of|as a result|resulting in|resulted in|"
                       r"led to|leading to|lead to|sparked|sparking|triggered|triggering|because of|because|due to|owing to|"
                       r"spurred|spurring|causing|caused)\b", re.I)
ZH_CAUSE_MARKERS = ["導致", "促使", "致使", "使得", "因此", "因而", "所以", "引發", "引起", "造成", "觸發", "催生", "迫使",
                    "帶動", "回應", "因應", "為此", "對此", "因為", "由於", "基於", "鑑於", "起因", "源於", "掀起", "掀", "讓",
                    "令", "後"]
ZH_LEAD_MARKERS = ["對此", "為此", "因此", "因而", "所以", "隨後", "隨即", "事後"]
_MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
_ANCHOR_NUM_RE = re.compile(r"(?<![\w$.,])(\d+(?:\.\d+)?)(?![\w.,]*\d)")


def _zh_sentences(text):
    return [x.strip() for x in re.split(r"[。！？；\n]", text or "") if x.strip()]


def _anchor_index(glossary, data):
    """英文名稱 → 中文（人名、機構、names_not_in_glossary），找因果句兩邊在中文的對應。"""
    idx = []
    for p in (glossary or {}).get("people", []):
        if p.get("en"):
            idx.append((p["en"], p["zh"]))
    for it in (glossary or {}).get("institutions", []):
        core = re.sub(r"\s*\(.*$", "", it.get("en", "")).strip()
        if len(core) >= 6 and core[:1].isupper():
            idx.append((core, it["zh"]))
    for n in listed_names(data):
        en, zh = str(n.get("en", "")).strip(), str(n.get("zh", "")).strip()
        if en and zh and looks_like_proper_name(en):
            idx.append((en, zh))
    return idx


def _anchors(part, idx):
    """一段英文裡能在中文找到的錨點：人名、機構（換成中文）與數字（金額、日期、時間除外，因為中英寫法不同）。"""
    found = set()
    for en, zh in idx:
        if re.search(r"\b" + re.escape(en) + r"\b", part):
            found.add(zh)
    p = re.sub(r"NT\$\s?[\d,.]+\s*(?:trillion|billion|million)?", "", part)
    p = re.sub(r"\b\d{1,2}\s+(?:%s)\b|\b(?:%s)\s+\d{1,2}\b" % (_MONTHS, _MONTHS), "", p)
    p = re.sub(r"\b\d{1,2}:\d{2}\b", "", p)
    for m in _ANCHOR_NUM_RE.finditer(p):
        if m.group(1) not in ("1", "2", "3"):
            found.add(m.group(1))
    return found


def causal_problems(data, entry, glossary):
    """英文用因果字眼（prompting、led to、in response to…）把兩件事連起來，中文卻沒有在同一句講這個因果，就退回。
    做法：因果字眼前後兩段各找錨點（人名、機構、數字）；中文要有一句同時含兩邊全部錨點、而且有因果字眼
    （導致、促使、引發、回應…），或後一句以「對此、因此」開頭接前一句。兩邊有一邊沒錨點、或中文根本找不到結果那一邊時，
    程式不判斷，交給 AI 對照檢查（12/11 午報：沈伯洋收逾 200 萬抖內 prompting 內政部開 13 次跨部會會議）。"""
    sents = _zh_sentences(entry.get("report") or "")
    idx = _anchor_index(glossary, data)
    texts = [str(data.get(k, "")) for k in TEXT_FIELDS]
    texts += [str(f.get("summary", "")) for f in (data.get("framing") or []) if isinstance(f, dict)]
    bad = []
    for t in texts:
        for s in re.split(r"(?<=[.!?])\s+", t):
            m = CAUSAL_RE.search(s)
            if not m:
                continue
            a1, a2 = _anchors(s[:m.start()], idx), _anchors(s[m.end():], idx)
            if not a1 or not a2:
                continue
            ok, seen = False, False
            for i, z in enumerate(sents):
                h1, h2 = all(x in z for x in a1), all(x in z for x in a2)
                if h2:
                    seen = True
                if h1 and h2 and any(k in z for k in ZH_CAUSE_MARKERS):
                    ok = True
                    break
                lead = z.lstrip("-•*# ").lstrip("🏛️🟦🟩🟨⬜️ ")
                if (h1 or h2) and i > 0 and lead.startswith(tuple(ZH_LEAD_MARKERS)):
                    prev = sents[i - 1]
                    if (h1 and all(x in prev for x in a2)) or (h2 and all(x in prev for x in a1)):
                        ok = True
                        break
            if seen and not ok:
                bad.append(f"「{s.strip()[:160]}」")
    if not bad:
        return []
    return ["中文沒有講的因果關係：" + "；".join(bad)
            + "（中文只是分別列出兩件事，英文不可用 prompting、led to、in response to 等字眼連起來；請分開寫成兩件事）"]


def homonym_problems(data, entry, glossary):
    """同音不同人（12/11 晚報：許宇甄寫成前立委許毓仁的 Hsu Yu-jen）。
    英文出現對照表上某人的英文名，中文（報告與標題）卻沒有這個人 → 退回（讀者會以為是另一個人，而且補不到正確的中文名）。
    v5.4：names_not_in_glossary 的英文名剛好是對照表上另一個人的寫法：
      - 列的中文名在中文報告裡 → 只提醒（name_warnings），程式會在後面補這個人自己的中文名，讀者看得出是誰
      - 列的中文名不在中文報告裡 → 退回（看不出這是誰，補上去的中文名也可能是錯的）"""
    if not glossary:
        return []
    zh_by_en = {}
    for p in glossary.get("people", []):
        if p.get("en"):
            zh_by_en.setdefault(p["en"], set()).add(p["zh"])
    zh_all = zh_text(entry)
    bad = []
    listed = set()
    for n in listed_names(data):
        en, zh = str(n.get("en", "")).strip(), str(n.get("zh", "")).strip()
        if zh and zh in zh_all:
            listed.add(en)
        elif en in zh_by_en and zh not in zh_by_en[en]:
            bad.append(f"{en} 是對照表上{'、'.join(sorted(zh_by_en[en]))}的寫法，這裡列的中文名「{zh}」中文報告裡卻沒有")
    blob = " ".join([str(data.get(k, "")) for k in TEXT_FIELDS]
                    + [str(f.get("summary", "")) for f in (data.get("framing") or []) if isinstance(f, dict)])
    for en, zhs in zh_by_en.items():
        if en in zh_all or en in listed or not re.search(r"\b" + re.escape(en) + r"\b", blob):
            continue
        if not any(z in zh_all for z in zhs):
            bad.append(f"英文寫了 {en}（{'、'.join(sorted(zhs))}），中文卻沒有這個人")
    if not bad:
        return []
    return ["人名對錯人：" + "；".join(bad) + "（同音或拼法相近的不同人，請照中文的人名、用對照表該人的寫法）"]


def pinyin_names(data, people):
    """台灣人名用了中國大陸拼音（12/7 午報 Qin Huizhu；12/9 午報 Li Ming-xuan）。
    v5.4 起只列為提醒，不退回：程式會在人名後面補中文名，讀者看得出是誰。"""
    if not isinstance(data, dict) or people is None:
        return []
    parts = [str(data.get(k, "")) for k in TEXT_FIELDS]
    parts += [str(f.get("summary", "")) for f in (data.get("framing") or []) if isinstance(f, dict)]
    parts += [json.dumps(data.get("context_notes", []), ensure_ascii=False)]
    parts += [str(n.get("en", "")) for n in data.get("names_not_in_glossary", []) if isinstance(n, dict)]
    all_text = " ".join(parts)
    prc = {str(n.get("en", "")).strip() for n in listed_names(data) if str(n.get("origin", "")).upper() == "PRC"}
    found = {f"{a} {b}" for a, b in PINYIN_NAME_RE.findall(all_text)
             if is_pinyin_given(b)
             and (a in PINYIN_SURNAMES or (a in SURNAMES and PINYIN_GIVEN_RE.search(b)))
             and f"{a} {b}" not in people and f"{a} {b}" not in prc}
    # 有連字號的名字也查：x、q、z、c（不接 h）開頭的音節只會出現在漢語拼音，威妥瑪式寫成 hs、ch、ts、tz
    found |= {f"{a} {b}" for a, b in NAME_RE.findall(all_text)
              if (a in SURNAMES or a in PINYIN_SURNAMES)
              and all(len(x) <= 6 for x in b.split("-"))
              and any(re.match(r"(?:x|q|z|c(?!h))", x) for x in b.lower().split("-"))
              and f"{a} {b}" not in people and f"{a} {b}" not in prc}
    return sorted(found)


def name_warnings(data, people, glossary=None):
    """v5.4：人名拼法的問題只提醒、不退回（使用者 12/12 決定放寬；程式在人名後面補中文名）。"""
    warns = []
    py = pinyin_names(data, people)
    if py:
        warns.append("台灣人名可能用了中國大陸拼音：" + "、".join(py))
    if glossary:
        zh_by_en = {}
        for p in glossary.get("people", []):
            if p.get("en"):
                zh_by_en.setdefault(p["en"], set()).add(p["zh"])
        same = [f"{str(n.get('en', '')).strip()}（{str(n.get('zh', '')).strip()}，對照表上是{'、'.join(sorted(zh_by_en[str(n.get('en', '')).strip()]))}）"
                for n in listed_names(data)
                if str(n.get("en", "")).strip() in zh_by_en and str(n.get("zh", "")).strip()
                and str(n.get("zh", "")).strip() not in zh_by_en[str(n.get("en", "")).strip()]]
        if same:
            warns.append("英文名和對照表上另一個人一樣：" + "、".join(same))
    return warns


def validate(data, numbers=None, people=None, entry=None, glossary=None):
    """回傳問題清單；空清單＝通過。numbers：number_table() 的結果；people：對照表上的英文人名；
    entry、glossary：有給的話，加做 v5 的檢查（拼音人名、背景說明塞進正文、網路民調、checks 規則）。"""
    problems = []
    if not isinstance(data, dict):
        return ["輸出不是 JSON 物件"]
    for k in TEXT_FIELDS:
        v = data.get(k)
        if not isinstance(v, str) or len(v.strip()) < 10:
            problems.append(f"欄位 {k} 缺少或太短")
        elif len(v) > FIELD_LIMITS[k]:
            problems.append(f"欄位 {k} 太長（{len(v)} 字元，上限 {FIELD_LIMITS[k]}）")
    framing = data.get("framing")
    if not isinstance(framing, list) or len(framing) < 2:
        problems.append("framing 至少要有兩個陣營")
    else:
        camps = {f.get("camp") for f in framing if isinstance(f, dict)}
        if not {"blue", "green"} <= camps:
            problems.append("framing 要同時有 blue 與 green")
        for f in framing:
            if not isinstance(f, dict) or not str(f.get("summary", "")).strip():
                problems.append("framing 有一項缺少 summary")
                break
    english_parts = [str(data.get(k, "")) for k in TEXT_FIELDS]
    # 媒體名稱另外過濾（clean() 只留允許的英文名稱），不因為 AI 寫了中文媒體名就整份退回
    english_parts += [str(f.get("summary", "")) for f in (framing or []) if isinstance(f, dict)]
    english_parts += [json.dumps(data.get("context_notes", []), ensure_ascii=False)]
    english_parts += [str(n.get("en", "")) for n in data.get("names_not_in_glossary", []) if isinstance(n, dict)]
    found = sorted(set(CJK_RE.findall(strip_allowed_zh("".join(english_parts[1:]), data) + english_parts[0])))
    if found:
        problems.append("英文欄位出現中文字：" + "".join(found[:20]))
    odd = odd_letters(strip_allowed_zh(" ".join(english_parts), data))
    if odd:
        problems.append("英文欄位出現特殊字母（不是一般英文字母，可能是拼錯的人名）：" + "".join(odd[:20])
                        + "（請全部用一般英文字母 a–z 重寫）")

    all_text = " ".join(english_parts)
    if numbers is not None:
        allowed = [v for _, _, v in numbers]
        wrong = []
        for m in EN_MONEY_RE.finditer(all_text):
            v = float(m.group(1).replace(",", "")) * EN_SCALE[m.group(2).lower()]
            if not any(abs(v - a) <= a * 0.006 for a in allowed):
                wrong.append(m.group(0))
        if wrong:
            table = "；".join(f"{zh}＝NT${en}" for zh, en, _ in numbers if _ >= 1e6) or "無"
            problems.append("金額與原文對不上：" + "、".join(sorted(set(wrong))) + f"（正確換算：{table}）")
        if re.search(r"US\$", all_text):
            problems.append("不要換算成美元（US$）")
    if people is not None:
        listed = {str(n.get("en", "")).strip() for n in data.get("names_not_in_glossary", []) if isinstance(n, dict)}
        unknown = sorted({f"{a} {b}" for a, b in NAME_RE.findall(all_text)
                          if a in SURNAMES and f"{a} {b}" not in people and f"{a} {b}" not in listed})
        if unknown:
            problems.append("人名不在對照表、也沒列進 names_not_in_glossary：" + "、".join(unknown)
                            + "（對照表有的人請照抄拼法；沒有的人要列進 names_not_in_glossary）")
    if entry is not None and glossary is not None:
        zh_all = zh_text(entry)
        body = " ".join([str(data.get(k, "")) for k in TEXT_FIELDS]
                        + [str(f.get("summary", "")) for f in (framing or []) if isinstance(f, dict)])
        pasted = [p for p in background_predicates(glossary) if p.lower() in body.lower()]
        if pasted:
            problems.append("把背景說明整段塞進正文：" + "；".join(pasted)
                            + "（正文只能用短稱，例如 the opposition Taiwan People's Party (TPP)；完整句子放 context_notes）")
        if not has_online_poll(entry, glossary) and re.search(r"self-selected|online poll|not a representative|unrepresentative", all_text, re.I):
            problems.append("中文沒有提到網路民調，英文卻說民調是自選樣本或網路民調（12/5 晚報把電話民調寫成網路民調）")
        for c in glossary.get("checks", []):
            if any(z in zh_all for z in c.get("zh_any", [])) and not any(z in zh_all for z in c.get("zh_none", [])):
                m = re.search(c["en_forbid"], all_text, re.I)
                if m:
                    problems.append(f"寫法不對：「{m.group(0)}」——{c['message']}")
        problems += party_organ_problems(entry, all_text)
        problems += foreign_name_problems(data, entry, glossary)
        problems += framing_camp_problems(data, entry)
        problems += homonym_problems(data, entry, glossary)
        problems += causal_problems(data, entry, glossary)
        problems += role_problems_en(all_text, glossary, load_roles())
    romanized = sorted({w for w in ROMANIZED_RE.findall(all_text) if w not in ENGLISH_HYPHEN_OK})
    if romanized:
        problems.append("看起來是把中文詞音譯：" + "、".join(romanized) + "（請意譯；對照表有的照對照表寫）")
    biased = sorted({m.group(0).lower() for f in (framing or []) if isinstance(f, dict)
                     for m in EVALUATIVE_RE.finditer(str(f.get("summary", "")))})
    if biased:
        problems.append("framing 用了評價字眼：" + "、".join(biased) + "（只描述強調什麼，不評價）")
    return problems


def cap(text):
    t = (text or "").strip()
    return t[:1].upper() + t[1:] if t else t


def fix_framing_summary(text):
    return cap(FRAMING_LEAD_RE.sub("", (text or "").strip()))


def fix_missed(text):
    t = MISSED_LEAD_RE.sub("", text.strip())
    return t[:1].upper() + t[1:] if t else text.strip()


def fix_note(note):
    n = str(note).strip()
    if not n:
        return ""
    n = n[:1].upper() + n[1:]
    return n if n.endswith((".", "!", "?")) else n + "."


SMALL_WORDS = {"a", "an", "the", "and", "but", "or", "nor", "for", "so", "yet", "as", "at", "by", "in", "of", "on", "to",
               "up", "via", "vs", "per", "with", "from", "into", "over", "amid"}
# 已大寫的小字要改回小寫的（v5.2）。up 不改：常是片語動詞的一部分（Steps Up、Ramps Up）
LOWER_SMALL_WORDS = SMALL_WORDS - {"up"}


def title_case(text):
    """標題每字大寫（12/6、12/7 有三期標題全小寫）。已大寫的字（KMT、NT$、Chiang Wan-an）不動。
    v5.2：非開頭、非結尾的小字（and、to、for…）改回小寫（12/8 To、For，12/9 And）；冒號後面算開頭；全大寫縮寫不動。"""
    words = (text or "").strip().split(" ")
    out = []
    for i, w in enumerate(words):
        if not w:
            out.append(w)
            continue
        core = w.lstrip("'\"‘“(")
        lead = w[:len(w) - len(core)]
        bare = core.strip(",:;.!?'\"’”)")
        first = i == 0 or (out and out[-1].endswith((":", "—", "–")))
        last = i == len(words) - 1
        acronym = len(bare) > 1 and bare.isupper()
        if not first and not last and not acronym and bare.lower() in LOWER_SMALL_WORDS and core[:1].isupper():
            core = core[:1].lower() + core[1:]
        elif core[:1].islower() and (first or last or bare.lower() not in SMALL_WORDS):
            core = core[:1].upper() + core[1:]
        out.append(lead + core)
    return " ".join(out)


def glossary_people_pairs(entry, glossary):
    """v5.4：這一期中文有出現的對照表人物 → [{"en", "zh"}]，讓程式也幫他們補中文名。"""
    if not entry or not glossary:
        return []
    zh_all = zh_text(entry)
    return [{"en": p["en"], "zh": p["zh"]} for p in glossary.get("people", [])
            if p.get("en") and p.get("zh") and p["zh"] in zh_all]


def add_zh_names(out, data, extra=None, zh_all=None):
    """正文第一次出現時補上中文名，例 Lin Chia-hsing (林家興)。標題不加。
    v5.4：對照表上的人（extra）也補，例 Cho Jung-tai (卓榮泰)；names_not_in_glossary 先處理。
    有給 zh_all（中文報告＋標題）時，只補中文裡真的有的名字，不把 AI 寫錯的中文名補上去。"""
    fixes = []
    order = [k for k in TEXT_FIELDS if k != "headline"]
    seen = set()
    for n in listed_names(data) + list(extra or []):
        en, zh = str(n.get("en", "")).strip(), str(n.get("zh", "")).strip()
        if en in seen or (zh_all is not None and zh and zh not in zh_all):
            continue
        seen.add(en)
        if not en or not zh or CJK_RE.search(en):
            continue
        # 身分描述（v5.2，例 a Japanese scholar）可能出現在句首變成大寫，所以不分大小寫
        flags = re.I if en[:1].islower() else 0
        # 前後不可以接連字號：Huang Jen（黃仁）不可以配到 Huang Jen-hsun（黃仁勳）
        pat = re.compile(r"(?<!-)\b" + re.escape(en) + r"\b(?!-\w)(?!\s*[（(]" + re.escape(zh) + r")", flags)
        if any(f"{en} ({zh})".lower() in out[k].lower() or f"{en}（{zh}）" in out[k] for k in order):
            continue
        targets = [("field", k) for k in order] + [("framing", i) for i in range(len(out.get("framing", [])))]
        # 先找不是所有格的地方（Lai Ching-te (賴清德) said 比 Lai Ching-te (賴清德)'s 好讀），都沒有才補在所有格
        no_poss = re.compile(pat.pattern + r"(?!['’]s\b)", flags)
        for p in (no_poss, pat):
            done = False
            for kind, k in targets:
                text = out[k] if kind == "field" else out["framing"][k]["summary"]
                if p.search(text):
                    new = p.sub(lambda m: f"{m.group(0)} ({zh})", text, count=1)
                    if kind == "field":
                        out[k] = new
                    else:
                        out["framing"][k]["summary"] = new
                    fixes.append(f"{en} 補上 ({zh})")
                    done = True
                    break
            if done:
                break
    return fixes


def fix_context_notes(notes, glossary):
    """背景說明換成對照表的完整句子（12/5–12/7：AI 寫成片語或文法不通，例 The Legislative Yuan, Taiwan's legislature.）。"""
    if not glossary:
        return notes
    full = [note for _, note, _ in _bg_items(glossary) if note]
    out = []
    for n in notes:
        head = " ".join(re.findall(r"[A-Za-z']+", n)[:3]).lower()
        hit = next((f for f in full if " ".join(re.findall(r"[A-Za-z']+", f)[:3]).lower() == head), None)
        out.append(hit or n)
    return list(dict.fromkeys(out))


def clean(data, allowed_outlet_names=None, glossary=None, entry=None):
    out = {k: cap(data[k]) for k in TEXT_FIELDS}
    out["headline"] = title_case(out["headline"])
    out["missed_if_blue_only"] = fix_missed(out["missed_if_blue_only"])
    out["missed_if_green_only"] = fix_missed(out["missed_if_green_only"])

    def keep(o, camp):
        o = str(o).strip()
        if CJK_RE.search(o):
            return False
        if allowed_outlet_names is None:
            return True
        # 只留這一期有出現、而且媒體光譜立場和這一組相同的媒體（12/4 試產時鏡週刊被放進中立組）
        return allowed_outlet_names.get(o) == camp

    out["framing"] = [
        {"camp": f.get("camp"), "outlets": list(dict.fromkeys(str(o).strip() for o in (f.get("outlets") or [])
                                                              if keep(o, f.get("camp"))))[:6],
         "summary": fix_framing_summary(str(f.get("summary", "")))}
        for f in data.get("framing", []) if isinstance(f, dict) and f.get("camp") in ("blue", "green", "white", "neutral")
    ]
    order = {c: i for i, c in enumerate(CAMP_ORDER)}
    out["framing"].sort(key=lambda f: order.get(f["camp"], 9))
    out["context_notes"] = fix_context_notes(
        [fix_note(n) for n in (data.get("context_notes") or []) if len(str(n).strip()) >= 20], glossary)[:2]
    out["names_to_check"] = [
        {"zh": str(n.get("zh", "")).strip(), "en": str(n.get("en", "")).strip(),
         "type": str(n.get("type", "")).strip(), "origin": str(n.get("origin", "")).strip()}
        for n in (data.get("names_not_in_glossary") or []) if isinstance(n, dict) and n.get("en")
    ][:10]
    out["_zh_added"] = add_zh_names(out, data, glossary_people_pairs(entry, glossary),
                                    zh_text(entry) if entry else None)
    return out


REVIEW_ON = (os.environ.get("ENGLISH_REVIEW") or "on").strip().lower() != "off"


def check_scores(scores):
    """分項超過滿分或加總對不上時，不顯示分項（12/6 早報中文報告寫成 30/25）。回傳 (scores, 是否拿掉分項)。"""
    parts = scores.get("parts") or []
    if not parts:
        return scores, False
    bad = any(p["got"] > p["max"] for p in parts) or (
        scores.get("score") is not None and len(parts) == 4 and sum(p["got"] for p in parts) != scores["score"])
    if bad:
        return {"score": scores.get("score"), "parts": []}, True
    return scores, False


def build_review_prompt(entry, data):
    english = {k: data.get(k) for k in TEXT_FIELDS}
    english["framing"] = [{"camp": f.get("camp"), "summary": f.get("summary")} for f in data.get("framing") or [] if isinstance(f, dict)]
    english["context_notes"] = data.get("context_notes") or []
    src = field_sources(entry)
    return f"""You are a fact-checker. Compare an English news brief with the Chinese analysis it was translated from.
List ONLY material errors in the English:
1. It contradicts the Chinese or reverses its meaning (for example, a referendum to scrap the "nuclear-free homeland" policy described as an "anti-nuclear referendum").
2. A wrong person, role, title, party or camp (for example, "deputy mayor" written as "mayor").
3. A wrong number, date or time.
4. Something the Chinese presents as alleged, disputed or unverified is stated as fact.
5. A fact, number, date or motive that is not in the Chinese analysis or its headline list.
6. A "missed_if_blue_only", "missed_if_green_only" or "nobody_explained" field that does not restate its own Chinese source paragraph (listed below), for example content moved from another paragraph.
7. A party body (central standing committee, central executive committee, legislative caucus) or a party spokesperson attributed to a different party than in the Chinese (for example, the Chinese says 民進黨中常會 but the English says "KMT Central Standing Committee"). Check every party body and spokesperson in the English one by one.
8. A person (Taiwanese or non-Taiwanese person) given a name that is not the person named in the Chinese (for example, the Chinese names 小笠原欣幸 but the English gives a different name, or the Chinese names legislator 許宇甄 but the English uses the name of a different person). Check every name in the English one by one, including American and European names. Only report a name that clearly refers to a different person; the program adds the Chinese name in brackets after every person's name, so a different or unusual romanisation of a Chinese name (Taiwanese or PRC) is not an error.
9. One person's statement or action presented as that of a whole party, "opposition legislators", "critics" or most people; criticisms by different people, or aimed at different targets, merged into one; or a person the Chinese names as the proposer replaced by a vague group (for example "party figures").
10. A cause, purpose or time order that the Chinese does not state: words such as "prompting", "led to", "resulting in", "in response to", "because of", "after" or "following" linking two facts that the Chinese only lists separately (for example, the Chinese says a ministry has held 13 meetings, but the English says a legislator's donations prompted the ministry to hold 13 meetings).
Do NOT report: omitted minor details, style, word choice, the romanisation or spelling of Chinese names (Wade-Giles, pinyin or anything else), or anything you are unsure about.
"english" must be an exact quote from the English brief.
Return JSON: {{"issues": [{{"field": "...", "english": "exact quote", "problem": "short explanation"}}]}}. Return {{"issues": []}} if there are no material errors.

VERIFIED CURRENT ROLES (a title in the English that conflicts with this list is an error of type 2, for example calling a former party chair the current chair)
{roles_context_en(entry, load_json(GLOSSARY_FILE, {}) or {}, load_roles())}

CHINESE SOURCE PARAGRAPHS FOR THE THREE FIELDS
{json.dumps(src, ensure_ascii=False, indent=1)}

CHINESE ANALYSIS
{entry.get('report', '')}

HEADLINE LIST
{chr(10).join('- ' + a.get('title', '') for a in entry.get('sources', []))}

ENGLISH BRIEF
{json.dumps(english, ensure_ascii=False, indent=1)}
"""


def review(entry, data, log):
    """英文對照中文的 AI 檢查。回傳問題清單（空＝沒問題）；呼叫失敗時回傳 None（不擋產出，記在紀錄）。"""
    log["review_calls"] += 1
    try:
        raw, usage = call_gemini(build_review_prompt(entry, data), thinking=REVIEW_THINKING_BUDGET,
                                 max_tokens=REVIEW_MAX_OUTPUT_TOKENS)
    except Exception as e:
        log["review_errors"].append(f"{type(e).__name__}: {str(e)[:120]}")
        return None
    log["tokens_in"] += int(usage.get("promptTokenCount") or 0)
    log["tokens_out"] += int(usage.get("candidatesTokenCount") or 0) + int(usage.get("thoughtsTokenCount") or 0)
    try:
        issues = parse_json_loose(raw).get("issues") or []
    except Exception as e:
        log["review_errors"].append(f"檢查結果無法解析：{e}")
        return None
    blob = json.dumps({k: data.get(k) for k in TEXT_FIELDS + ["framing", "context_notes"]}, ensure_ascii=False)
    real = []
    for it in issues:
        if not isinstance(it, dict):
            continue
        quote = str(it.get("english", "")).strip().strip('"')
        # 引用的英文必須真的在英文版裡，避免檢查的 AI 憑空挑錯
        if len(quote) >= 4 and quote in blob:
            real.append(f"[{it.get('field', '')}] 「{quote}」：{str(it.get('problem', '')).strip()}")
    return real


def generate(entry, glossary, outlets):
    """回傳 (英文版內容, 紀錄)。3 次都沒通過程式檢查就回傳 (None, 紀錄)；
    程式檢查通過、只剩 AI 對照檢查意見的最後一版，存檔但標成 flagged（網站不顯示）。"""
    basis = basis_of(entry)
    scores, parts_dropped = check_scores(extract_scores(entry.get("report", "")))
    caution = (entry.get("consistency") or {}).get("status") == "flagged"
    prompt = build_prompt(entry, glossary, outlets, basis, scores, caution)
    numbers = number_table(entry)
    people = allowed_people(glossary)
    outlet_names = allowed_outlets(entry, outlets)
    present = entry_people(entry, glossary)
    log = {"calls": 0, "review_calls": 0, "tokens_in": 0, "tokens_out": 0, "problems": [], "autofix": [],
           "review_errors": [], "review": "off" if not REVIEW_ON else "", "parts_dropped": parts_dropped}
    feedback = ""
    all_problems = []
    flagged = None  # (data, issues)：程式檢查通過、只剩 AI 對照意見的最新一版
    for _ in range(MAX_ATTEMPTS):
        log["calls"] += 1
        raw, usage = call_gemini(prompt + feedback)
        log["tokens_in"] += int(usage.get("promptTokenCount") or 0)
        log["tokens_out"] += int(usage.get("candidatesTokenCount") or 0) + int(usage.get("thoughtsTokenCount") or 0)
        try:
            data = parse_json_loose(raw)
            fixes = normalize_letters(data) + autofix_listed(data, glossary) + autofix(data, present, people)
            if fixes:
                log["autofix"] += fixes
                print("🔧 自動修正：" + "；".join(fixes))
            problems = validate(data, numbers, people, entry, glossary)
        except Exception as e:
            data, problems = None, [f"JSON 解析失敗：{e}"]
        review_status = "off"
        if not problems and REVIEW_ON:
            issues = review(entry, data, log)
            if issues is None:
                review_status = "error"
            elif issues:
                review_status = "flagged"
                flagged = (data, issues)
                problems = ["AI 對照檢查：" + x for x in issues]
            else:
                review_status = "ok"
        if not problems:
            log["review"] = review_status
            log["name_warnings"] = name_warnings(data, people, glossary)
            return build_item(entry, data, outlet_names, glossary, scores, basis, outlets, caution,
                              {"status": review_status, "issues": []}), log
        log["problems"].append(problems)
        print("⚠️ 英文版檢查未通過：" + "；".join(problems))
        # 累積所有退回原因，避免改了一個又冒出之前的問題（12/4 主流程實測：第 2 次修好人名卻用了 objectively）
        all_problems += [p for p in problems if p not in all_problems]
        feedback = ("\n\nYOUR PREVIOUS ANSWERS WERE REJECTED. Output the complete JSON again and avoid ALL of these problems:\n- "
                    + "\n- ".join(all_problems))
    if flagged and log["problems"] and all(p.startswith("AI 對照檢查：") for p in log["problems"][-1]):
        data, issues = flagged
        log["review"] = "flagged"
        log["name_warnings"] = name_warnings(data, people, glossary)
        return build_item(entry, data, outlet_names, glossary, scores, basis, outlets, caution,
                          {"status": "flagged", "issues": issues}), log
    return None, log


def build_item(entry, data, outlet_names, glossary, scores, basis, outlets, caution, review_result):
    body = clean(data, outlet_names, glossary, entry)
    zh_added = body.pop("_zh_added", [])
    return {
        "id": entry["id"],
        "date_str": entry.get("date_str", ""),
        "period": entry.get("period", ""),
        "period_en": PERIOD_EN.get(entry.get("period", ""), ""),
        "topic_zh": entry.get("topic", ""),
        **body,
        "reliability": {"score": scores["score"], "parts": scores["parts"]},
        "coverage": coverage_of(entry, outlets),
        "basis": basis,
        "links": pick_links(entry, outlets),
        "caution": ("Our automated check flagged a possible inconsistency in who said what in the "
                    "underlying analysis; treat attributed remarks with care.") if caution else "",
        "ai_disclosure": AI_DISCLOSURE,
        "review": review_result,
        "zh_names_added": zh_added,
        "model": MODEL,
        "glossary_version": glossary.get("version", ""),
        "generated_at": datetime.now(TW_TZ).strftime("%Y-%m-%d %H:%M"),
    }


# ==========================================
# 顯示成 Markdown（Summary 預覽；之後網站與電子報也用同一套內容）
# ==========================================
def fmt_date(date_str):
    try:
        d = datetime.strptime(date_str[:10], "%Y-%m-%d")
        return f"{d:%A} {d.day} {d:%B %Y}"
    except Exception:
        return date_str


def render_markdown(item):
    cov = item["coverage"]
    mix = ", ".join(f"{CAMP_EN[c]} {n}" for c, n in cov["counts"].items() if n)
    rel = item["reliability"]
    lines = [
        f"## {item['headline']}",
        f"*{fmt_date(item['date_str'])} · {item['period_en']} · {cov['total']} articles scanned*",
        "",
        f"> {item['basis']['note']} {item['ai_disclosure']}",
    ]
    if item.get("caution"):
        lines += ["", f"> ⚠️ {item['caution']}"]
    if (item.get("review") or {}).get("status") == "flagged":
        lines += ["", "> ⚠️ (Internal) The automated cross-check still found possible errors; this edition is held back from the website."]
    lines += ["", f"**What all sides report:** {item['what_all_sides_report']}", ""]
    for f in item["framing"]:
        outlets = f" ({', '.join(f['outlets'])})" if f["outlets"] else ""
        lines.append(f"**{CAMP_EN[f['camp']].capitalize()} outlets{outlets}:** {f['summary']}")
        lines.append("")
    lines += [
        f"**If you only read blue-leaning media, you missed:** {item['missed_if_blue_only']}",
        "",
        f"**If you only read green-leaning media, you missed:** {item['missed_if_green_only']}",
        "",
        f"**What nobody explained:** {item['nobody_explained']}",
        "",
        f"**Source trail:** {item['source_trail']}",
        "",
    ]
    if rel["score"] is not None:
        parts = " · ".join(f"{p['name']} {p['got']}/{p['max']}" for p in rel["parts"])
        lines.append(f"**Reliability:** {rel['score']}/100. " + (f"{parts}. " if parts else "") + item["reliability_verdict"])
    else:
        lines.append(f"**Reliability:** {item['reliability_verdict']}")
    lines += ["", f"**Coverage mix:** {cov['total']} articles. {mix}."]
    if item.get("context_notes"):
        lines += ["", "**Background:** " + " ".join(item["context_notes"])]
    if item.get("links"):
        lines += ["", "**Read the originals (in Chinese):**"]
        lines += [f"- {l['outlet']} ({CAMP_EN[l['camp']]}): [{l['title_zh']}]({l['url']})" for l in item["links"]]
    return "\n".join(lines)


# ==========================================
# 主程式
# ==========================================
def run(argv):
    mode = (os.environ.get("ENGLISH_EDITION") or "off").strip().lower()
    entry_id = None
    dry_run = "--dry-run" in argv
    force = "--force" in argv
    if "--entry" in argv:
        i = argv.index("--entry")
        if i + 1 >= len(argv):
            raise SystemExit("用法：--entry <期別id>")
        entry_id = argv[i + 1]

    if entry_id is None and mode not in ("preview", "on"):
        write_summary([f"### 英文版：略過（ENGLISH_EDITION = {mode or 'off'}）"])
        return 0
    if not API_KEY:
        write_summary(["### 英文版：略過（沒有 GEMINI_API_KEY）"])
        return 0

    history = load_json(DATA_FILE, [])
    if not history:
        write_summary(["### 英文版：略過（news_history.json 沒有資料）"])
        return 0
    if entry_id:
        matches = [e for e in history if e.get("id") == entry_id]
        if not matches:
            write_summary([f"### 英文版：找不到期別 {entry_id}"])
            return 0
        entry = matches[0]
    else:
        entry = history[0]

    en_history = load_json(EN_FILE, [])
    if not force and not dry_run and any(x.get("id") == entry["id"] for x in en_history):
        write_summary([f"### 英文版：{entry['id']} 已經有英文版，略過"])
        return 0

    rules = load_json(RULES_FILE, None)
    glossary = load_json(GLOSSARY_FILE, None)
    if rules is None or glossary is None:
        write_summary(["### 英文版：略過（缺少 media_spectrum.json 或 glossary_en.json）"])
        return 0
    outlets = Outlets(rules, glossary)

    item, log = generate(entry, glossary, outlets)
    cost_note = (f"Gemini 呼叫 {log['calls'] + log.get('review_calls', 0)} 次（產生 {log['calls']}、對照檢查 {log.get('review_calls', 0)}）；"
                 f"輸入 {log['tokens_in']:,} tokens、輸出（含思考）{log['tokens_out']:,} tokens")
    if log.get("autofix"):
        cost_note += "；程式自動修正：" + "、".join(log["autofix"])
    if item is None:
        write_summary([f"### ⚠️ 英文版：{entry['id']} {log['calls']} 次都沒通過檢查，這期不產生",
                       f"- {cost_note}",
                       *[f"- 第 {i + 1} 次：{'；'.join(p)}" for i, p in enumerate(log["problems"])]])
        return 0

    if not dry_run:
        en_history = [x for x in en_history if x.get("id") != item["id"]]
        en_history.append(item)
        en_history.sort(key=lambda x: x.get("id", ""), reverse=True)
        en_history = en_history[:MAX_EN_ENTRIES]
        tmp = EN_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(en_history, f, ensure_ascii=False, indent=1)
        os.replace(tmp, EN_FILE)

    status = "試產（不寫入）" if dry_run else f"已寫入 news_history_en.json（共 {len(en_history)} 期）"
    names = "、".join(f"{n['zh']}＝{n['en']}" for n in item["names_to_check"]) or "無"
    rv = item.get("review", {})
    review_line = {"ok": "AI 對照檢查：沒有發現問題",
                   "off": "AI 對照檢查：關閉（ENGLISH_REVIEW=off）",
                   "error": "AI 對照檢查：呼叫失敗，這期沒有檢查（" + "；".join(log.get("review_errors", [])[:2]) + "）",
                   "flagged": "⚠️ AI 對照檢查 3 次都還有意見：這期存檔但網站不顯示，請人工看"}.get(rv.get("status"), "AI 對照檢查：－")
    extra = []
    if rv.get("status") == "flagged":
        extra += [f"  - {x}" for x in rv.get("issues", [])]
    if log.get("parts_dropped"):
        extra.append("- 中文報告的可靠度分項超過滿分或加總不符，英文版只顯示總分")
    if item.get("zh_names_added"):
        extra.append("- 補上中文名：" + "、".join(item["zh_names_added"]))
    if log.get("name_warnings"):
        extra.append("- 人名提醒（v5.4 起不退回，人名後面已補中文名）：" + "；".join(log["name_warnings"]))
    write_summary([
        f"### 🇬🇧 英文版：{entry['id']} {entry.get('topic', '')}｜{status}",
        f"- {cost_note}",
        *[f"- 第 {i + 1} 次被退回：{'；'.join(p)}" for i, p in enumerate(log["problems"])],
        f"- {review_line}",
        *extra,
        f"- 對照表沒有、要人工核對的人名：{names}",
        "",
        "<details><summary>英文版預覽</summary>",
        "",
        render_markdown(item),
        "",
        "</details>",
    ])
    return 0


def main():
    try:
        return run(sys.argv[1:])
    except SystemExit:
        raise
    except Exception as e:
        # 英文版出錯不影響中文報告與 Threads
        write_summary([f"### ⚠️ 英文版產生失敗：{type(e).__name__}: {str(e)[:300]}"])
        return 0


if __name__ == "__main__":
    sys.exit(main())
