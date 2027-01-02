# -*- coding: utf-8 -*-
"""出處核對：報告寫「某媒體報導某事」，那家媒體要真的有寫；對不上就重寫，仍對不上就刪掉。

2027-01-02 使用者決定從「只記錄」改成「對不上就擋」。稽核時最常見的嚴重錯誤是出處：事情是真的，
但引的媒體沒寫。evidence.py 只要求「有一段原文來自被引的媒體」，一句寫兩件事、只有一件是那家寫的，就會漏掉。

做法（接在 evidence.py 後面）：
1. 挑出有「見○○報導」、或直接寫出媒體名稱的句子，請 AI 把每句拆成一件一件事，
   每件事從「句子說有寫的那家媒體」逐字抄原句；那家沒寫、別家有寫，就抄別家的。
2. 程式核對抄的原句在不在、是不是那家媒體的。另外，引號裡的原話只出現在別家、沒出現在被引的媒體，也算對不上。
3. 對不上的句子改一次：全部都在別家找得到時，改成真正有寫的媒體；否則請 AI 刪掉沒根據的部分（只能刪，不能加）。
   改完再核對一次，仍對不上就拿掉那一句。
4. 數字、職稱、媒體不在來源清單（grounding.py 抓到的）：數字、出處拿掉那一句；「副市長／市長」這種照報導改正，
   其他職稱不合只留紀錄（可能是剛換職務）。

對藍、綠、白規則一樣。AI 呼叫失敗時保留原報告並留紀錄，不讓整期產不出來。
只看得到標題、導言和部分內文：那家媒體其實有寫、只是沒抓到內文的，也會被拿掉（寧可少寫）。
"""
import json
import re

import evidence as ev
import grounding

# 只有整筆都是形容寫法才略過；「客觀報導總統已簽署法案」還是要查
STYLE_RE = re.compile(r"[^，。]{0,16}?(?:(?:平實|詳實|客觀|完整)(?:地|的)?(?:記錄|報導|呈現|整理)?(?:了)?(?:各方|各政黨|各陣營|各界)?(?:的)?(?:說法|反應|立場)?"
                      r"|(?:偏重|側重|著重|聚焦於?|從|以)[^，。]{0,8}(?:角度|面向|觀點)(?:切入|出發|報導)?)")
# 「UDN、中時則較少提到」說的是沒報；「指出未來三年」「報導藍營沒有提出配套」是報導內容，照樣要查
LACK_RE = re.compile(r"(?:新聞網|新聞雲|新聞|電子報)?(?:報導|媒體)?(?:[、與和及][^，。；、與和及]{2,10}?)*(?:等)?(?:媒體|報導)?(?:中|裡)?(?:則|均|都|也|卻)*(?:相對|比較)?"
                     r"(?:(?:較少|鮮少|很少|未|並未|沒有|不)(?:明確|特別|完整|詳細)?(?:提|報導|著墨|強調|寫|說明|交代|呈現|觸及|引述)|淡化|忽略|略過)")
# 沒有書名號的媒體名稱：前後文要像在講媒體，才不會把「網路上報名」「公視預算」當成出處
NAME_BEFORE = re.compile(r"(?:^|[如像據依由、與和及，。；：（(「』」）)\s]|媒體|而|但|(?:泛[藍綠白]|傾向|陣營|媒體)的)$")
REPORT = (r"(?:報導|指出|提到|提及|強調|聚焦|引述|引用|轉述|著重|側重|偏重|關注|凸顯|突顯|點出|披露|描述|記錄|刊出|刊登|直指|指稱|所報|回顧|分析|列出|列舉|還原|解讀|呈現|整理"
          r"|[將把][^，。；]{0,12}(?:焦點|重點|重心|解讀)|[以從][^，。；]{0,20}(?:角度|面向|為題|標題|切入|報導|描述|形容|呈現))")
# 媒體自己是新聞主角時（「公視的預算遭凍結」「公視與文化部協商」）不算出處，所以「的」「等」「與」後面也要接報導相關的字
NAME_AFTER = re.compile(r"(?:新聞網|新聞雲|新聞|電子報)?\s*(?:[（(](?:公媒|商業|泛)[^（）()]{0,6}[）)])?(?:[）)「]|[、與和及][^，。；（）()]{1,40}[）)]"
                        r"|(?:也|則|亦|特別|並|皆|均|都|多|主要|僅|只|另|額外|平實|客觀|詳實|地|進一步|大幅|同樣|同時|同步|選擇|鮮明|直接|明確|詳細|完整)*" + REPORT +
                        r"|的(?:報導|標題|內文|角度|觀點|框架)|等[^，。；]{0,8}(?:媒體|報導|" + REPORT + r")|[、與和及][^，。；]{1,40}?" + REPORT + ")")
