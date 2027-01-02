# -*- coding: utf-8 -*-
"""原文根據檢查：報告裡的人物發言、引述和「見○○報導」，找不到報導原句就不寫。

2026-12-28 使用者決定「要，寧可少寫」。做法：
1. 程式把報告拆成一句一句，挑出要有根據的句子（當事人表態每一行、有引號、有發言動詞、有「見○○報導」）。
2. 請 AI 替每一句從本期資料裡逐字抄出原句，並註明是哪一則報導。
   只有一部分有根據時，AI 可以提出縮短版（fix），只留有根據的部分。
3. 程式核對：抄出來的句子真的在那則報導裡、當事人的名字在同一則、句子裡的數字在那幾則；縮短版的用字要來自原句或原文。
   對不上就拿掉那一句。
4. 出處括號只留有根據的媒體；引號裡的字不是原文就拿掉引號；對照表沒有的人，黨籍照報導寫的標。

規則對藍、綠、白完全一樣。AI 呼叫失敗，或拿掉後缺必要欄位時，保留原報告並留紀錄，不讓整期產不出來。
只能證明「報導有寫」，不能證明報導本身是對的。
"""
import difflib
import json
import re

import grounding

NOTE_STANCE = "（本期沒有找到可對照報導原文的當事人發言，因此不列。）"
NOTE_BLIND = "本次沒有找到能對照報導原文的資訊落差，因此不列。"
NOTE_OTHER = "這部分找不到報導原文根據，因此不列。"
MIN_SUMMARY = 15   # 事實摘要拿掉後至少要剩這麼多字（Threads、LINE 的下限），否則改列報導原標題
WRONG_OUTLET = "根據不在它引的媒體"
NO_NUMBER = "根據的報導沒有這個數字"
NO_SPEAKER = "AI 沒有填原文的說話者"
ONE_DIGIT_RE = re.compile(r"(?<![\d.,])(\d)(席|票|人|個|件|案|名|成)")
MIN_QUOTE = 8      # AI 抄的原句至少幾個字（不含標點）
MIN_MARKED = 6     # 報告引號裡至少幾個字才檢查是不是原文

STANCE_RE = re.compile(r"(【當事人表態對照】[^\n]*\n)([\s\S]*?)(?=\n\s*---|\n###|\Z)")
STANCE_ITEM_RE = re.compile(r"^(\s*(?:[-*•]\s*)?(?:\*\*)?)((?:[🟦🟩⬜🟨🏛⚖🗣]\ufe0f?)*)(\s*)([^：:\n]{1,40})([：:])(.*)$")
SPEECH_RE = re.compile(r"表示|指出|強調|認為|呼籲|坦言|回應|質疑|喊話|痛批|批評|直言|怒轟|砲轟|主張|宣布|透露|反駁|澄清|譏諷|諷刺|引述|聲明|說明"
                       r"|(?<![小傳學])說(?![明法服])|(?<![名職簡俗統堪])稱(?![為號呼])|抨擊|要求|嗆|籲|轟|斥|承諾|否認|反對|指控|拋出|譴責|警告|建議|道歉"
                       r"|(?<![一這首大])批(?![次准發量示])")
HEDGE_RE = re.compile(r"[不未沒無非否拒反尚擬恐疑若涉傳假]|可能|如果|除非")
# 「沒有人說明」不是在引述誰說的話
NOT_SAID_RE = re.compile(r"(?:未|沒有|沒人|無人|缺乏|缺少)[^，。；並而且但]{0,12}?(?:" + SPEECH_RE.pattern + ")")
# AI 有時不加括號：「……，見三立新聞報導。」（「見到」「見諸」不是出處）
CITE_BARE_RE = re.compile(r"[，,]\s*見(?![到諸證解識])([^，,。；（）()\n]{2,40}?報導)[）)]?(?=[。；，,\s]|$)")
CITE_PAREN_RE = re.compile(r"[（(]\s*見([^（）()\n]*)[）)]")
LABEL_RE = re.compile(r"^(\s*(?:[-*]\s+)?(?:\*\*[^\n]*?\*\*\s*[：:]\s*|\*\*[^\n]*?[：:]\s*\*\*\s*)?)(.*)$")
SKIP_LINE_RE = re.compile(r"傳播時間軸|可靠度評分|具名來源|跨陣營共識|具體數據與文本|單一來源風險控管|查證結論|議題主導陣營|焦點政治議題|風向總評")
QUOTED_RE = re.compile(r"「([^「」\n]+)」")
LEAD_RE = re.compile(r"^(?:(?:但是|然而|而且|並且|但(?!書))[，,]?|(?:此外|同時|對此|因此)[，,])")
PRONOUN_RE = re.compile(r"^\s*(?:但是|但|然而|此外|同時|對此|而且|並且|因此)?[，,]?\s*(?:他|她|其(?!他|餘|實|中)|該(?!法|案)|對方|並(?!非|不|無|未|列))")
PARTY_WORDS = {"國民黨": "🟦", "藍委": "🟦", "民進黨": "🟩", "綠委": "🟩", "民眾黨": "⬜", "白委": "⬜"}
COUNTIES = "台北|臺北|新北|桃園|台中|臺中|台南|臺南|高雄|基隆|新竹|苗栗|彰化|南投|雲林|嘉義|屏東|宜蘭|花蓮|台東|臺東|澎湖|金門|連江"
# 政黨和名字中間只能是空的、職稱、機關或縣市，才算這個人的黨籍（「民進黨籲王大明道歉」不算）
PARTY_GAP_RE = re.compile(r"(?:籍|的|團|黨團|立院|立法院|中央|黨部|" + COUNTIES + "|市|縣|" + grounding.TITLE_RE.pattern + ")*")
ORG_RE = re.compile(r"[黨院府部會局署團營]|媒體|智庫")
OWN_TITLE = r"(?:立委|委員|議員|市長|縣長|主席|院長|部長|議長|總統|主委|女士|先生)$"
_PUNCT_RE = re.compile(r"[\W_]+")


