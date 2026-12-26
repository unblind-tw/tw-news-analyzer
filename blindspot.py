# -*- coding: utf-8 -*-
"""盲點對照：報告說「某陣營的受眾看不到這件事」，但該陣營自己的標題、導言或摘錄其實寫了 → 找出來。

2026-12-26 稽核：盲點是最常見的錯誤，多半是「同陣營其實有報」。提示詞已要求 AI 先對照，但仍會漏看，
所以由程式把盲點句子和該陣營的每一則文字逐一比對。

做法（寧可少抓，不要誤判）：
- 盲點一句一句看；「泛藍媒體詳細報導了…，但／卻較少…」的前半句、「多聚焦於…」這種描述該陣營「有報什麼」的部分不比對。
- 和同陣營的一則標題（或摘錄的一句）比，找出兩邊都有的連續文字；很多報導都有的詞（政黨名、議題詞）不算。
- 共同文字合計至少 MIN_TOTAL 個字、其中一段至少 MIN_LONGEST 個字，才算「有報」。

只看得到標題、導言和少數摘錄，沒被抓到不代表盲點一定成立。
"""
import re

MIN_SEGMENT = 2
MIN_LONGEST = 4
MIN_TOTAL = 7
COMMON_RATIO = 0.15
NO_GAP_TEXT = "本期兩邊報導重點相近，未見明顯資訊落差。"

LABELS = (("blue", "只看泛藍／泛白媒體的受眾盲點", ("blue", "white")),
          ("green", "只看泛綠媒體的受眾盲點", ("green",)))
_LINE_RE = {"blue": re.compile(r"(只看泛藍[^：:\n]*?[：:]\**[ \t]*)([^\n]+)"),
            "green": re.compile(r"(只看泛綠[^：:\n]*?[：:]\**[ \t]*)([^\n]+)")}
_CITE_PAREN_RE = re.compile(r"[（(]\s*見[^（）()]*[）)]")
_CITE_TAIL_RE = re.compile(r"[，、]?\s*見[^，。；（）()]{2,60}報導")
# 描述同陣營「有報什麼」的子句，不是盲點內容
_CONTRAST_RE = re.compile(r"多聚焦|多關注|多集中|多著重|多著墨|多強調|僅強調|僅由|聚焦於|側重")
_TURN_RE = re.compile(r"[，；](?=但|卻|然而|惟|不過|未|並未|較少|漏)")
_LACK_RE = re.compile(r"較少|未|漏|忽略|淡化|看不到|沒有")
_OWN_MEDIA_RE = {"blue": re.compile(r"(?:泛藍|藍白|藍營|藍媒|泛白|白營)[^，；]{0,8}(?:媒體|報導|陣營)"),
                 "green": re.compile(r"(?:泛綠|綠營|綠媒)[^，；]{0,8}(?:媒體|報導|陣營)")}
_PUNCT_RE = re.compile(r"[\W_]+")


def normalize(text):
    """拿掉標點和空白，只留文字與數字。"""
    return _PUNCT_RE.sub("", text or "")


def camp_texts(articles, excerpts, camp_of):
    """把本期資料依陣營分開：{陣營: [(媒體, 一則文字)]}。標題、導言各算一則；摘錄一句算一則。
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
        add(a.get("source", ""), a.get("snippet"))
    for e in excerpts or []:
        for sentence in re.split(r"[。！？!?\n]", e.get("excerpt") or ""):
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


def _split_sentences(body):
    """盲點內容切成句子；單獨成句的出處括號併回前一句。"""
    out = []
    for part in re.findall(r"[^。]+。?|。", body):
        if out and not normalize(_CITE_PAREN_RE.sub("", part)):
            out[-1] += part
        else:
            out.append(part)
    return out


def _claim_text(sentence, camp):
    """一句盲點裡真正說「看不到」的部分：去掉出處和描述同陣營報了什麼的部分。"""
    s = _CITE_TAIL_RE.sub("", _CITE_PAREN_RE.sub("", sentence))
    turn = _TURN_RE.search(s)
    before = s[:turn.start()] if turn else ""
    if _OWN_MEDIA_RE[camp].search(before) and not _LACK_RE.search(before):
        s = s[turn.end():]
    return normalize("".join(c for c in re.split(r"[，；]", s) if not _CONTRAST_RE.search(c)))


def find_seen(report_section, texts, topic=""):
    """回傳盲點裡同陣營其實有報的句子：[{label, camp, sentence, source, text, shared}]。"""
    everything = [normalize(t) for items in texts.values() for _, t in items]
    limit = max(2, len(everything) * COMMON_RATIO)
    topic_words = [w for w in re.split(r"\s+", topic or "") if w]

    def is_common(seg):
        return seg.isdigit() or any(seg in w or w == seg for w in topic_words) \
            or sum(seg in t for t in everything) > limit

    found = []
    for camp, label, own in LABELS:
        m = _LINE_RE[camp].search(report_section or "")
        if not m:
            continue
        own_items = [it for c in own for it in texts.get(c, [])]
        for sentence in _split_sentences(m.group(2)):
            claim = _claim_text(sentence, camp)
            best = None
            for source, text in own_items:
                segs = set(_common_segments(claim, normalize(text)))
                shared = sorted((s for s in segs if not is_common(s) and not any(s != t and s in t for t in segs)),
                                key=claim.find)
                total = sum(len(s) for s in shared)
                if total >= MIN_TOTAL and max(map(len, shared)) >= MIN_LONGEST and (best is None or total > best[0]):
                    best = (total, source, text, shared)
            if best:
                found.append({"label": label, "camp": camp, "sentence": sentence.strip(),
                              "source": best[1], "text": best[2][:80], "shared": best[3]})
    return found


def remove_seen(report_md, sentences):
    """最後手段：重寫後同陣營仍然有報，就拿掉那句；整行都拿掉時改成「未見明顯資訊落差」。回傳 (報告, 拿掉幾句)。"""
    removed = 0

    def fix(m):
        nonlocal removed
        parts = _split_sentences(m.group(2))
        kept = [p for p in parts if p.strip() not in sentences]
        if len(kept) == len(parts):
            return m.group(0)
        removed += len(parts) - len(kept)
        body = "".join(kept).strip()
        return m.group(1) + (body if normalize(body) else NO_GAP_TEXT)

    for rx in _LINE_RE.values():
        report_md = rx.sub(fix, report_md, count=1)
    return report_md, removed
