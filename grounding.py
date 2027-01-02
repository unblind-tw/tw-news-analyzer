# -*- coding: utf-8 -*-
"""報告出處檢查：把報告裡的數字、職稱、「見○○報導」和本期抓到的資料比對。

2026-12-26 起本檔「只記錄」（2027-01-02 起對不上的句子由 cite_check.py 拿掉）：結果存在每期的 grounding 欄位，累積後和品質稽核對照，
誤報夠少才考慮退回重寫。不呼叫 AI、不連網路。

抓三種問題（寧可少報；立委、發言人、主席等常兼任的職稱不比對）：
- number：報告寫的「數字＋單位」，本期所有標題、導言、摘錄都找不到同一個數字。
- title ：資料裡這個人的職稱只有別種寫法，報告卻寫成另一個職稱（例：資料寫「副署長吳來益」，報告寫「副總長吳來益」）。
- cite  ：「見○○報導」的媒體不在本期來源清單；或同一句的數字只出現在別家媒體的內文，被引的那家抓到的內文沒有。

很多報導只抓得到標題，所以「找不到」不等於「寫錯」，只代表本期資料不能佐證。
"""
import re

UNITS = "元|%|席|票|人|名|歲|件|架|艘|公里|公噸|坪|戶"
CITE_RE = re.compile(r"[（(]見([^（）()。\n]{2,80})[）)]")
# 常見姓氏：職稱後面接的三個字，第一個字是姓氏才當人名（避免「議長選舉未」）
SURNAMES = set("陳林黃張李王吳劉蔡楊許鄭謝郭洪曾邱廖賴周徐蘇葉莊呂江何蕭羅高潘簡朱鍾游詹胡施沈余盧趙梁柯顏翁魏孫戴范方宋鄧杜侯曹薛傅丁卓馬溫董藍石蔣唐馮姚連康姜古童湯白涂尤巫韓龔嚴程孔倪歐阮管邵柳鄒伍牛瞿苗駱雷顧樊閻祝席饒焦俞虞簫裴殷辛梅耿")
# 出處常寫在句號後面：「事實。（見○○報導）」，要算在同一句
SENT_RE = re.compile(r"[^。；\n]+(?:[。；](?:\s*[（(]見[^（）()\n]*[）)][。；]?)?)?")
# 長的在前：「副署長」要比「署長」先比到
TITLES = sorted([
    "副總統", "總統", "行政院副院長", "行政院長", "立法院副院長", "立法院長", "副院長", "院長", "秘書長", "副秘書長",
    "副部長", "部長", "次長", "政務次長", "常務次長", "署長", "副署長", "局長", "副局長", "副處長", "處長", "副參謀總長", "參謀總長", "副總長", "總長",
    "副主任委員", "主任委員", "副主委", "主委", "委員", "發言人", "市長", "副市長", "縣長", "副縣長", "議長", "副議長", "立委",
    "市議員", "縣議員", "議員", "黨主席", "副主席", "主席", "總召", "副總召", "幹事長", "書記長", "律師", "教授",
    "檢察官", "法官", "檢察總長", "董事長", "總經理", "里長", "醫師",
], key=len, reverse=True)
TITLE_RE = re.compile("|".join(TITLES))
# 只比對這些「一個人通常只會有一個」的首長職稱；立委、議員、發言人、主席等常常兼任，不比
EXCLUSIVE = {"總統", "副總統", "行政院長", "行政院副院長", "立法院長", "立法院副院長", "院長", "副院長", "副部長", "部長", "次長", "政務次長",
             "常務次長", "署長", "副署長", "局長", "副局長", "副處長", "處長", "參謀總長", "副參謀總長", "檢察總長", "總長", "副總長",
             "主任委員", "副主任委員", "主委", "副主委", "市長", "副市長", "縣長", "副縣長", "議長", "副議長"}
# 同一個職位的不同寫法，不算不一樣
SAME = [{"主任委員", "主委"}, {"副主任委員", "副主委"},
        {"院長", "行政院長"}, {"院長", "立法院長"}, {"副院長", "行政院副院長"}, {"副院長", "立法院副院長"},
        {"次長", "政務次長"}, {"次長", "常務次長"}, {"副部長", "次長"}, {"副部長", "政務次長"}, {"副部長", "常務次長"},
        {"總長", "參謀總長"}, {"總長", "檢察總長"}, {"副總長", "副參謀總長"}]
# 「前台北市長」「前民眾黨主席」：前和職稱之間可以夾機關、縣市名
FORMER_RE = re.compile(r"(?:(?<![日目先之以稍早])前[一-鿿]{0,6}|前任[一-鿿]{0,6}|時任[一-鿿]{0,6}|曾任[一-鿿]{0,6}|(?:卸任|(?<!標)準|代理)[一-鿿]{0,6})$")
# 姓氏開頭但不是人名的詞（「議長藍白合作」）
NOT_NAME_RE = re.compile(r"^(?:藍[白綠營委軍]|江山|高[層度]|王牌|黃[牌金]|白[營委]|連[任署線續同]|施[政壓]|高[票喊調雄]|游說|程序|管[理制]|石油|方[案式面]|溫[和情]|歐[盟洲美]|湯匙|顧[問及慮])")
MAX_PER_KIND = {"title": 4, "cite": 4, "number": 6}