def _cites(text):
    """「（見A、B報導）」「（見A）」→ [A, B]"""
    out = []
    for m in CITE_PAREN_RE.finditer(paren_cites(text)):
        inner = m.group(1).strip()
        out += grounding._cited(f"（見{inner}{'' if '報導' in inner else '報導'}）")
    return out


def paren_cites(text):
    """「……，見A報導。」→「……（見A報導）。」"""
    return CITE_BARE_RE.sub(lambda m: f"（見{m.group(1)}）", text)


def plain(text):
    """拿掉標點空白、全形數字轉半形，比對用。"""
    return _PUNCT_RE.sub("", (text or "").translate(grounding._FULL)).lower()


def split_sentences(text):
    """用句號、分號、驚嘆號、問號切句；引號和括號裡的不切；句號後面的出處括號算在前一句。串起來等於原文。"""
    out, cur, depth = [], "", 0
    for ch in text:
        cur += ch
        if ch in "「『（(《【":
            depth += 1
        elif ch in "」』）)》】":
            depth = max(0, depth - 1)
        elif depth == 0 and ch in "。；！？":
            out.append(cur)
            cur = ""
    if cur:
        out.append(cur)
    merged = []
    for s in out:
        m = re.match(r"\s*[（(]\s*見[^（）()\n]*[）)][。；]?", s)
        if m and merged:
            merged[-1] += m.group(0)
            s = s[m.end():]
        if s:
            merged.append(s)
    return merged


def article_list(articles, excerpts):
    """每一則報導一筆：[{id, source, title, text}]。同一則的標題、導言、內文放在一起。"""
    out, by_key = [], {}
    for a in articles or []:
        title = (a.get("title") or "").split(" - ")[0].strip()
        item = {"source": a.get("source") or "", "title": title, "text": f"{a.get('title') or ''}\n{a.get('snippet') or ''}"}
        by_key.setdefault((item["source"], title), item)
        out.append(item)
    for e in excerpts or []:
        key = (e.get("source") or "", (e.get("title") or "").strip())
        if key in by_key:
            by_key[key]["text"] += "\n" + (e.get("excerpt") or "")
        else:
            out.append({"source": key[0], "title": key[1], "text": f"{key[1]}\n{e.get('excerpt') or ''}"})
    for i, item in enumerate(out, 1):
        item["id"] = f"A{i}"
        item["plain"] = plain(item["text"])
    return out


def _marked(sent):
    return any(len(plain(q)) >= MIN_MARKED for q in QUOTED_RE.findall(sent))


def _needs_evidence(sent, head=""):
    if "拼圖" in head:  # 「缺失拼圖」寫的是沒有人講的事，本來就沒有原句；裡面的引述、出處、數字仍要查
        return bool(_cites(sent) or _marked(sent) or grounding._numbers(sent) or SPEECH_RE.search(NOT_SAID_RE.sub("", sent)))
    if "無相關內容可供檢視" in sent:  # 提示詞規定的固定說明：某陣營本期沒有報導
        return False
    return bool(_cites(sent) or SPEECH_RE.search(sent) or _marked(sent))


def _skipped(line):
    """只看欄位名稱（粗體標籤，或第一個冒號前面），內容提到「跨陣營共識」不算。"""
    label = LABEL_RE.match(line).group(1) or (re.split(r"[：:]", line)[0] if re.search(r"[：:]", line) else "")
    return bool(SKIP_LINE_RE.search(label[:40]))


def _field_of(label):
    if "事實摘要" in label:
        return "summary"
    return "blind" if "只看泛" in label else "other"


