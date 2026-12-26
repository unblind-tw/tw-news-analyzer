# -*- coding: utf-8 -*-
"""盲點對照：報告說「某陣營的受眾看不到這件事」，但該陣營自己的標題、導言或摘錄其實寫了 → 找出來。

2026-12-26 稽核：盲點是最常見的錯誤，多半是「同陣營其實有報」。提示詞已要求 AI 先對照，但仍會漏看，
所以由程式把盲點和該陣營的每一則文字逐一比對。

做法（寧可少抓，不要誤判，因為重寫後仍矛盾的會被刪掉）：
- 盲點一點一點看：以句號、分號、換行，或「（見○○報導），以及…」分開；引號和括號裡的標點不切。
- 描述該陣營「有報什麼」的子句（「泛藍媒體詳細報導了…」「多聚焦於…」）不比對，只比對說它「沒報」的內容。
- 和同陣營的一句文字比，找出兩邊都有的連續文字；很多報導都有的短詞（政黨名、議題詞）不算。
- 共同文字合計至少 MIN_TOTAL 個字、最長一段至少 MIN_LONGEST 個字；只有一段時，那段至少要 MIN_SINGLE 個字。
  扣掉人名、職稱、政黨名和議題詞後，還要有 MIN_CORE 個字（只有案名或人名相同，不代表細節有報）。

只看得到標題、導言和少數摘錄，沒被抓到不代表盲點一定成立。
"""
import re

MIN_SEGMENT = 2
MIN_LONGEST = 4
MIN_TOTAL = 8
MIN_SINGLE = 8
MIN_CORE = 5
COMMON_RATIO = 0.15
COMMON_MAX_LEN = 5   # 比這長的共同文字要一半以上的資料都有才算常見詞：同一件事越多家報，越不能漏抓
REMOVED_TEXT = "本期收集到的報導中，未能確認明確的資訊落差。"

LABELS = (("blue", "只看泛藍／泛白媒體的受眾盲點", ("blue", "white")),
          ("green", "只看泛綠媒體的受眾盲點", ("green",)))
# 冒號後的內容；AI 換行寫成次層清單時一起收進來，到下一個粗體欄位、標題或空行為止
_BODY = r"([^\n]*(?:\n(?![ \t]*(?:[-*][ \t]+)?\*\*|[ \t]*#|[ \t]*---|[ \t]*(?:\n|$))[^\n]+)*)"
_LINE_RE = {"blue": re.compile(r"(只看泛藍[^：:\n]*?[：:]\**[ \t]*)" + _BODY),
            "green": re.compile(r"(只看泛綠[^：:\n]*?[：:]\**[ \t]*)" + _BODY)}
_CITE_PAREN_RE = re.compile(r"[（(]\s*見[^（）()]*[）)]")
_CITE_TAIL_RE = re.compile(r"[，、]?\s*見[^，。；（）()]{2,60}報導")
_QUOTED_RE = re.compile(r"「[^」]*」|『[^』]*』|《[^》]*》")
_JOIN_RE = re.compile(r"[，、；\s]*(?:以及|並且|此外|同時|然而|但|而)?(?:也|亦)?[，、\s]*")
_OPEN, _CLOSE = "「『（(《", "」』）)》"
# 說「沒報」的寫法（引號內的字不算）
_LACK_RE = re.compile(r"較少|較為淡化|淡化|漏掉|漏了|忽略|省略|錯過|看不到|沒有(?:提|報|寫|說明)|"
                      r"未(?:能|曾|見|被)?(?:充分|詳細|深入|完整|大規模|特別|明確|具體|進一步)*"
                      r"(?:提|報導|呈現|詳述|說明|著墨|探討|強調|聚焦|整理|觸及|納入|交代|見)")
