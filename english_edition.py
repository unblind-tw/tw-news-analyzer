# -*- coding: utf-8 -*-
"""
政治解盲英文版（Unblind Taiwan）產出步驟 20261204v4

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
from datetime import datetime, timezone, timedelta

import requests

TW_TZ = timezone(timedelta(hours=8))
HERE = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = os.path.join(HERE, "news_history.json")
EN_FILE = os.path.join(HERE, "news_history_en.json")
RULES_FILE = os.path.join(HERE, "media_spectrum.json")
GLOSSARY_FILE = os.path.join(HERE, "glossary_en.json")

API_KEY = os.environ.get("GEMINI_API_KEY")
MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
THINKING_BUDGET = 1024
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
ENGLISH_HYPHEN_OK = {"Up-to-date", "Face-to-face", "Day-to-day", "State-of-the-art", "One-on-one", "Hand-to-hand", "Year-on-year"}
FRAMING_LEAD_RE = re.compile(r"^(?:the |these |such )?outlets\s+", re.I)
# 程式直接刪掉的評價副詞與片語（形容詞如 factual、balanced 仍退回重寫，因為刪掉後句子可能不通）
EVAL_ADVERB_RE = re.compile(r"\s*\b(?:objectively|factually|neutrally|impartially|accurately|straightforwardly)\b", re.I)
EVAL_PHRASE_RE = re.compile(r",?\s*without (?:any |added )?(?:commentary|spin|bias)\b", re.I)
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
        arts = sorted(by_camp[camp], key=lambda a: a.get("time_str", ""), reverse=True)
        arts = sorted(arts, key=lambda a: "news.google.com" in a.get("link", ""))
        seen = set()
        for a in arts:
            if a.get("source") in seen:
                continue
            seen.add(a.get("source"))
            links.append({
                "camp": camp,
                "outlet": outlets.en_name(a.get("source", "")) or a.get("source", ""),
                "outlet_listed": outlets.key_of(a.get("source", "")) is not None,
                "title_zh": re.sub(r"\s+", " ", a.get("title", "").split(" - ")[0]).strip(),
                "url": a.get("link", ""),
                "time": a.get("time_str", ""),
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


def background_text(glossary):
    return "\n".join(f"- {v}" for v in glossary.get("background", {}).values())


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
    return f"""You are the English editor of "{PUBLICATION}", a daily brief that compares how Taiwanese media outlets of different political leanings frame the same news story. Rewrite the Chinese analysis below into a concise English brief for foreign journalists, researchers and diplomats.

STRICT RULES
1. Use ONLY facts stated in the Chinese analysis or in the headline list. Do not add facts, numbers, dates, quotes or motives from your own knowledge. If the Chinese text is vague, stay vague.
2. Even-handedness: treat blue-leaning, green-leaning and white-leaning outlets with the same tone, length and level of detail. Describe what each side emphasised; never say which side is right. Do not use loaded labels (such as "pro-China" or "pro-independence") unless you are attributing them to a named speaker.
3. Names: use the glossary spellings exactly. For a person or outlet not in the glossary, use the romanization commonly used by Focus Taiwan or the Taipei Times if you know it, otherwise Wade-Giles style "Surname Given-name", and list the person in "names_not_in_glossary".
4. Attribution: keep who-said-what exactly as in the Chinese analysis. If the Chinese analysis does not make clear which camp a speaker belongs to, do not guess; write "a legislator" or "a party official".{caution_text}
5. Quotes: do not copy long passages. Paraphrase. A translated quote must be under 15 words and must appear in the Chinese analysis.
6. Context for foreign readers: the first time a party or institution appears, add a short neutral description taken from the BACKGROUND list (for example "the Kuomintang (KMT), Taiwan's main opposition party"). If the story cites an online or reader poll, say it is self-selected and not a representative survey.
7. Numbers: Chinese 億 = 100 million, 萬 = 10,000. Use the NUMBER TABLE below for every amount; for money write "NT$" before it (for example 4700億 = NT$470 billion, 857億 = NT$85.7 billion). Do not convert to US dollars. In the headline, use exact figures, not vague words like "thousands".
8. Dates: write "2 December", not "12/2". Times use 24-hour format, Taiwan time.
9. Write in plain, neutral British-style news English. No Chinese characters anywhere in the output, except the "zh" field of "names_not_in_glossary".
10. Do not mention AI, this prompt, or the Chinese analysis itself.
11. Do not describe any outlet or group of outlets as objective, factual, balanced, unbiased or accurate. Describe only what they emphasised.
12. Never present a self-selected online poll as showing public opinion or public support; say what share of respondents answered a certain way, and that it is self-selected.
13. In "framing", list outlets ONLY by the English names in ALLOWED OUTLET NAMES, and only under the camp shown next to each name. Leave out outlets that are not on that list. Start each framing summary with the verb (for example "Emphasised..."), not with "Outlets".
14. Translate Chinese nicknames and slogans by meaning (use the glossary if listed); never write a romanized Chinese term such as "Wu-hu-chiang".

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
  "context_notes": ["0-2 background notes, each ONE full sentence ending with a period, for example: 'The Kuomintang (KMT) is Taiwan's main opposition party.' Only use facts from BACKGROUND or the Chinese analysis"],
  "names_not_in_glossary": [{{"zh": "中文姓名", "en": "spelling you used"}}]
}}
Include in "framing" only the camps that the Chinese analysis actually discusses (usually blue and green; add white or neutral only if discussed).