def parse(report_md):
    """把報告拆成可以逐句拿掉的結構。回傳 (rows, units)；render(rows) 不拿掉任何東西時和原文一字不差。"""
    text = report_md or ""
    m = STANCE_RE.search(text)
    stance_lines = range(0)
    if m:
        first = text[:m.start(2)].count("\n")
        stance_lines = range(first, first + m.group(2).count("\n") + 1)
    rows, units = [], []
    skipping = False  # 「風向總評」等不查的欄位換行寫時，後面沒有欄位名稱的行也不查

    def cell_of(body, where, head=""):
        parts = []
        for s in split_sentences(body):
            part = {"text": s, "drop": False}
            if _needs_evidence(s, head) and len(plain(s)) >= 6:
                part["id"] = f"S{len(units) + 1}"
                part["where"], part["head"] = where, head
                units.append(part)
            parts.append(part)
        return parts

    for i, line in enumerate(text.split("\n")):
        sm = STANCE_ITEM_RE.match(line) if i in stance_lines else None
        if sm:
            part = {"text": sm.group(6), "drop": False, "id": f"S{len(units) + 1}", "where": "stance",
                    "head": sm.group(4).strip().strip("*").strip()}
            units.append(part)
            rows.append({"kind": "stance", "pre": [sm.group(1), sm.group(2), sm.group(3) + sm.group(4) + sm.group(5)], "parts": [part]})
        elif not line.strip() or line.lstrip().startswith("#") or _skipped(line) or re.fullmatch(r"[\s|:\-]+", line):
            skipping = _skipped(line) or (skipping and not line.strip())
            rows.append({"kind": "raw", "line": line})
        elif line.lstrip().startswith("|") or line.count("｜") >= 2 or line.count("|") >= 2:
            # AI 有時把表格寫成「- 🟦 泛藍傾向：媒體｜框架｜結論」的清單
            # 只查「主打敘事框架與具體引述」那一欄；「試圖引導受眾相信的結論」本來就是我們的推論
            header = "立場分類" in line
            sep = "|" if line.count("|") >= 2 else "｜"
            if line.lstrip().startswith("|"):
                first = 3
            else:  # 「- 陣營：媒體｜框架｜結論」或「- 陣營｜媒體｜框架｜結論」
                first = 1 if re.search(r"[：:]", line.split(sep)[0]) else 2
            cells = [cell_of(c, "table") if n == first and not header else [{"text": c, "drop": False}] for n, c in enumerate(line.split(sep))]
            if not header:
                for part in cells[first] if first < len(cells) else []:
                    part["framing"] = True  # 出處核對（cite_check.py）用：這一欄每一句都要看
            rows.append({"kind": "table", "sep": sep, "cells": cells})
        else:
            lm = LABEL_RE.match(line)
            skipping = skipping and "**" not in line
            if skipping:
                rows.append({"kind": "raw", "line": line})
                continue
            field = _field_of(lm.group(1))
            rows.append({"kind": "text", "field": field, "pre": lm.group(1), "parts": cell_of(lm.group(2), field, lm.group(1).strip(" -*：:"))})
    return rows, units


def _join(parts):
    out, dropped = "", False
    for p in parts:
        if p["drop"]:
            dropped = True
            if out.endswith("；"):
                out = out[:-1] + "。"
            continue
        out += LEAD_RE.sub("", p["text"].lstrip()) if dropped else p["text"]
        dropped = False
    return out


def render(rows):
    out = []
    has_stance = any(r["kind"] == "stance" for r in rows)
    stance_left = any(r["kind"] == "stance" and not r["parts"][0]["drop"] for r in rows)
    noted = False
    for r in rows:
        if r["kind"] == "raw":
            out.append(r["line"])
        elif r["kind"] == "stance":
            if not r["parts"][0]["drop"]:
                out.append("".join(r["pre"]) + r["parts"][0]["text"])
            elif has_stance and not stance_left and not noted:
                out.append(NOTE_STANCE)
                noted = True
        elif r["kind"] == "table":
            cells = []
            for parts in r["cells"]:
                text = _join(parts)
                cells.append(f" {NOTE_OTHER} " if any(p["drop"] for p in parts) and not plain(text) else text)
            out.append(r["sep"].join(cells))
        else:
            body = _join(r["parts"])
            if any(p["drop"] for p in r["parts"]) and not plain(body):
                body = NOTE_BLIND if r["field"] == "blind" else NOTE_OTHER
            out.append(r["pre"] + body)
    return "\n".join(out)