SUFFIX_RE = re.compile(r"(?:新聞網|新聞雲|新聞|電子報)$")
LATIN_TAIL_RE = re.compile(r"(?<=[一-鿿])[\s\-]*[A-Za-z][A-Za-z .']*$")   # 「中央社 CNA」「公視新聞網 PNN」
LATIN_HEAD_RE = re.compile(r"^[A-Za-z]+\s+(?=[一-鿿]{4})")             # 「Rti 中央廣播電臺」
NOT_SHORT = {"聯合", "中央", "今日", "自由", "知", "大紀元"}
# 「副市長」「市長」這種一字之差，才由程式直接照報導改；接任、調任等職務正在變動的不碰
MOVING_RE = re.compile(r"新任|接任|調任|出任|轉任|升任|將任|擬任|卸任|候任|當年|時任|曾|原|準|前")
MIN_QUOTED = 4   # 引號裡至少幾個字才當成原話核對
LIST_RE = re.compile(r"上榜媒體|^\s*(?:泛藍|泛綠|泛白|公媒)[^：:，。]{0,20}[：:]?\s*$")  # 表格寫成清單時，列媒體名稱的那一行
BOOK_RE = re.compile(r"《([^》]{2,20})》")
OTHER_CAMP = {"blue": ("blue", "white"), "green": ("green",)}


def _aliases(source):
    """來源名稱去掉英文名、「新聞網」這類字尾後的簡稱，報告常這樣寫。"""
    names = {source, LATIN_TAIL_RE.sub("", source).strip(), LATIN_HEAD_RE.sub("", source).strip()}
    names |= {SUFFIX_RE.sub("", n).strip() for n in names}
    names |= {k2 for f in grounding.FAMILY if any(k in source.lower() for k in f) for k in f for k2 in (k, k.upper())}  # 聯合報＝聯合新聞網
    return {n for n in names if len(n) >= 2 and n not in NOT_SHORT}


def _names_in(text, sources, same_outlet, lacking=False):
    """正文直接寫出的媒體（報導裡說它寫了什麼）；「UDN較少提到…」說的是它沒寫，不算（lacking=True 時只回傳這種）。"""
    hits = [(m.start(), m.end(), m.group(1).strip()) for m in BOOK_RE.finditer(text)
            if any(grounding._is_cited_outlet(m.group(1).strip(), s, same_outlet) for s in sources)]
    # 簡稱比對不到來源時，用來源的全名
    names = {n: n if grounding._is_cited_outlet(n, s, same_outlet) else s for s in sources for n in _aliases(s)}
    for n in sorted(names, key=len, reverse=True):
        for m in re.finditer(re.escape(n), text):
            if not any(a < m.end() and m.start() < b for a, b, _ in hits) \
                    and NAME_BEFORE.search(text[:m.start()]) and (NAME_AFTER.match(text[m.end():]) or LACK_RE.match(text[m.end():])):
                hits.append((m.start(), m.end(), names[n]))
    return [n for _, end, n in sorted(hits) if bool(LACK_RE.match(text[end:])) == lacking]


def outlets_in(text, sources, same_outlet):
    """句子引了哪些媒體：(括號出處, 正文直接寫出的媒體)。正文只認本期來源清單裡的媒體。"""
    body = ev.CITE_PAREN_RE.sub("", ev.paren_cites(text))
    return list(dict.fromkeys(ev._cites(text))), list(dict.fromkeys(_names_in(body, sources, same_outlet)))


