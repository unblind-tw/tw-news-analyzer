# -*- coding: utf-8 -*-
"""報告出處檢查：把報告裡的數字、職稱、「見○○報導」和本期抓到的資料比對。

2026-12-26 起先「只記錄、不擋報告」：結果存在每期的 grounding 欄位，累積後和品質稽核對照，
誤報夠少才考慮退回重寫。不呼叫 AI、不連網路。

抓三種問題（寧可少報）：
- number：報告寫的「數字＋單位」，本期所有標題、導言、摘錄都找不到同一個數字。
- title ：資料裡這個人的職稱只有別種寫法，報告卻寫成另一個職稱（例：資料寫「副署長吳來益」，報告寫「副總長吳來益」）。
- cite  ：「見○○報導」的媒體不在本期來源清單；或同一句的數字只出現在別家媒體的內文，被引的那家抓到的內文沒有。

很多報導只抓得到標題，所以「找不到」不等於「寫錯」，只代表本期資料不能佐證。
"""
import re

UNITS = "萬|億|兆|元|%|％|席|票|人|名|歲|件|架|艘|公里|公噸|坪|戶"
NUM_RE = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(" + UNITS + r")")
CITE_RE = re.compile(r"[（(]見([^（）()。\n]{2,60}?)(?:等)?報導")
# 常見姓氏：職稱後面接的三個字，第一個字是姓氏才當人名（避免「議長選舉未」）
SURNAMES = set("陳林黃張李王吳劉蔡楊許鄭謝郭洪曾邱廖賴周徐蘇葉莊呂江何蕭羅高潘簡朱鍾游詹胡施沈余盧趙梁柯顏翁魏孫戴范方宋鄧杜侯曹薛傅丁卓馬溫董藍石蔣唐馮姚連康姜古童湯白涂尤巫韓龔嚴程孔倪歐阮管邵柳鄒伍牛瞿苗駱雷")
SENT_RE = re.compile(r"[^。；\n]+[。；]?")
# 長的在前：「副署長」要比「署長」先比到
TITLES = sorted([
    "副總統", "總統", "行政院副院長", "行政院長", "立法院副院長", "立法院長", "副院長", "院長", "秘書長", "副秘書長",
    "部長", "次長", "政務次長", "常務次長", "署長", "副署長", "局長", "副局長", "處長", "參謀總長", "副總長", "總長",
    "主任委員", "副主委", "主委", "委員", "發言人", "市長", "副市長", "縣長", "副縣長", "議長", "副議長", "立委",
    "市議員", "縣議員", "議員", "黨主席", "副主席", "主席", "總召", "副總召", "幹事長", "書記長", "律師", "教授",
    "檢察官", "法官", "檢察總長", "董事長", "總經理", "里長", "醫師",
], key=len, reverse=True)
TITLE_RE = re.compile("|".join(TITLES))
# 同一個職位的不同寫法，不算不一樣
SAME = [{"主任委員", "主委"}, {"主席", "黨主席"}, {"院長", "行政院長", "立法院長"}, {"次長", "政務次長", "常務次長"},
        {"議員", "市議員", "縣議員"}, {"副議長", "議員", "市議員", "縣議員"}, {"議長", "議員", "市議員", "縣議員"},
        {"總統", "黨主席", "主席"}, {"總長", "參謀總長", "檢察總長"}, {"副院長", "行政院副院長", "立法院副院長"},
        {"總召", "委員", "立委", "幹事長", "書記長", "副總召"}]
FORMER = ("前", "前任", "時任", "曾任", "卸任", "準", "代理")
MAX_ITEMS = 8


def _norm(text):
    return (text or "").replace(",", "").replace("％", "%")


def _numbers(text):
    """[(數字字串, 單位)]；去千分位、去小數尾端的 0。"""
    out = []
    for m in NUM_RE.finditer(text or ""):
        n = m.group(1).replace(",", "")
        if "." in n:
            n = n.rstrip("0").rstrip(".")
        out.append((n, m.group(2).replace("％", "%")))
    return out


def _digit_set(text):
    """資料裡所有阿拉伯數字（不看單位），用來判斷報告的數字有沒有依據。"""
    out = set()
    for m in re.finditer(r"\d[\d,]*(?:\.\d+)?", text or ""):
        n = m.group(0).replace(",", "").rstrip(",")
        if "." in n:
            n = n.rstrip("0").rstrip(".")
        out.add(n)
    return out


def _body(report_md):
    """拿掉可靠度評分的「（20/25分）」和時間軸那一行，避免把評分、時間當成新聞數字。"""
    lines = []
    for line in (report_md or "").split("\n"):
        if "傳播時間軸" in line:
            continue
        lines.append(re.sub(r"[（(]\s*\d+\s*/\s*25\s*分?\s*[）)]", "", line))
    return "\n".join(lines)


def _same_title(a, b):
    return a == b or any(a in g and b in g for g in SAME)