def build_prompt(units, arts):
    # 當事人表態不告訴 AI 報告寫的是誰，請它從原文填說話者，再由程式核對是不是同一個人
    sents = "\n".join(f"{u['id']}｜" + ("〔說話者待填〕：" if u["where"] == "stance" else f"{u['head']}：" if u["head"] else "") + u["text"].strip()
                      for u in units)
    data = "\n\n".join(f"[{a['id']}] {a['source']}\n{a['text'].strip()}" for a in arts)
    return f"""你是查證編輯。下面有【待查句子】和【報導資料】。請替每一句找出報導裡的原文根據，不要評論、不要改寫。

對每一句回答 verdict：
- "ok"：報導原文支持這一句。一句可以由好幾段原文合起來支持，每個部分各抄一段就好，不需要有一段原文包含整句。evidence 要從報導資料**逐字照抄**原文（每段 10～60 字，不可改字、不可省略中間的字、不可自己拼接），並寫出是哪一則（例如 A3）。
- "fix"：只有一部分有原文支持，或有小地方和原文不同。fix 寫縮短後的句子：刪掉沒有根據的部分、把寫錯的地方改成原文的說法，不可加入新內容，也不要更長；原本有「（見○○報導）」就要保留。evidence 是支持 fix 的原文。
- "none"：主要內容找不到支持它的原文，或說話的人根本不對。
- "opinion"：整句只是分析或評論，沒有提到誰說了什麼、沒有引號、沒有出處，也沒有可以查的事實。

句子寫到誰說了、主張、批評、要求什麼，都要填 speaker：填原文裡說這些話的人或機關，照原文寫名字（律師、發言人、家屬代為說的，就填律師、發言人、家屬）；好幾位用「、」分開。「〔說話者待填〕」的句子，如果是好幾個不同的人說的，或看不出是誰說的，就回答 "none"。

以下情況不可以回答 "ok"（改得好就用 "fix"，改不了就用 "none"），寧可嚴格：
1. 說話的人不同：原文是甲說的，句子寫成乙說的；原文是機關、發言人或記者寫的，句子寫成某位政治人物、某陣營或「評論員」說的。
2. 意思變了：原文語氣有保留，句子寫得更絕對；原文是質疑或指控，句子寫成已經發生的事實；把不同場合的話接在一起。
3. 句子裡的人名、黨籍、職稱、數字、日期，和原文不同，或原文沒有寫。
4. 句子有好幾個說法，只有一部分找得到原文。

「某陣營媒體多強調甲事，較少提到乙事（見○○報導）」這種句子，要查「甲事有沒有報導寫到」和「○○有沒有報導乙事」，不用查「較少」這個判斷。
「某媒體聚焦、強調某事」這種句子，用那家媒體的標題或內文當根據；「聚焦」「強調」是我們的形容，不用在原文找到這兩個字。
比較各家媒體寫法的句子、說新聞從哪裡開始的句子，也是有事實可以查的，不可以只因為「屬於分析評論」就回答 none 或 opinion；要查裡面提到的事實有沒有原文。
句子裡的每個數字都要出現在你抄的那幾則報導。句子有「（見○○報導）」時，evidence 至少要有一段抄自○○的報導（標題也可以）；別家報導有寫、○○沒寫，不算。引了好幾家媒體，或提到好幾件事，就每家、每件事各給一段。

只輸出 JSON，每一句都要有：
{{"units":[{{"id":"S1","verdict":"ok","speaker":"原文裡說話的人；句子沒有寫誰說話就留空","evidence":[{{"a":"A3","quote":"逐字照抄的原文"}}],"fix":"verdict 是 fix 時才寫","why":"verdict 是 none 或 fix 時用 20 字以內說明"}}]}}

【待查句子】
{sents}

【報導資料】
{data}
"""


def _matched(piece, art_plain, fuzzy):
    if piece in art_plain:
        return True
    if not fuzzy or len(piece) < 12:
        return False
    m = difflib.SequenceMatcher(None, piece, art_plain, autojunk=False).find_longest_match(0, len(piece), 0, len(art_plain))
    return m.size >= 12 and m.size >= 0.8 * len(piece)


def find_article(quote, art_id, arts):
    """AI 抄的原句在哪一則報導：先看它說的那一則，再看其他則。找不到回傳 None。
    AI 常把同一則的兩三句用「…」接起來：一句一句比，六成以上的字對得上才算；它指定的那一則允許極少數抄錯的字。"""
    pieces = [p for p in (plain(x) for x in re.split(r"…+|\.{3,}|⋯+|[。！？!?\n]", quote)) if len(p) >= 4]
    total = sum(map(len, pieces))
    if total < MIN_QUOTE:
        return None
    for a in sorted(arts, key=lambda a: a["id"] != art_id):
        hit = [p for p in pieces if _matched(p, a["plain"], a["id"] == art_id)]
        if sum(map(len, hit)) >= 0.6 * total and max(map(len, hit)) >= MIN_QUOTE:
            return a
    return None


def _no_paren(who):
    return re.sub(r"[（(][^（）()]*[）)]", "", who).strip(" *")


def _who_list(who):
    """「王鴻薇、黃國昌」→ 兩個人；只有一位時回傳一個。"""
    names = [n for n in re.split(r"[、／/與和及]", _no_paren(who)) if len(plain(n)) >= 2]
    return names if len(names) > 1 else [who]


def _same_place(core, text_plain):
    """機關名用簡稱比對時，開頭（哪個黨、哪個院）和縣市一定要一樣：國民黨立院黨團≠民進黨立院黨團。"""
    must = [w for w in ("國民黨", "民進黨", "民眾黨") if w in core] + re.findall(COUNTIES, core)
    return core[:2] in text_plain and all(w in text_plain for w in must)


def _who_core(who):
    """「民眾黨彰化縣黨部主委温宗諭（白）」→ 用來在報導裡找的名字；機關就用機關名。"""
    who = _no_paren(who)
    hits = list(grounding.TITLE_RE.finditer(who))
    if hits and len(who) - hits[-1].end() >= 2:
        who = who[hits[-1].end():]
    return plain(who)


def who_in(who, text_plain):
    """當事人有沒有出現在這則報導。機關名常有簡稱，相同的連續字要過半。"""
    names = _who_list(who)
    if len(names) > 1:
        return all(who_in(n, text_plain) for n in names)
    core = _who_core(who)
    if not core or core in text_plain:
        return bool(core)
    if len(core) <= 3 or not _same_place(core, text_plain):
        return False
    m = difflib.SequenceMatcher(None, core, text_plain, autojunk=False).find_longest_match(0, len(core), 0, len(text_plain))
    return m.size >= 3 and m.size * 2 >= len(core)


def _pairs(text):
    t = plain(text)
    return {t[i:i + 2] for i in range(len(t) - 1)}