def split_parts(unit, sources, same_outlet):
    """一句有兩個以上「（見○○報導）」時，每個括號只負責它前面那一段，分開核對。接起來等於原句。"""
    text = ev.paren_cites(unit["text"])
    marks = list(ev.CITE_PAREN_RE.finditer(text))
    cuts = [0] + [m.end() for m in marks[:-1]] + [len(text)]
    unit["parts"], lead = [], ""
    for i, (a, b) in enumerate(zip(cuts, cuts[1:])):
        part = {"id": f"{unit['id']}-{i + 1}", "where": unit["where"], "head": unit["head"], "text": lead + text[a:b]}
        part["cites"], part["named"] = outlets_in(part["text"], sources, same_outlet)
        part["outlets"] = list(dict.fromkeys(part["cites"] + part["named"]))
        # 已經認出一家，句子裡還有別家的名字、但寫法認不出來：那家有寫也算，免得把對的刪掉
        body = ev.CITE_PAREN_RE.sub("", part["text"])
        known = part["named"] + _names_in(body, sources, same_outlet, lacking=True)
        part["loose"] = [s for s in sources if any(n in body for n in _aliases(s)) and not any(
            grounding._is_cited_outlet(k, s, same_outlet) or _aliases(k) & _aliases(s) for k in known)] if part["named"] else []
        if part["outlets"]:
            unit["parts"].append(part)
            lead = ""
        elif unit["parts"]:
            unit["parts"][-1]["text"] += part["text"]
        else:
            lead = part["text"]
    return bool(unit["parts"])


def _said(u):
    """當事人表態要連「是誰說的」一起查。"""
    return f"{u['head']}說：{u['text'].strip()}" if u["where"] == "stance" and u["head"] else u["text"].strip()


def build_prompt(units, arts):
    sents = "\n".join(f"{u['id']}｜引用的媒體：{'、'.join(u['outlets'])}｜{_said(u)}" for u in units)
    data = "\n\n".join(f"[{a['id']}] {a['source']}\n{a['text'].strip()}" for a in arts)
    return f"""你是查證編輯，只查一件事：句子說「某媒體有報導」的內容，那家媒體是不是真的有寫。

把【待查句子】每一句拆成一件一件可以查的事（claims），不可以漏掉：每個事件、動作、說法、引號裡的原話、數字、細節都各算一件。
一件事裡不可以用「與」「及」「以及」「並」「、」連著兩件：「安理會召開緊急會議與中俄譴責細節」要拆成三筆「安理會已經召開緊急會議」「中國譴責」「俄羅斯譴責」。標題只寫到其中一件，其他幾件就是沒有寫。
每一件事填：
- "claim"：這件事，照句子的意思寫，不可以改得比較模糊。
- "by"：句子說是哪一家寫的，從「引用的媒體」裡選一家。句子說好幾家都寫了同一件事（例如「甲報與乙報都提到…」），就每家各填一筆；句子後面的括號列了好幾家、沒有說哪件事是哪一家寫的，也是每家各填一筆，claim 的字要完全一樣。
  例外：「泛藍媒體多聚焦甲事，較少提到乙事（見○○報導）」這種句子，○○只負責乙事；甲事是整個陣營在報的，抄任何一家的原文都可以。
- "a" 和 "quote"：先在 by 那家媒體的報導裡找，逐字照抄原文（10～60 字，不可改字、不可拼接）。那家沒有寫、別家有寫，就抄別家的。都沒有就留空字串。
- "same"：抄的原文是不是真的在講這件事，true 或 false。原文只寫「要求開會」，句子寫「已經開會」，就是 false；說話的人不同、批評的對象不同、時間先後相反、語氣比原文絕對，也是 false。

不用列的：整個陣營或某家媒體「較少提到」「沒有提到」什麼（要列的是真正有報導的那家寫了什麼）、「聚焦」「強調」「激烈」「平實報導」「偏重○○角度」這類形容（但「聚焦甲事」的甲事要列）、我們自己的推論。
寧可嚴格：只有大致相關、沒有真的寫到，就不算。

只輸出 JSON，每一句都要有：
{{"units":[{{"id":"C1-1","claims":[{{"claim":"…","by":"媒體名稱","a":"A3","quote":"逐字照抄的原文","same":true}}]}}]}}

【待查句子】
{sents}

【報導資料】
{data}
"""


def build_fix_prompt(units, arts):
    sents = "\n".join(f"{u['id']}｜{_said(u)}\n  對不上的地方：{u['problem']}" for u in units)
    data = "\n\n".join(f"[{a['id']}] {a['source']}\n{a['text'].strip()}" for a in arts)
    return f"""你是編輯。下面每一句，都有一部分內容不是它引的媒體寫的。請改寫：**只能刪**掉對不上的部分，留下被引媒體真的有寫的，不可以加入新內容、換說法或換媒體，原本的「（見○○報導）」要保留。
刪掉後句子不通順、意思變了，或沒有剩下完整的事，fix 就留空字串。evidence 從被引媒體的報導逐字照抄支持的原文。

只輸出 JSON：
{{"units":[{{"id":"C1","fix":"改寫後的句子","evidence":[{{"a":"A3","quote":"逐字照抄的原文"}}]}}]}}

【要改的句子】
{sents}

【報導資料】
{data}
"""