# 說「有報什麼」的寫法
_DESCRIBE_RE = re.compile(r"聚焦|關注於|多關注|多集中|著重|著墨於|多強調|僅強調|僅由|側重|只會看到|只看到|帶過")
_OWN_MEDIA_RE = {"blue": re.compile(r"(?:泛藍|藍白|藍營|藍媒|泛白|白營)[^，；]{0,8}?(?:媒體|報導|陣營)"),
                 "green": re.compile(r"(?:泛綠|綠營|綠媒)[^，；]{0,8}?(?:媒體|報導|陣營)")}
# 「泛綠媒體集中報導○○未提出清冊」：報導動詞後面隔了新聞內容才出現的「未」，不是在說沒報；
# 「泛綠媒體報導較少提及」緊接著（最多隔 2 個字）才是
_REPORT_VERB_RE = re.compile(r"報導|聚焦|關注|集中|強調|點出|批評|著重|著墨|側重|描述|引述|質疑|指出")
_PUNCT_RE = re.compile(r"[\W_]+")
_SENTENCE_RE = re.compile(r"[。！？!?\n]")


def normalize(text):
    """拿掉標點和空白，只留文字與數字。"""
    return _PUNCT_RE.sub("", text or "")


def camp_texts(articles, excerpts, camp_of):
    """把本期資料依陣營分開：{陣營: [(媒體, 一則文字)]}。標題算一則；導言和摘錄一句算一則。
    camp_of(媒體名稱) 回傳 blue／green／white／neutral。"""
    out = {}

    def add(source, text):
        text = (text or "").strip()
        if text:
            items = out.setdefault(camp_of(source), [])
            if (source, text) not in items:
                items.append((source, text))

    for a in articles or []:
        add(a.get("source", ""), (a.get("title") or "").split(" - ")[0])
        for sentence in _SENTENCE_RE.split(a.get("snippet") or ""):
            add(a.get("source", ""), sentence)
    for e in excerpts or []:
        for sentence in _SENTENCE_RE.split(e.get("excerpt") or ""):
            add(e.get("source", ""), sentence)
    return out


def titles_by_camp(articles, camp_of, labels):
    """提示詞【資料三】：各陣營的全部標題（同一媒體的同一標題只列一次），每則前面寫媒體名稱。"""
    lines = []
    for camp, label in labels.items():
        seen = []
        for a in articles or []:
            row = f"[{a.get('source', '')}] {(a.get('title') or '').split(' - ')[0].strip()}"
            if camp_of(a.get("source", "")) == camp and row not in seen:
                seen.append(row)
        if seen:
            lines.append(f"〈{label}，共 {len(seen)} 則〉\n" + "\n".join(f"- {r}" for r in seen))
    return "\n".join(lines) or "（無）"


def _common_segments(a, b):
    """a 裡面、b 也有的連續文字（由左到右取最長、不重疊）。"""
    out, i = [], 0
    while i < len(a):
        n = 0
        while i + n < len(a) and a[i:i + n + 1] in b:
            n += 1
        if n >= MIN_SEGMENT:
            out.append(a[i:i + n])
            i += n
        else:
            i += 1
    return out


def _cut(text, is_end):
    """在引號、括號外面切開；is_end(位置) 為真時，切在該字後面。"""
    out, depth, start = [], 0, 0
    for i, ch in enumerate(text):
        if ch in _OPEN:
            depth += 1
        elif ch in _CLOSE:
            depth = max(0, depth - 1)
        if depth == 0 and is_end(i):
            out.append(text[start:i + 1])
            start = i + 1
    if start < len(text):
        out.append(text[start:])
    return out


def _split_points(body):
    """盲點內容切成一點一點；單獨成段的出處括號併回前一點。接起來和原文一字不差。"""
    cite_ends = {m.end() - 1 for m in _CITE_PAREN_RE.finditer(body)
                 if re.match(r"[，、]\s*(?:以及|並|也|亦|同時)", body[m.end():])}
    out = []
    for part in _cut(body, lambda i: body[i] in "。；\n" or i in cite_ends):
        if out and not normalize(_CITE_PAREN_RE.sub("", part)):
            out[-1] += part
        else:
            out.append(part)
    return out