def _clauses(text):
    """逗號、句號切開的小句（數字裡的千分位逗號不切），拿掉出處和開頭的連接詞。"""
    out = [plain(LEAD_RE.sub("", c.strip())) for c in re.split(r"[，。；！？!?;\n]|,(?!\d)|…+|\.{3,}", CITE_PAREN_RE.sub("", text))]
    return [c for c in out if c]


def _only_cut(new, old, quotes, stance, keep_speech=True):
    """縮短版只能「刪」：每一小句要整句照原句，或是原句、原文裡某一小句的一段，
    而且刪掉的部分不能有否定、保留語氣或「誰說的」，免得意思變了。"""
    if keep_speech and not stance and SPEECH_RE.search(old) and not SPEECH_RE.search(new):
        return False
    base = _clauses(old)
    source = base + [c for q in quotes for c in _clauses(q)]
    for c in base:  # 「若協商破局，」這種條件不能刪
        if re.match(r"若|如果|除非|一旦|假如", c) and c not in _clauses(new):
            return False
    for c in _clauses(new):
        if c in source:
            continue
        rest = [s.replace(c, "", 1) for s in source if c in s]
        if not any(not HEDGE_RE.search(r) and (stance or not SPEECH_RE.search(r)) for r in rest):
            return False
    return True


def clean_fix(unit, answer, arts, keep_speech=True):
    """AI 提出的縮短版能不能用：不可以更長，只能刪，不能改寫。不能用回傳空字串。
    keep_speech=False：可以把「引發批評」這種對不上的小句整句刪掉（cite_check.py 刪完會再核對一次）。"""
    old, new = paren_cites(unit["text"]), paren_cites(str(answer.get("fix") or "").strip().replace("\n", ""))
    if unit["where"] == "stance":
        new = re.sub(r"^(?:〔[^〕]*〕|[-*\s]*(?:🟦|🟩|⬜|🏛️|🏛)?\s*" + re.escape(unit["head"]) + r")\s*[：:]\s*", "", new)
    new = new.replace("|", "").replace("｜", "").replace("**", "")
    if len(plain(CITE_PAREN_RE.sub("", new))) < 8 or len(plain(new)) > len(plain(old)) + 6:
        return ""
    quotes = []
    for e in answer.get("evidence") or []:
        if isinstance(e, dict) and find_article(str(e.get("quote") or ""), str(e.get("a") or "").strip("[] "), arts):
            quotes.append(str(e["quote"]))
    if not _only_cut(new, old, quotes, unit["where"] == "stance", keep_speech):
        return ""
    if unit["where"] == "blind" and not re.search(r"較少|未|沒有|淡化", new):
        return ""
    cites = _cites(old)
    if cites:  # 出處只能用原本就有的媒體；漏寫就補回來，後面再核對有沒有根據
        new = keep_cites(new, cites)
        if not _cites(new):
            new = new.rstrip("。； ") + f"（見{'、'.join(cites)}報導）。"
    elif _cites(new):
        return ""
    lead = old[:len(old) - len(old.lstrip())]
    return lead + new + old[len(old.rstrip()):]


def keep_cites(text, ok):
    """每個出處括號留在原位，只留 ok 裡的媒體；一家都不剩就拿掉那個括號。"""
    def repl(m):
        keep = [c for c in _cites(m.group(0)) if c in ok]
        return f"（見{'、'.join(keep)}報導）" if keep else ""
    return CITE_PAREN_RE.sub(repl, text)


def same_speaker(who, speaker):
    """報告寫的當事人，和 AI 從原文填的說話者是不是同一個。"""
    said, core = plain(speaker), _who_core(who)
    if len(_who_list(who)) > 1:  # 並列好幾位：每一位都要在原文的說話者裡
        return all(same_speaker(n, speaker) for n in _who_list(who))
    if 2 <= len(core) <= 4 and not ORG_RE.search(core):
        # 人名：說話者要以這個名字結尾；「柯文哲律師鄭深元」「賴清德辦公室發言人」不是本人
        pieces = re.split(r"[、，,；;／/]", _no_paren(speaker)) + _who_list(speaker)
        return any(re.sub(OWN_TITLE, "", plain(_no_paren(p))).endswith(core) for p in pieces)
    if len(said) < 2 or not core:
        return False
    return who_in(who, said) or _who_core(speaker) == core or (len(core) > 4 and len(said) >= 3 and said in core and _same_place(core, said))


def speakers_in(text, arts, known_people=()):
    """句子寫誰說了話：名字（對照表裡的人，或職稱後面的人名）後面緊接著發言動詞。"""
    names = {n for n in known_people if len(n) >= 2 and n in text}
    for m in grounding.TITLE_RE.finditer(text):
        after = re.match(r"[\u4e00-\u9fff]{2,3}", text[m.end():])
        if after and after.group(0)[0] in grounding.SURNAMES and not grounding.NOT_NAME_RE.match(after.group(0)):
            tries = [after.group(0), after.group(0)[:2]]
            names.add(next((t for t in tries if any(t in a["plain"] for a in arts)), tries[0]))
    out = []
    for n in sorted(names):
        for m in re.finditer(re.escape(n) + r"(?=[^，。；「」（）]{0,10}?(?:" + SPEECH_RE.pattern + "))", text):
            if not re.search(r"(?:對|向|遭|被|給|替|批評|痛批|質疑|要求|呼籲|支持|反對|批|轟|嗆|籲)[^，。；]{0,6}$", text[:m.start()]):
                out.append(n)
                break
    return out