_FULL = str.maketrans("０１２３４５６７８９．％", "0123456789.%")
_CN = {"零": 0, "〇": 0, "一": 1, "二": 2, "兩": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_SMALL = {"十": 10, "百": 100, "千": 1000}
_BIG = {"萬": 10 ** 4, "億": 10 ** 8, "兆": 10 ** 12}
VALUE_RE = re.compile(r"(?:\d+(?:\.\d+)?[千百]?[兆億萬]?)+|[零〇一二兩三四五六七八九十百千萬億兆]{2,}|十")


def _norm(text):
    """全形數字轉半形、拿掉千分位。"""
    text = (text or "").translate(_FULL)
    text = re.sub(r"(?<![\d,，])\d{1,3}(?:[,，]\d{3})+(?!\d)", lambda m: re.sub("[,，]", "", m.group(0)), text)
    text = re.sub(r"(?<=[\d千百萬億兆])[ \t]*[多餘]?[ \t]*(?=[千百萬億兆])", "", text)  # 「2,000 萬」「2700多萬」
    # 「一一三席」→「113席」；「一百零五」不動
    text = re.sub(r"(?<![十百千萬億兆])[零〇一二三四五六七八九]{2,}(?![十百千])", lambda m: "".join(str(_CN[c]) for c in m.group(0)), text)
    return re.sub(r"(?<=[億兆])[ \t]+(?=\d+(?:\.\d+)?[千百]?[萬億])", "", text)  # 「1 億 2000 萬」；「300億 2026年」不黏


def _value(token):
    """「1億2000萬」「3千萬」「兩千五百萬」→ 數值；看不懂回傳 None。"""
    m = re.fullmatch(r"(.*[千萬億兆])([\d一二三四五六七八九])", token)
    if m:  # 「3萬5」＝3萬5千
        digit = _CN.get(m.group(2)) or int(m.group(2))
        return _value(m.group(1)) + digit * {**_SMALL, **_BIG}[m.group(1)[-1]] / 10
    total, section, num = 0.0, 0.0, None
    for part in re.findall(r"\d+(?:\.\d+)?|.", token):
        if part[0].isdigit():
            num = float(part)
        elif part in _CN:
            num = _CN[part]
        elif part in _SMALL:
            section += (1 if num is None else num) * _SMALL[part]
            num = None
        elif part in _BIG:
            section += num or 0
            total += (section or 1) * _BIG[part]
            section, num = 0.0, None
        else:
            return None
    value = total + section + (num or 0)
    return float(round(value)) if value >= 10 ** 4 else round(value, 4)  # 大數取整數，避免浮點誤差（4.35兆）


def _values(text):
    """一段文字裡所有數字的數值。"""
    text = _norm(text)
    out = {v for v in (_value(m.group(0)) for m in VALUE_RE.finditer(text)) if v is not None}
    # 「4成」「四成五」＝40%、45%
    digit = {**_CN, **{str(n): n for n in range(10)}}
    for m in re.finditer(r"(?<![\d.])([\d一二兩三四五六七八九])成([\d一二三四五六七八九])?", text):
        out.add(float(digit[m.group(1)] * 10 + (digit[m.group(2)] if m.group(2) else 0)))
    return out


def _numbers(text):
    """報告裡要查的數字：[(顯示文字, 數值)]。只查有單位、兩位數以上的。"""
    out = []
    for m in re.finditer(r"((?:\d+(?:\.\d+)?[千百]?[兆億萬]?)+)\s*(" + UNITS + r")?", _norm(text)):
        token, unit = m.group(1), m.group(2) or ""
        if not unit and token[-1].isdigit():
            continue
        if len(re.sub(r"\D", "", token)) >= 2:
            out.append((token + unit, _value(token)))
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
        before = text[max(0, m.start() - 16):m.start()]
        after = text[m.end():m.end() + 6]
        hits = [t for t in TITLES if before.endswith(t)]
        if hits and not FORMER_RE.search(before[:-len(hits[0])]):
            found.add(hits[0])
        am = TITLE_RE.match(after)
        if am:
            found.add(am.group(0))
    return found


def find_title_mismatch(body, source_text):
    issues, seen = [], set()
    for m in TITLE_RE.finditer(body):
        title, start = m.group(0), m.start()
        if title not in EXCLUSIVE or FORMER_RE.search(body[max(0, start - 10):start]):
            continue
        name = re.match(r"[一-鿿]{3}", body[m.end():m.end() + 3])
        if not name:
            continue
        name = name.group(0)
        if name[0] not in SURNAMES or NOT_NAME_RE.match(name):
            continue
        if (title, name) in seen:
            continue
        seen.add((title, name))
        near = _titles_near(name, source_text)
        if near and near <= EXCLUSIVE and not any(_same_title(title, t) for t in near):
            issues.append({"kind": "title", "quote": f"{title}{name}", "problem": f"本期資料寫的是{'、'.join(sorted(near))}"})
    return issues


def _cited(text):
    """「見A、B報導」→ [A, B]"""
    out = []
    for m in CITE_RE.finditer(text):
        if not re.search(r"報導(?!者)", m.group(1)):
            continue
        for x in re.split(r"[、，,及與和]|以及", m.group(1)):
            x = re.sub(r"(?:等)?(?:媒體)?(?:的)?(?:報導(?!者).*)?$", "", x.strip()).removeprefix("見").strip()
            if len(x) >= 2:
                out.append(x)
    return out


def _same_name(a, b):
    """沒有提供媒體對照時用的簡單比對。"""
    a, b = a.replace(" ", "").lower(), (b or "").replace(" ", "").lower()
    return bool(a and b) and (a in b or b in a)


# 報紙和自家網站名稱不同，但報導互通，出處檢查當成同一家（媒體光譜維持分開，不影響分組）
FAMILY = ({"聯合報", "聯合新聞網", "udn"}, {"中時", "中國時報"}, {"自由時報", "自由電子報"})


def _is_cited_outlet(cited, source, same_outlet):
    a, b = cited.lower(), source.lower()
    # 簡稱：「聯合」「中時」「民視」是來源名稱的開頭；「中央」分不出是中央社還是中央廣播電臺，不用這條
    if len(a) >= 2 and a != "中央" and b.startswith(a):
        return True
    return same_outlet(cited, source) or any(any(k in a for k in f) and any(k in b for k in f) for f in FAMILY)


def check_grounding(report_md, articles, excerpts, same_outlet=_same_name):
    """articles：[{source, title, snippet}]；excerpts：[{source, title, excerpt, kind}]。
    same_outlet(報告寫的媒體, 來源名稱)：判斷是不是同一家。
    回傳 {"mode", "numbers", "cites", "counts", "issues"}。"""
    body = _norm(_body(report_md))
    texts = [(a.get("source") or "", f"{a.get('title', '')} {a.get('snippet') or ''}", False) for a in articles or []]
    texts += [(e.get("source") or "", f"{e.get('title', '')} {e.get('excerpt', '')}", e.get("kind") == "page")
              for e in excerpts or []]
    texts = [(s, _norm(t), _values(t), page) for s, t, page in texts if s]
    known = set().union(*(v for _, _, v, _ in texts)) if texts else set()
    found, seen = {"title": [], "cite": [], "number": []}, set()

    def add(kind, quote, problem):
        if (kind, quote) not in seen:
            seen.add((kind, quote))
            found[kind].append({"kind": kind, "quote": quote, "problem": problem})

    n_numbers = 0
    for line in body.split("\n"):
        for sent in SENT_RE.findall(line):
            cites = _cited(sent)
            for shown, value in _numbers(sent):
                n_numbers += 1
                if value not in known:
                    add("number", shown, "本期資料找不到這個數字")
                    continue
                # 被引的每一家都有抓到內文，那幾家的標題、導言、內文都沒有這個數字，別家內文才有：出處可能寫錯
                own = [[(v, p) for s, _, v, p in texts if _is_cited_outlet(c, s, same_outlet)] for c in cites]
                if cites and all(any(p for _, p in o) for o in own) \
                        and not any(value in v for o in own for v, _ in o) \
                        and any(value in v for _, _, v, p in texts if p):
                    add("cite", f"{shown}（見{'、'.join(cites)}報導）", "被引媒體的內文沒有這個數字，別家內文才有")
    cited = list(dict.fromkeys(_cited(body)))
    for c in cited:
        if texts and not any(_is_cited_outlet(c, s, same_outlet) for s, _, _, _ in texts):
            add("cite", f"見{c}報導", "這家媒體不在本期來源清單")
    found["title"] = find_title_mismatch(body, "\n".join(t for _, t, _, _ in texts))
    counts = {k: len(v) for k, v in found.items()}
    return {"mode": "record", "numbers": n_numbers, "cites": len(cited), "counts": counts,
            "issues": [i for k, n in MAX_PER_KIND.items() for i in found[k][:n]]}


def summary_line(info):
    """Actions Summary 用的一行。"""
    if "error" in info:
        return f"- 出處檢查（只記錄）：未完成（{info['error']}）"
    c = info["counts"]
    line = f"- 出處檢查（只記錄）：數字 {c['number']}、職稱 {c['title']}、出處 {c['cite']} 個可疑（共查數字 {info['numbers']}、媒體 {info['cites']}）"
    if info["issues"]:
        line += "：" + "；".join(f"「{i['quote']}」{i['problem']}" for i in info["issues"][:5])
    return line