def _focus(part):
    """盲點「泛藍媒體多聚焦甲事，較少提到乙事（見○○報導）」：回傳（甲事那段, 其餘）。甲事不是○○要負責的。"""
    m = re.match(r"[^。；]*?(?:媒體|報導|陣營|讀者|受眾)[^，。；]{0,8}(?:聚焦|強調|著重|側重|偏重|集中|關注|報導)[^。；]*?(?=[，,][^，。；]{0,12}?(?:較少|鮮少|很少|未|沒有|淡化|忽略|略過))", part["text"])
    return (m.group(0), part["text"][m.end():]) if m and part["where"] == "blind" else ("", part["text"])


def quoted_elsewhere(unit, arts, same_outlet):
    """引號裡的原話：別家有、被引的媒體都沒有。回傳那些原話。"""
    own = [a for a in arts if a["source"] in unit.get("loose", ()) or any(grounding._is_cited_outlet(o, a["source"], same_outlet) for o in unit["outlets"])]
    out = []
    for q in ev.QUOTED_RE.findall(_focus(unit)[1]):
        p = ev.plain(q)
        if len(p) >= MIN_QUOTED and any(p in a["plain"] for a in arts) and not any(p in a["plain"] for a in own):
            out.append(q)
    return out


def _is_style(claim):
    """「平實記錄各方說法」「偏重財務投資角度」只是形容寫法，沒有說誰做了什麼，不用找原文。"""
    return bool(STYLE_RE.fullmatch(claim.strip("。 "))) and not re.search(r"[「『\d]", claim)


def judge(part, answer, arts, same_outlet):
    """回傳 (對不上的說明, 可以改引的媒體)。說明是空字串＝對得上；None＝AI 沒有回答，不知道對不對。
    可以改引的媒體：每一件事都在同一家別的媒體找得到時才有。"""
    part["hit"], part["asked"] = set(), set()
    claims = [c for c in (answer or {}).get("claims") or [] if isinstance(c, dict) and str(c.get("claim") or "").strip()]
    if not claims:
        return None, []
    own = [a for a in arts if any(grounding._is_cited_outlet(o, a["source"], same_outlet) for o in part["outlets"])]

    def find(c):
        """先在被引的媒體找：好幾家登同一則稿時，不可以說成別家才有。"""
        if c.get("same") is not True:
            return None
        quote, aid = str(c.get("quote") or ""), str(c.get("a") or "").strip().strip("[]")
        return ev.find_article(quote, aid, own) or ev.find_article(quote, aid, arts)

    part["asked"] = {o for o in part["outlets"] for c in claims if grounding._is_cited_outlet(str(c.get("by") or "").strip("《》 ") or "？", o, same_outlet)
                     or grounding._is_cited_outlet(o, str(c.get("by") or "").strip("《》 "), same_outlet)}
    facts = [(c, find(c)) for c in claims if not _is_style(str(c["claim"]))]
    # 只列在括號裡的媒體，沒說哪件事是哪家寫的：AI 每家各列一筆時，有一家寫了就算（正文點名的那家不行）
    found = {ev.plain(str(c["claim"])) for c, a in facts if a in own}
    bad, real = [], []
    focus, rest = map(ev._pairs, _focus(part))
    for c, a in facts:
        claim, by = str(c["claim"])[:40], str(c.get("by") or "").strip("《》 ")
        by_named = [o for o in part["named"] if by and grounding._is_cited_outlet(by, o, same_outlet)]
        if a not in own and not by_named and (by or not part["named"]) and ev.plain(str(c["claim"])) in found:
            continue
        mine = ev._pairs(str(c["claim"]))
        if a and len(mine & focus) > len(mine & rest):
            continue  # 整個陣營在報的那件事：有一家寫就算
        real.append(a)
        if not a:
            bad.append(f"找不到原文：{claim}")
            continue
        # 正文直接說是哪家寫的，就要那一家有寫；只有括號出處、或 by 沒填時，被引的任何一家有寫就算
        want = by_named or part["outlets"]
        if any(grounding._is_cited_outlet(o, a["source"], same_outlet) for o in want):
            # 好幾家登同一則稿：每一家都用同一段原文找一次
            part["hit"].update(o for o in part["outlets"] if ev.find_article(
                str(c.get("quote") or ""), "", [x for x in own if grounding._is_cited_outlet(o, x["source"], same_outlet)]))
            part["hit"].update(o for o in part["outlets"] if grounding._is_cited_outlet(o, a["source"], same_outlet))
        elif a["source"] not in part["loose"]:
            bad.append(f"{'、'.join(want)}沒寫、{a['source']}才有：{claim}")
    bad += [f"被引的媒體沒有「{q[:30]}」這句原話" for q in quoted_elsewhere(part, arts, same_outlet)]
    if facts and not bad:
        if [o for o in part["named"] if o not in part["hit"] | part["asked"]] and part["hit"]:
            return None, []  # 點名的媒體有一家 AI 完全沒查（可能只有「偏重○○角度」這類形容）：不知道對不對
        if part["cites"] and not part["hit"] & set(part["cites"]):
            bad.append(f"{'、'.join(part['cites'])}沒有對得上的內容")
    swap = list(dict.fromkeys(a["source"] for a in real)) if bad and None not in real else []
    if part["where"] == "stance" and not all(a and ev.who_in(part["head"], a["plain"]) for a in real):
        swap = []  # 那家報導沒有這位當事人，不能改引它
    if len(swap) != 1 or quoted_elsewhere({**part, "outlets": swap}, arts, same_outlet):
        swap = []
    return "；".join(bad), swap