def judge(unit, answer, arts, same_outlet, known_people=()):
    """回傳 (要不要留, 原因, 新文字)。"""
    text = paren_cites(unit["text"])
    verdict = str((answer or {}).get("verdict") or "").strip().lower()
    cites = _cites(text)
    if not answer:
        return False, "AI 沒有回答這一句", text
    if verdict == "opinion" and _may_be_opinion(unit):
        known = set().union(*(grounding._values(a["text"]) for a in arts))
        lost = [shown for shown, value in grounding._numbers(text) if value not in known]
        return (False, f"本期報導沒有這個數字：{'、'.join(lost[:3])}", text) if lost else (True, "", text)
    if verdict == "fix":
        text = clean_fix(unit, answer, arts)
        if not text:
            return False, str(answer.get("why") or "找不到原文")[:60] + "（縮短版不能用）", unit["text"]
        cites = _cites(text)
    elif verdict != "ok":
        return False, str(answer.get("why") or "找不到原文")[:60], text
    found = []
    for ev in answer.get("evidence") or []:
        if isinstance(ev, dict):
            a = find_article(str(ev.get("quote") or ""), str(ev.get("a") or "").strip().strip("[]"), arts)
            if a and a not in found:
                found.append(a)
    if not found:
        return False, "AI 抄的原句不在報導裡", text
    if unit["where"] == "stance":
        speaker = str(answer.get("speaker") or "").strip()
        if not same_speaker(unit["head"], speaker):
            return False, f"原文的說話者是「{speaker[:20] or '看不出來'}」", text
        if not any(who_in(unit["head"], a["plain"]) for a in found):
            return False, "報導裡沒有這位當事人的名字", text
    else:
        who = speakers_in(text, arts, known_people)
        speaker = str(answer.get("speaker") or "").strip()
        if who and not speaker:
            return False, NO_SPEAKER, text
        wrong = [n for n in who if not same_speaker(n, speaker) or not any(n in a["plain"] for a in found)]
        if wrong:
            return False, f"句子寫「{'、'.join(wrong)}」說的，原文的說話者是「{speaker[:20]}」", text
    known = set().union(*(grounding._values(a["text"]) for a in found))
    lost = [shown for shown, value in grounding._numbers(text) if value not in known]
    for m in ONE_DIGIT_RE.finditer(text):  # 出處檢查只看兩位數以上；席次、票差常是一位數
        same = [m.group(1), "零一二三四五六七八九"[int(m.group(1))]] + (["兩"] if m.group(1) == "2" else [])
        if not any(d + m.group(2) in a["plain"] or d + "個" + m.group(2) in a["plain"] for d in same for a in found):
            lost.append(m.group(0))
    if lost:
        return False, f"{NO_NUMBER}：{'、'.join(lost[:3])}", text
    if cites:
        ok = [c for c in cites if any(grounding._is_cited_outlet(c, a["source"], same_outlet) for a in found)]
        # 事情有根據、只是引錯媒體：摘要、當事人表態、消息源頭和陣營比較無關，出處直接改成真正有報的
        if not ok and (unit["where"] in ("stance", "summary") or "源頭" in unit["head"]):
            body = CITE_PAREN_RE.sub("", text).rstrip()
            end = body[-1:] if body[-1:] in "。；！？" else ""
            return True, "", body[:len(body) - len(end)] + f"（見{'、'.join(dict.fromkeys(a['source'] for a in found))}報導）" + end
        if not ok:
            return False, WRONG_OUTLET, text
        if any(not any(c in ok for c in _cites(m.group(0))) for m in CITE_PAREN_RE.finditer(text)):
            return False, WRONG_OUTLET, text  # 兩件事各引一家、只有一家對得上：另一件事沒有根據
        if len(ok) < len(cites):
            text = keep_cites(text, ok)
    return True, "", text


def unquote(text, arts):
    """引號裡的字不是報導原文（標題或內文都沒有）就拿掉引號：意思有根據，但不能當成原話。回傳 (新文字, 幾處)。"""
    n = 0

    def repl(m):
        nonlocal n
        pieces = [p for p in (plain(x) for x in re.split(r"…+|\.{3,}|⋯+", m.group(1))) if p]
        if sum(map(len, pieces)) < MIN_MARKED or all(any(p in a["plain"] for a in arts) for p in pieces):
            return m.group(0)
        n += 1
        return m.group(1)

    return QUOTED_RE.sub(repl, text), n


def party_from_text(who, arts):
    """對照表沒有的人：報導寫「國民黨立委王大明」這種緊接在名字前面的政黨。說法不一致、或寫「前」「退出」就不判斷。"""
    core = _who_core(who)
    if not 2 <= len(core) <= 4 or any(w in core for w in ("黨", "院", "府", "部", "會", "局", "署")):
        return ""
    seen = set()
    for a in arts:
        for m in re.finditer(re.escape(core), a["text"]):
            before = re.split(r"[，。；！？、\n「」]", a["text"][max(0, m.start() - 16):m.start()])[-1]
            hits = [(before.rfind(w), w) for w in PARTY_WORDS if w in before]
            if not hits:
                continue
            pos, word = max(hits)
            if re.search(r"前$|退出$|退$|脫離$", before[:pos]) or not PARTY_GAP_RE.fullmatch(before[pos + len(word):]):
                continue
            seen.add(PARTY_WORDS[word])
    return seen.pop() if len(seen) == 1 else ""