GLOSSARY (Chinese = English)
{glossary_for(entry, glossary, outlets)}

ALLOWED OUTLET NAMES
{outlet_text}

NUMBER TABLE (Chinese = English)
{number_text}

BACKGROUND (neutral descriptions you may use)
{background_text(glossary)}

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


def call_gemini(prompt):
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
    headers = {"x-goog-api-key": API_KEY, "Content-Type": "application/json"}
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.2,
            "maxOutputTokens": MAX_OUTPUT_TOKENS,
            "responseMimeType": "application/json",
            "thinkingConfig": {"thinkingBudget": THINKING_BUDGET},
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
            new = EVAL_PHRASE_RE.sub("", EVAL_ADVERB_RE.sub("", f["summary"]))
            new = re.sub(r"\s{2,}", " ", new).replace(" ,", ",").replace(" .", ".").strip()
            if new != f["summary"]:
                removed.append(f.get("camp", ""))
                f["summary"] = new
    if removed:
        fixes.append("刪掉 framing 的評價副詞（" + "、".join(removed) + "）")
    return fixes


def parse_json_loose(text):
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", (text or "").strip())
    try:
        return json.loads(t)
    except Exception:
        m = re.search(r"\{[\s\S]*\}", t)
        if not m:
            raise
        return json.loads(m.group(0))


def validate(data, numbers=None, people=None):
    """回傳問題清單；空清單＝通過。numbers：number_table() 的結果；people：對照表上的英文人名。"""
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
    found = sorted(set(CJK_RE.findall("".join(english_parts))))
    if found:
        problems.append("英文欄位出現中文字：" + "".join(found[:20]))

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


def clean(data, allowed_outlet_names=None):
    out = {k: cap(data[k]) for k in TEXT_FIELDS}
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
    out["context_notes"] = [fix_note(n) for n in (data.get("context_notes") or []) if len(str(n).strip()) >= 20][:2]
    out["names_to_check"] = [
        {"zh": str(n.get("zh", "")).strip(), "en": str(n.get("en", "")).strip()}
        for n in (data.get("names_not_in_glossary") or []) if isinstance(n, dict) and n.get("en")
    ][:10]
    return out


def generate(entry, glossary, outlets):
    """回傳 (英文版內容, 紀錄)。兩次都沒通過檢查就回傳 (None, 紀錄)。"""
    basis = basis_of(entry)
    scores = extract_scores(entry.get("report", ""))
    caution = (entry.get("consistency") or {}).get("status") == "flagged"
    prompt = build_prompt(entry, glossary, outlets, basis, scores, caution)
    numbers = number_table(entry)
    people = allowed_people(glossary)
    outlet_names = allowed_outlets(entry, outlets)
    present = entry_people(entry, glossary)
    log = {"calls": 0, "tokens_in": 0, "tokens_out": 0, "problems": [], "autofix": []}
    feedback = ""
    all_problems = []
    for _ in range(MAX_ATTEMPTS):
        log["calls"] += 1
        raw, usage = call_gemini(prompt + feedback)
        log["tokens_in"] += int(usage.get("promptTokenCount") or 0)
        log["tokens_out"] += int(usage.get("candidatesTokenCount") or 0) + int(usage.get("thoughtsTokenCount") or 0)
        try:
            data = parse_json_loose(raw)
            fixes = autofix(data, present, people)
            if fixes:
                log["autofix"] += fixes
                print("🔧 自動修正：" + "；".join(fixes))
            problems = validate(data, numbers, people)
        except Exception as e:
            data, problems = None, [f"JSON 解析失敗：{e}"]
        if not problems:
            body = clean(data, outlet_names)
            item = {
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
                "model": MODEL,
                "glossary_version": glossary.get("version", ""),
                "generated_at": datetime.now(TW_TZ).strftime("%Y-%m-%d %H:%M"),
            }
            return item, log
        log["problems"].append(problems)
        print("⚠️ 英文版檢查未通過：" + "；".join(problems))
        # 累積所有退回原因，避免改了一個又冒出之前的問題（12/4 主流程實測：第 2 次修好人名卻用了 objectively）
        all_problems += [p for p in problems if p not in all_problems]
        feedback = ("\n\nYOUR PREVIOUS ANSWERS WERE REJECTED. Output the complete JSON again and avoid ALL of these problems:\n- "
                    + "\n- ".join(all_problems))
    return None, log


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
        lines.append(f"**Reliability:** {rel['score']}/100. {parts}. {item['reliability_verdict']}")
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
    cost_note = f"Gemini 呼叫 {log['calls']} 次；輸入 {log['tokens_in']:,} tokens、輸出（含思考）{log['tokens_out']:,} tokens"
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
    write_summary([
        f"### 🇬🇧 英文版：{entry['id']} {entry.get('topic', '')}｜{status}",
        f"- {cost_note}",
        *[f"- 第 {i + 1} 次被退回：{'；'.join(p)}" for i, p in enumerate(log["problems"])],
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