def judge_all(unit, answers, arts, same_outlet):
    """整句的結果：每一段都對得上才算。有對不上的先報；沒有對不上、但有沒回答的回 None。"""
    got = [judge(p, answers.get(p["id"]), arts, same_outlet) for p in unit["parts"]]
    bad = [g for g, _ in got if g]
    swap = got[0][1] if len(got) == 1 else []
    return ("；".join(bad) if bad else None if any(g is None for g, _ in got) else ""), swap


def recite(unit, outlet, camp_of):
    """事情是真的、只是引錯媒體：改成真正有寫的那一家。盲點只能引其他陣營；比較各家寫法的句子不能換。換不了回空字串。"""
    if unit["named"] or unit["where"] not in ("summary", "stance", "blind"):
        return ""
    if unit["where"] == "blind":
        side = "blue" if "泛藍" in unit["head"] else "green"
        if camp_of is None or camp_of(outlet) in OTHER_CAMP[side]:
            return ""
    text = ev.paren_cites(unit["text"])
    marks = list(ev.CITE_PAREN_RE.finditer(text))
    return text[:marks[0].start()] + f"（見{outlet}報導）" + text[marks[0].end():] if len(marks) == 1 else ""


def fix_titles(text, arts):
    """「副市長／市長」這種只差一個「副」字、而且報導只有一種寫法：照報導改。其他職稱不合只留紀錄（可能是剛換職務）。"""
    notes, source = [], "\n".join(grounding._norm(a["text"]) for a in arts)
    for it in grounding.find_title_mismatch(text, source):
        right, name = it["problem"].replace("本期資料寫的是", ""), it["quote"][-3:]
        wrong = it["quote"][:-3]
        if "、" in right or right.removeprefix("副") != wrong.removeprefix("副"):
            continue
        # 只認緊接在名字前面的職稱：「李四川市長參選人登記」不是說他是市長
        if not re.search(rf"(?<![副前]){right}{name}", source) or re.search(rf"(?<!前){wrong}{name}", source if wrong.startswith("副") else re.sub(f"副{wrong}", "", source)):
            continue
        for m in re.finditer(re.escape(it["quote"]), text):
            # 句子寫了哪個縣市、哪個院：報導也要是同一個（「台北市副市長李四川」不能因為他現在是新北市長就改）
            place = re.search(rf"(?:(?:{ev.COUNTIES})[市縣]?(?:政府)?|[一-鿿]{{2}}院)$", text[:m.start()])
            if place and not re.search(rf"{place.group(0)[:2]}[市縣院]?(?:政府)?{right}{name}", source):
                continue
            if not MOVING_RE.search(re.split(r"[，。；]", text[:m.start()])[-1]):
                text = text[:m.start()] + right + name + text[m.end():]
                notes.append(f"{it['quote']}→{right}{name}")
                break
    return text, notes