def parse_answers(raw):
    """AI 的 JSON 有時少一個逗號或尾巴多字：逐句撿出完整的物件，壞掉的那句不算。回傳 {句子編號: 回答}。"""
    try:
        items = json.loads(raw).get("units") or []
    except (ValueError, AttributeError):
        items, dec = [], json.JSONDecoder()
        for m in re.finditer(r'\{\s*"id"', raw or ""):
            try:
                items.append(dec.raw_decode(raw, m.start())[0])
            except ValueError:
                continue
    return {str(x.get("id")): x for x in items if isinstance(x, dict)}


def _may_be_opinion(unit):
    """有引述、出處、引號或當事人表態的句子，不接受「這只是評論」。"""
    return unit["where"] != "stance" and not (_cites(unit["text"]) or _marked(unit["text"]) or SPEECH_RE.search(NOT_SAID_RE.sub("", unit["text"])))


def _dodged(answer, unit):
    if not answer:
        return True
    verdict = str(answer.get("verdict") or "").lower()
    if verdict == "opinion":
        return not _may_be_opinion(unit)
    return verdict == "none" and bool(re.search(r"評論|分析|觀察|框架|綜合|單一", str(answer.get("why") or "")))


def drop_orphans(rows):
    """前一句拿掉後，下一句用「他」「該」「並」開頭會指到別人，一起拿掉。回傳拿掉的句子。"""
    out = []
    for r in rows:
        for parts in r.get("cells") or [r.get("parts") or []]:
            for prev, p in zip(parts, parts[1:]):
                if prev["drop"] and not p["drop"] and PRONOUN_RE.match(p["text"]):
                    p["drop"], p["why"] = True, "前一句拿掉後，這句的代名詞會指錯人"
                    if "id" not in p:
                        out.append({"where": r.get("field") or r["kind"], "text": p["text"].strip()[:80], "why": p["why"]})
    return out


def headline_summary(articles):
    """摘要整段沒有根據時：照列最多 3 家不同立場媒體的原標題。"""
    picked, tags = [], set()
    for a in articles or []:
        title = (a.get("title") or "").split(" - ")[0].strip()
        if title and a.get("source") and a.get("bias_tag") not in tags:
            tags.add(a.get("bias_tag"))
            picked.append("「" + re.sub(r"\s+", " ", title).replace("「", "『").replace("」", "』").replace("|", "｜") + f"」（{a['source']}）")
    return "本期報導的原標題：" + "、".join(picked[:3]) + "。"


def refill_summary(rows, articles):
    """事實摘要是必要欄位：拿掉後剩太少，就改列報導的原標題，不把沒根據的句子放回去。有補回傳 True。"""
    done = False
    for r in rows:
        if r.get("field") == "summary" and any(p["drop"] for p in r["parts"]) and len(plain(_join(r["parts"]))) < MIN_SUMMARY:
            r["parts"].append({"text": headline_summary(articles), "drop": False})
            done = True
    return done