def _claim_text(point, camp):
    """一點盲點裡真正說「沒報」的內容：去掉出處和描述該陣營報了什麼的子句。"""
    s = _CITE_TAIL_RE.sub("", _CITE_PAREN_RE.sub("", point))
    kept, claiming = [], True
    for clause in _cut(s, lambda i: s[i] in "，；"):
        plain = _QUOTED_RE.sub("", clause)
        own, lack = _OWN_MEDIA_RE[camp].search(plain), _LACK_RE.search(plain)
        verb = own and _REPORT_VERB_RE.search(plain, own.end())
        if lack and not (verb and lack.start() - verb.end() > 2):
            claiming = True
        elif own or _DESCRIBE_RE.search(plain):
            claiming = False
        elif re.match(r"\s*(?:但|卻|然而|惟|不過)", plain):
            claiming = True
        if claiming:
            kept.append(clause)
    return normalize("".join(kept))


def find_seen(report_section, texts, topic="", names=()):
    """回傳盲點裡同陣營其實有報的點：[{label, camp, sentence, source, text, shared}]。
    names：人名、職稱、政黨名，相同不代表報的是同一件事。"""
    everything = {normalize(t) for items in texts.values() for _, t in items}
    limit = max(2, len(everything) * COMMON_RATIO)
    long_limit = max(5, len(everything) * 0.5)
    topic_words = [w for w in re.split(r"\s+", topic or "") if w]

    def is_common(seg):
        if seg.isdigit() or any(seg in w for w in topic_words):
            return True
        return sum(seg in t for t in everything) > (limit if len(seg) <= COMMON_MAX_LEN else long_limit)

    plain_words = sorted({normalize(w) for w in (*topic_words, *names)} - {""}, key=len, reverse=True)

    def core_len(seg):
        for w in plain_words:
            seg = seg.replace(w, "")
        return len(seg)

    found = []
    for camp, label, own in LABELS:
        m = _LINE_RE[camp].search(report_section or "")
        if not m:
            continue
        own_items = [it for c in own for it in texts.get(c, [])]
        for point in _split_points(m.group(2)):
            claim = _claim_text(point, camp)
            best = None
            for source, text in own_items:
                segs = set(_common_segments(claim, normalize(text)))
                shared = sorted((s for s in segs if not is_common(s) and not any(s != t and s in t for t in segs)),
                                key=claim.find)
                total, longest = sum(map(len, shared)), max(map(len, shared), default=0)
                if total < MIN_TOTAL or longest < (MIN_LONGEST if len(shared) > 1 else MIN_SINGLE) \
                        or sum(map(core_len, shared)) < MIN_CORE:
                    continue
                if best is None or total > best[0]:
                    best = (total, source, text, shared)
            if best:
                found.append({"label": label, "camp": camp, "sentence": point.strip(),
                              "source": best[1], "text": best[2][:120], "shared": best[3]})
    return found


def remove_seen(report_md, sentences):
    """最後手段：重寫後同陣營仍然有報，就拿掉那幾點；全部拿掉時改寫「未能確認」。回傳 (報告, 拿掉幾點)。"""
    removed = 0

    def fix(m):
        nonlocal removed
        parts = _split_points(m.group(2))
        kept = [p for p in parts if p.strip() not in sentences]
        if len(kept) == len(parts):
            return m.group(0)
        removed += len(parts) - len(kept)
        body = "".join(kept).strip()
        if not normalize(_CITE_PAREN_RE.sub("", body)):
            return m.group(1) + REMOVED_TEXT
        if parts[0].strip() in sentences:
            body = body[_JOIN_RE.match(body).end():]
        body = body.rstrip("，、；")
        return m.group(1) + (body if body.endswith("。") else body + "。")

    for rx in _LINE_RE.values():
        report_md = rx.sub(fix, report_md, count=1)
    return report_md, removed