def _rounded(text, shown, arts):
    """「逾1.5萬人」對「15,379人」：單位相同、方向對、差一成以內，才算約數有根據。百分比、席次、票數要完全一樣。"""
    text = grounding._norm(text)
    i, value = text.find(shown), dict(grounding._numbers(text)).get(shown)
    unit = re.sub(r"^[\d.,千百兆億萬]+", "", shown)
    before, after = text[max(0, i - 3):i], text[i + len(shown):i + len(shown) + 2]
    if not value or not unit or unit[0] in "%％席票成歲年月日點":
        return False
    up = bool(re.search(r"逾|超過|破|多|餘", before[-2:] + after[:1]))
    down = bool(re.search(r"近|將近|不到", before[-2:]))
    if not (up or down or re.search(r"約", before[-2:]) or re.match(r"上下|左右", after)):
        return False
    for a in arts:
        for token, v in grounding._numbers(a["text"]):
            u = re.sub(r"^[\d.,千百兆億萬]+", "", token)
            if u and u[0] == unit[0] and v and abs(v - value) <= 0.1 * value and not (up and v < value) and not (down and v > value):
                return True
    return False


def enforce(report_md, articles, excerpts, ask, same_outlet=grounding._same_name, camp_of=None, check=None, trace=None):
    """回傳 (新報告, 紀錄)。ask(prompt) 回傳 AI 的回答（JSON 文字）；check(report) 回傳問題描述（空字串＝可以用）。"""
    rows, _ = ev.parse(report_md)
    arts = ev.article_list(articles, excerpts)
    sources = list(dict.fromkeys(a["source"] for a in arts if a["source"]))
    info = {"mode": "enforce", "units": 0, "removed": []}
    titles, units = [], []
    checked = []  # (欄位, 標籤, 句子)
    for r in rows:
        for parts in r.get("cells") or [r.get("parts") or []]:
            for p in parts:
                checked.append((r.get("field") or r["kind"], r.get("pre") if isinstance(r.get("pre"), str) else "", p))
    for where, pre, p in checked:
        if (where == "table" and not p.get("framing")) or LIST_RE.search(p["text"]) or "上榜媒體" in pre:
            continue  # 上榜媒體、推論結論那幾欄
        p["text"], notes = fix_titles(p["text"], arts)
        titles += notes
        cites, named = outlets_in(p["text"], sources, same_outlet)
        if cites or named:
            p.setdefault("where", where)
            p.setdefault("head", pre.strip(" -*：:"))
            p.update(id=f"C{len(units) + 1}", cites=cites, named=named)
            split_parts(p, sources, same_outlet)
            units.append(p)
    info["units"] = len(units)

    def ask_units(todo):
        got = ev.parse_answers(ask(build_prompt([x for u in todo for x in u["parts"]], arts)))
        # 只有一段的句子，AI 有時把 C1-1 寫成 C1；其他編號對不上的都不算回答
        got.update({u["parts"][0]["id"]: got[u["id"]] for u in todo if len(u["parts"]) == 1 and u["id"] in got})
        return {x["id"]: got[x["id"]] for u in todo for x in u["parts"] if x["id"] in got}

    recited, cut, unchecked, trimmed = [], [], [], []
    if units:
        answers = ask_units(units)
        total = sum(len(u["parts"]) for u in units)
        if len(answers) * 2 < total:
            raise ValueError(f"AI 只回答 {len(answers)}／{total} 句")
        # 沒回答的、或抄了別家原文的（被引的那家可能也有寫）再問一次，仍要過同樣的核對
        again = [u for u in units if any(j is None or "沒寫、" in j for j in (judge(p, answers.get(p["id"]), arts, same_outlet)[0] for p in u["parts"]))]
        if again:
            info["asked_again"] = len(again)
            try:
                second = ask_units(again)
                for u in again:
                    old = judge_all(u, answers, arts, same_outlet)[0]
                    new = judge_all(u, {**answers, **second}, arts, same_outlet)[0]
                    if new == "" or (old is None and new is not None):
                        answers.update({p["id"]: second[p["id"]] for p in u["parts"] if p["id"] in second})
            except Exception as e:  # noqa: BLE001  第二次失敗就用第一次的回答
                print(f"⚠️ 出處再問一次失敗：{e}")
        bad = []
        for u in units:
            u["problem"], swap = judge_all(u, answers, arts, same_outlet)
            _trace(trace, u, answers)
            if u["problem"] is None:  # 問兩次都沒回答：不知道對不對，照原樣留著並留紀錄
                unchecked.append(u["text"].strip()[:80])
                continue
            if not u["problem"]:
                trimmed += _keep_hit(u)
                continue
            u["old"], u["why_first"] = u["text"], u["problem"]
            new = recite(u, swap[0], camp_of) if swap else ""
            if new:
                u["text"] = new
                recited.append({"old": u["old"].strip()[:120], "new": new.strip()[:120]})
            else:
                bad.append(u)
        retry = []
        if bad:
            try:
                fixes = ev.parse_answers(ask(build_fix_prompt(bad, arts)))
            except Exception as e:  # noqa: BLE001  改寫失敗：照「仍對不上」處理
                print(f"⚠️ 出處改寫失敗，直接拿掉對不上的句子：{e}")
                fixes = {}
            for u in bad:
                new = ev.clean_fix(u, fixes.get(u["id"]) or {}, arts, keep_speech=False)
                u["drop"], u["why"] = True, u["why_first"]
                if u["where"] == "blind" and re.match(r"\W*(?:則|也)?(?:較少|鮮少|很少|未|沒有|淡化|忽略)", new) and not re.match(r"\W*(?:較少|鮮少|很少|未|沒有|淡化|忽略)", u["old"]):
                    continue  # 主詞（哪個陣營）被刪掉了
                if new and ev.plain(new) != ev.plain(u["old"]) and _speech_kept(new, u["old"]):
                    u["text"] = new
                    u["cites"], u["named"] = outlets_in(new, sources, same_outlet)
                    if split_parts(u, sources, same_outlet):
                        retry.append(u)
        if retry:
            try:
                answers = ask_units(retry)
            except Exception as e:  # noqa: BLE001
                print(f"⚠️ 改寫後再核對失敗，拿掉這幾句：{e}")
                answers = {}
            for u in retry:
                u["problem"] = judge_all(u, answers, arts, same_outlet)[0]
                _trace(trace, u, answers, "改寫後")
                if u["problem"] == "":
                    u["drop"] = False
                    del u["why"]
                    trimmed += _keep_hit(u)
                    cut.append({"old": u["old"].strip()[:120], "new": u["text"].strip()[:120]})

    # 數字、出處：grounding 抓到的句子拿掉（標籤列、時間軸、評分不在這裡查）
    for where, pre, p in checked:
        if p["drop"] or (where == "table" and not p.get("framing")) or p["text"].startswith("本期報導的原標題："):
            continue
        issues = [i for i in grounding.check_grounding(p["text"], articles, excerpts, same_outlet)["issues"] if i["kind"] != "title"]
        if any(i["kind"] == "number" for i in issues):
            issues = [i for i in issues if i["kind"] != "number" or not _rounded(p["text"], i["quote"], arts)]
        if issues:
            p.setdefault("where", where)
            p["drop"], p["why"] = True, f"「{issues[0]['quote']}」{issues[0]['problem']}"

    info["removed"] = [{"where": p["where"], "text": (p.get("old") or p["text"]).strip()[:80], "why": p["why"][:120]}
                       for _, _, p in checked if p["drop"]]
    info["removed"] += ev.drop_orphans(rows)
    info.update({k: v for k, v in (("recited", recited), ("cut", cut), ("titles", titles), ("unchecked", unchecked), ("trimmed", trimmed)) if v})
    _clear_stubs(rows)
    if ev.refill_summary(rows, articles):
        info["summary_titles"] = True
    new = ev.render(rows)
    problem = check(new) if check else ""
    if problem:
        info["reverted"] = problem
        return report_md, info
    return new, info