def enforce(report_md, articles, excerpts, ask, same_outlet=grounding._same_name, known_people=(), check=None, trace=None):
    """拿掉沒有原文根據的句子。ask(prompt) 回傳 AI 的回答文字（JSON）；check(report) 回傳問題描述（空字串＝可以用）。
    trace 是清單時，把每一句的判斷和原文放進去（試跑時人工核對用）。
    回傳 (新報告, 紀錄)。"""
    rows, units = parse(report_md)
    info = {"mode": "enforce", "units": len(units), "removed": []}
    if not units:
        return report_md, info
    arts = article_list(articles, excerpts)
    answers = parse_answers(ask(build_prompt(units, arts)))
    if len(answers) * 2 < len(units):
        raise ValueError(f"AI 只回答 {len(answers)}／{len(units)} 句")
    # AI 有時把「比較各家寫法」整批當成評論不查：只針對這些句子再問一次，仍要過同樣的核對
    # 句子引甲媒體、AI 卻抄乙媒體，或抄的那幾則沒有句子裡的數字、沒填說話者：也再問一次
    again = [u for u in units if not answers.get(u["id"]) or (u["where"] != "stance" and _dodged(answers[u["id"]], u))
             or judge(u, answers[u["id"]], arts, same_outlet, known_people)[1].startswith((WRONG_OUTLET, NO_SPEAKER, NO_NUMBER))]
    if again:
        info["asked_again"] = len(again)
        try:
            second = parse_answers(ask(build_prompt(again, arts)))
            answers.update({u["id"]: second[u["id"]] for u in again if u["id"] in second})
        except Exception as e:  # noqa: BLE001  第二次失敗就用第一次的回答
            print(f"⚠️ 原文根據再問一次失敗：{e}")
    unquoted = cite_fixed = 0
    fixed = []
    for u in units:
        keep, why, text = judge(u, answers.get(u["id"]), arts, same_outlet, known_people)
        if trace is not None:
            a = answers.get(u["id"]) or {}
            trace.append(f"{'留' if keep else '刪'}｜{a.get('verdict')}｜{u['head'] + '：' if u['where'] == 'stance' else ''}{u['text'].strip()[:160]}"
                         + "".join(f"\n    ← {e.get('a')} {e.get('quote')}" for e in a.get("evidence") or [] if isinstance(e, dict)))
        if not keep:
            u["drop"], u["why"] = True, why
            continue
        if str(answers[u["id"]].get("verdict")).strip().lower() == "fix":
            fixed.append({"where": u["where"], "old": u["text"].strip()[:120], "new": text.strip()[:120]})
        else:
            cite_fixed += text != u["text"]
        u["text"], n = unquote(text, arts)
        unquoted += n
    orphans = drop_orphans(rows)
    if refill_summary(rows, articles):
        info["summary_titles"] = True
    party = []
    for r in rows:
        if r["kind"] != "stance" or r["parts"][0]["drop"] or r["pre"][1].startswith("🏛"):
            continue
        who = r["parts"][0]["head"]
        want = "" if any(n in who for n in known_people) else party_from_text(who, arts)
        if want and r["pre"][1] in ("🟦", "🟩", "⬜", "🟨") and want != r["pre"][1]:
            party.append(f"{who} {r['pre'][1]}→{want}")
            r["pre"][1] = want
    info["removed"] = [{"where": u["where"], "text": ((u["head"] + "：") if u["where"] == "stance" else "") + u["text"].strip()[:80],
                        "why": u["why"]} for u in units if u["drop"]] + orphans
    info.update({k: v for k, v in (("fixed", fixed), ("cite_fixed", cite_fixed), ("unquoted", unquoted), ("party_fixed", party)) if v})
    new = render(rows)
    problem = check(new) if check else ""
    if problem:
        info["reverted"] = problem
        return report_md, info
    return new, info


def summary_lines(info):
    """Actions Summary 用。"""
    if "error" in info:
        return [f"- ⚠️ 原文根據檢查：未完成，報告照原樣（{info['error']}）"]
    head = f"- 原文根據檢查：{info['units']} 句，拿掉 {len(info['removed'])} 句、縮短 {len(info.get('fixed', []))} 句"
    head += "".join(f"；{name} {info[k]}" for k, name in (("cite_fixed", "修正出處"), ("unquoted", "拿掉引號")) if k in info)
    if "party_fixed" in info:
        head += f"；黨籍照報導改正：{'、'.join(info['party_fixed'])}"
    if "summary_titles" in info:
        head += "；⚠️ 事實摘要找不到根據，改列報導原標題"
    if "reverted" in info:
        head += f"；⚠️ 拿掉後{info['reverted']}，改回原報告"
    return [head] + [f"  - 拿掉（{r['where']}）「{r['text']}」：{r['why']}" for r in info["removed"]] + [
        f"  - 縮短（{r['where']}）「{r['old']}」→「{r['new']}」" for r in info.get("fixed", [])]


def plant_errors(report_md, known_people=()):
    """試跑用：故意把報告改錯，看檢查抓不抓得到。當事人的話互換、其他欄位換掉說話的人、數字加 7。
    回傳 (改錯的報告, [(當事人或空字串, 改錯的內容)])。只在 --dry-run 使用，結果不會寫進任何檔案。"""
    rows, units = parse(report_md)
    planted = []
    stance = [u for u in units if u["where"] == "stance"]
    if len(stance) >= 2:
        texts = [u["text"] for u in stance]
        for u, t in zip(stance, texts[1:] + texts[:1]):
            u["text"] = t
            planted.append((u["head"], t.strip()))
    for u in units:
        if u["where"] == "stance":
            continue
        who = speakers_in(u["text"], [], known_people)
        other = next((n for n in known_people if len(n) == 3 and n not in report_md and all(n != p[1] for p in planted)), "")
        if who and other:
            u["text"] = u["text"].replace(who[0], other)
            planted.append(("", other))
            continue
        m = re.search(r"(?<![\d.])(\d{2,})((?:\.\d+)?(?:%|席|票|人|億|萬|件|案|元))", u["text"])
        if m and f"{int(m.group(1)) + 7}{m.group(2)}" not in report_md:
            wrong = f"{int(m.group(1)) + 7}{m.group(2)}"
            u["text"] = u["text"][:m.start()] + wrong + u["text"][m.end():]
            planted.append(("", wrong))
    return render(rows), planted


def still_wrong(planted, report_md):
    """改錯的內容還留在報告裡的有哪些。看錯的數字、錯的說話者還在不在，只改了引號或出處不算抓到。"""
    rows, _ = parse(report_md)
    said = [(r["parts"][0]["head"], _pairs(r["parts"][0]["text"])) for r in rows if r["kind"] == "stance"]
    out = []
    for who, text in planted:
        if not who:
            left = re.search(r"(?<![\d.])" + re.escape(text), report_md)
        else:
            left = any(h == who and len(p & _pairs(text)) >= 0.5 * max(1, len(p)) for h, p in said)
        if left:
            out.append(f"{who}：{text}" if who else text)
    return out