def _titles_near(name, text):
    """資料裡緊接在人名前、後的職稱。回傳 (職稱集合)。"""
    found = set()
    for m in re.finditer(re.escape(name), text):
        before = text[max(0, m.start() - 8):m.start()]
        after = text[m.end():m.end() + 6]
        hits = [t for t in TITLES if before.endswith(t)]
        if hits:
            found.add(hits[0])
        am = TITLE_RE.match(after)
        if am:
            found.add(am.group(0))
    return found


def find_title_mismatch(body, source_text):
    issues, seen = [], set()
    for m in TITLE_RE.finditer(body):
        title, start = m.group(0), m.start()
        if body[:start].endswith(FORMER):
            continue
        name = re.match(r"[一-鿿]{3}", body[m.end():m.end() + 3])
        if not name:
            continue
        name = name.group(0)
        if name[0] not in SURNAMES:
            continue
        if (title, name) in seen:
            continue
        seen.add((title, name))
        near = _titles_near(name, source_text)
        if near and not any(_same_title(title, t) for t in near):
            issues.append({"kind": "title", "quote": f"{title}{name}", "problem": f"本期資料寫的是{'、'.join(sorted(near))}"})
    return issues


def _cited(text):
    """「見A、B報導」→ [A, B]"""
    out = []
    for m in CITE_RE.finditer(text):
        out += [x.strip() for x in re.split(r"[、，,及與和]|以及", m.group(1)) if x.strip()]
    return out


def _outlet_match(name, source):
    a, b = name.replace(" ", ""), (source or "").replace(" ", "")
    return bool(a) and (a in b or b in a or (len(a) >= 2 and a[:2] == b[:2]))


def check_grounding(report_md, articles, excerpts):
    """articles：[{source, title, snippet}]；excerpts：[{source, title, excerpt, kind}]。
    回傳 {"checked": {...}, "issues": [...], "counts": {...}}。"""
    body = _body(report_md)
    by_article = [(a.get("source", ""), f"{a.get('title', '')} {a.get('snippet') or ''}") for a in articles or []]
    by_excerpt = [(e.get("source", ""), f"{e.get('title', '')} {e.get('excerpt', '')}", e.get("kind") == "page")
                  for e in excerpts or []]
    all_text = _norm("\n".join([t for _, t in by_article] + [t for _, t, _ in by_excerpt]))
    digits = _digit_set(all_text)
    issues, seen = [], set()

    n_numbers = 0
    for line in body.split("\n"):
        for sent in SENT_RE.findall(line):
            nums = [(n, u) for n, u in _numbers(sent) if len(n.replace(".", "")) >= 2]
            cites = _cited(sent)
            pages = [(s, _digit_set(_norm(t))) for s, t, is_page in by_excerpt if is_page]
            for n, u in nums:
                n_numbers += 1
                if n not in digits:
                    if ("number", n, u) not in seen:
                        seen.add(("number", n, u))
                        issues.append({"kind": "number", "quote": f"{n}{u}", "problem": "本期資料找不到這個數字"})
                    continue
                # 被引的每一家都有抓到內文、內文都沒有這個數字，但別家內文有：出處可能寫錯
                got = [d for c in cites for s, d in pages if _outlet_match(c, s)]
                if cites and len(got) >= len(cites) and not any(n in d for d in got) and any(n in d for _, d in pages):
                    if ("cite", n, u) not in seen:
                        seen.add(("cite", n, u))
                        issues.append({"kind": "cite", "quote": f"{n}{u}（見{'、'.join(cites)}報導）",
                                       "problem": "被引媒體的內文沒有這個數字，別家內文才有"})
    n_cites = 0
    outlets = [s for s, _ in by_article] + [s for s, _, _ in by_excerpt]
    for c in dict.fromkeys(_cited(body)):
        n_cites += 1
        if outlets and not any(_outlet_match(c, s) for s in outlets):
            issues.append({"kind": "cite", "quote": f"見{c}報導", "problem": "這家媒體不在本期來源清單"})
    issues += find_title_mismatch(body, all_text)
    counts = {k: sum(i["kind"] == k for i in issues) for k in ("number", "title", "cite")}
    return {"mode": "record", "numbers": n_numbers, "cites": n_cites, "counts": counts, "issues": issues[:MAX_ITEMS]}


def summary_line(info):
    """Actions Summary 用的一行。"""
    if info.get("error"):
        return f"- 出處檢查（只記錄）：未完成（{info['error']}）"
    c = info["counts"]
    line = f"- 出處檢查（只記錄）：數字 {c['number']}、職稱 {c['title']}、出處 {c['cite']} 個可疑（共查數字 {info['numbers']}、媒體 {info['cites']}）"
    if info["issues"]:
        line += "：" + "；".join(f"「{i['quote']}」{i['problem']}" for i in info["issues"][:5])
    return line