def _clear_stubs(rows):
    """欄位刪到剩不足 15 字，就整欄改成「因此不列」的說明；否則缺必要欄位會整份退回，把對不上的句子也放回去。"""
    for r in rows:
        ps = r.get("parts") or []
        if r["kind"] == "text" and r["field"] != "summary" and any(p["drop"] or "old" in p for p in ps) and len(ev._join(ps).strip()) < ev.MIN_SUMMARY:
            for p in ps:
                if not p["drop"]:
                    p["drop"], p["why"] = True, "這一欄刪到只剩太短的一句"
        elif r.get("field") == "summary" and any("old" in p for p in ps) and not any(p["drop"] for p in ps) and len(ev.plain(ev._join(ps))) < ev.MIN_SUMMARY:
            ps[0]["drop"], ps[0]["why"] = True, "摘要刪到只剩太短的一句"


def _speech_kept(new, old):
    """「國民黨團痛批數發部隱匿…」不可以只刪掉「國民黨團痛批」，指控會變成事實：有發言動詞的小句，留下的那一段也要有。
    整句刪掉有發言動詞的小句時，只准刪接在最後面、另起一件事的（「並引發在野黨批評」「以及中俄譴責」）。"""
    left, base = ev._clauses(new), ev._clauses(old)
    near = [[x for x in left if c in x or x in c] for c in base]
    last = max((i for i, xs in enumerate(near) if xs), default=-1)
    return all(any(ev.SPEECH_RE.search(x) for x in xs) if xs else
               i > last and re.match(r"並|以及|也|亦|同時|更|且|還|引發|引起|招致|.{0,20}(?:引發|引起|招致)", c)
               for i, (c, xs) in enumerate(zip(base, near)) if ev.SPEECH_RE.search(c))


def _keep_hit(u):
    """括號列了好幾家、AI 查過其中幾家沒寫：只留其他的。回傳拿掉了哪幾家。"""
    out, gone = [], []
    for p in u["parts"]:
        lost = [c for c in p["cites"] if c in p["asked"] and c not in p["hit"]]
        ok = [c for c in p["cites"] if c not in lost]
        gone += lost if ok else []
        out.append(ev.keep_cites(p["text"], ok) if ok and lost else p["text"])
    if gone:
        u["text"] = "".join(out)
    return [f"{'、'.join(gone)}｜{u['text'].strip()[:60]}"] if gone else []


def _trace(trace, u, answers, note=""):
    if trace is not None:
        mark = {None: "？", "": "○"}.get(u["problem"], "✗")
        trace.append(f"{note}{mark}｜{u['text'].strip()[:160]}" + (f"\n    ！{u['problem']}" if u["problem"] else "")
                     + "".join(f"\n    {c.get('by')}｜{c.get('same')}｜{c.get('claim')} ← {c.get('a')} {c.get('quote')}"
                               for p in u["parts"] for c in (answers.get(p["id"]) or {}).get("claims") or [] if isinstance(c, dict)))


def plant_errors(report_md, articles, excerpts, same_outlet=grounding._same_name):
    """試跑用：把每一句的括號出處換成本期另一家媒體，看抓不抓得到。回傳 (改錯的報告, [改錯的句子])。"""
    rows, units = ev.parse(report_md)
    sources = list(dict.fromkeys(a["source"] for a in ev.article_list(articles, excerpts) if a["source"]))
    planted = []
    for n, u in enumerate(units):
        cites = ev._cites(u["text"])
        others = [s for s in sources if not any(grounding._is_cited_outlet(c, s, same_outlet) for c in cites)]
        marks = list(ev.CITE_PAREN_RE.finditer(ev.paren_cites(u["text"])))
        if cites and others and len(marks) == 1:
            text = ev.paren_cites(u["text"])
            u["text"] = text[:marks[0].start()] + f"（見{others[(n * 7) % len(others)]}報導）" + text[marks[0].end():]
            planted.append(u["text"].strip())
    return ev.render(rows), planted


def summary_lines(info):
    """Actions Summary 用。"""
    if "error" in info:
        return [f"- ⚠️ 出處核對：未完成，報告照原樣（{info['error']}）"]
    head = f"- 出處核對（對不上就擋）：{info['units']} 句，拿掉 {len(info['removed'])} 句、刪短 {len(info.get('cut', []))} 句、改正出處 {len(info.get('recited', []))} 句"
    if "unchecked" in info:
        head += f"；⚠️ {len(info['unchecked'])} 句 AI 沒有回答，照原樣留著"
    if "titles" in info:
        head += f"；職稱改正：{'、'.join(info['titles'])}"
    if "summary_titles" in info:
        head += "；⚠️ 事實摘要找不到根據，改列報導原標題"
    if "reverted" in info:
        head += f"；⚠️ 拿掉後{info['reverted']}，改回原報告"
    return [head] + [f"  - 拿掉（{r['where']}）「{r['text']}」：{r['why']}" for r in info["removed"]] + [
        f"  - {name}「{r['old']}」→「{r['new']}」" for k, name in (("cut", "刪短"), ("recited", "改正出處")) for r in info.get(k, [])]
