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
4. 數字、職稱、媒體不在來源清單（grounding.py 抓到的）：職稱照報導改正，其他拿掉那一句。

對藍、綠、白規則一樣。AI 呼叫失敗時保留原報告並留紀錄，不讓整期產不出來。
只看得到標題、導言和部分內文：那家媒體其實有寫、只是沒抓到內文的，也會被拿掉（寧可少寫）。
"""
import json
import re

import evidence as ev
import grounding

STYLE_RE = re.compile(r"平實|詳實|客觀(?:報導|記錄)|完整記錄|角度|戰略需求|切入|(?:偏重|側重|著重)(?!.*(?:批評|質疑|隱匿|不足))")
MIN_QUOTED = 4   # 引號裡至少幾個字才當成原話核對
LIST_RE = re.compile(r"上榜媒體|^\s*(?:泛藍|泛綠|泛白|公媒)[^：:，。]{0,20}[：:]?\s*$")  # 表格寫成清單時，列媒體名稱的那一行
BOOK_RE = re.compile(r"《([^》]{2,20})》")
OTHER_CAMP = {"blue": ("blue", "white"), "green": ("green",)}


def outlets_in(text, sources, same_outlet):
    """句子引了哪些媒體：(括號出處, 正文直接寫出的媒體)。正文只認本期來源清單裡的媒體。"""
    cites = list(dict.fromkeys(ev._cites(text)))
    body = ev.CITE_PAREN_RE.sub("", ev.paren_cites(text))
    named = [n.strip() for n in BOOK_RE.findall(body) if any(grounding._is_cited_outlet(n.strip(), s, same_outlet) for s in sources)]
    rest = BOOK_RE.sub("", body)
    for s in sorted(sources, key=len, reverse=True):
        if len(s) >= 2 and s in rest:
            named.append(s)
            rest = rest.replace(s, "")
    return cites, list(dict.fromkeys(named))


def build_prompt(units, arts):
    sents = "\n".join(f"{u['id']}｜引用的媒體：{'、'.join(u['outlets'])}｜{u['text'].strip()}" for u in units)
    data = "\n\n".join(f"[{a['id']}] {a['source']}\n{a['text'].strip()}" for a in arts)
    return f"""你是查證編輯，只查一件事：句子說「某媒體有報導」的內容，那家媒體是不是真的有寫。

把【待查句子】每一句拆成一件一件可以查的事（claims），不可以漏掉：每個事件、動作、說法、引號裡的原話、數字、細節都各算一件。
一件事裡不可以用「與」「及」「以及」「並」「、」連著兩件：「安理會召開緊急會議與中俄譴責細節」要拆成三筆「安理會已經召開緊急會議」「中國譴責」「俄羅斯譴責」。標題只寫到其中一件，其他幾件就是沒有寫。
每一件事填：
- "claim"：這件事，照句子的意思寫，不可以改得比較模糊。
- "by"：句子說是哪一家寫的，從「引用的媒體」裡選一家。句子說好幾家都寫了同一件事（例如「甲報與乙報都提到…」），就每家各填一筆；句子後面的括號列了好幾家、沒有說哪件事是哪一家寫的，就選真的有寫的那一家。
- "a" 和 "quote"：先在 by 那家媒體的報導裡找，逐字照抄原文（10～60 字，不可改字、不可拼接）。那家沒有寫、別家有寫，就抄別家的。都沒有就留空字串。
- "same"：抄的原文是不是真的在講這件事，true 或 false。原文只寫「要求開會」，句子寫「已經開會」，就是 false；說話的人不同、批評的對象不同、時間先後相反、語氣比原文絕對，也是 false。

不用列的：整個陣營的比較（「泛綠媒體較少提到」「藍媒多聚焦」）、「聚焦」「強調」「激烈」「平實報導」「偏重○○角度」這類形容（但「聚焦甲事」的甲事要列）、我們自己的推論。
寧可嚴格：只有大致相關、沒有真的寫到，就不算。

只輸出 JSON，每一句都要有：
{{"units":[{{"id":"C1","claims":[{{"claim":"…","by":"媒體名稱","a":"A3","quote":"逐字照抄的原文","same":true}}]}}]}}

【待查句子】
{sents}

【報導資料】
{data}
"""


def build_fix_prompt(units, arts):
    sents = "\n".join(f"{u['id']}｜{u['text'].strip()}\n  對不上的地方：{u['problem']}" for u in units)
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


def quoted_elsewhere(unit, arts, same_outlet):
    """引號裡的原話：別家有、被引的媒體都沒有。回傳那些原話。"""
    own = [a for a in arts if any(grounding._is_cited_outlet(o, a["source"], same_outlet) for o in unit["outlets"])]
    out = []
    for q in ev.QUOTED_RE.findall(unit["text"]):
        p = ev.plain(q)
        if len(p) >= MIN_QUOTED and any(p in a["plain"] for a in arts) and not any(p in a["plain"] for a in own):
            out.append(q)
    return out


def _is_style(claim):
    """「平實記錄各方說法」「偏重財務投資角度」只是形容寫法，沒有說誰做了什麼，不用找原文。有引號、數字、發言的不算。"""
    return bool(STYLE_RE.search(claim)) and len(ev.plain(claim)) <= 32 and not re.search(r"[「『\d]", claim) and not ev.SPEECH_RE.search(claim)


def judge(unit, answer, arts, same_outlet):
    """回傳 (對不上的說明, 可以改引的媒體)。說明是空字串＝對得上。
    可以改引的媒體：每一件事都在同一家別的媒體找得到時才有。"""
    claims = [c for c in (answer or {}).get("claims") or [] if isinstance(c, dict) and str(c.get("claim") or "").strip()]
    if not claims:
        return "AI 沒有逐項核對這一句", []
    bad, hit, real = [], set(), []
    facts = [c for c in claims if not _is_style(str(c["claim"]))]
    found = set()  # 括號列好幾家、沒說哪件事是哪家寫的：AI 每家各列一筆時，有一家寫了就算
    for c in facts:
        a = ev.find_article(str(c.get("quote") or ""), str(c.get("a") or "").strip().strip("[]"), arts) if c.get("same") is True else None
        if a and any(grounding._is_cited_outlet(o, a["source"], same_outlet) for o in unit["cites"]):
            found.add(ev.plain(str(c["claim"])))
    for c in facts:
        quote, by = str(c.get("quote") or ""), str(c.get("by") or "").strip("《》 ")
        a = ev.find_article(quote, str(c.get("a") or "").strip().strip("[]"), arts) if c.get("same") is True else None
        if not (a and any(grounding._is_cited_outlet(o, a["source"], same_outlet) for o in unit["outlets"])) \
                and not unit["named"] and ev.plain(str(c["claim"])) in found:
            continue
        if not a:
            bad.append(f"找不到原文：{str(c['claim'])[:40]}")
            real.append(None)
            continue
        real.append(a["source"])
        # 正文直接說是哪家寫的，就要那一家有寫；只有括號出處、或 by 沒填時，被引的任何一家有寫就算
        want = [o for o in unit["named"] if by and grounding._is_cited_outlet(by, o, same_outlet)] or unit["outlets"]
        own = [o for o in want if grounding._is_cited_outlet(o, a["source"], same_outlet)]
        if own:
            hit.update(own)
        else:
            bad.append(f"{'、'.join(want)}沒寫、{a['source']}才有：{str(c['claim'])[:40]}")
    lost = quoted_elsewhere(unit, arts, same_outlet)
    bad += [f"被引的媒體沒有「{q[:30]}」這句原話" for q in lost]
    if facts and not bad:
        bad += [f"{o}沒有對得上的內容" for o in unit["named"] if o not in hit]
    swap = list(dict.fromkeys(real)) if bad and None not in real else []
    if len(swap) != 1:
        swap = []
    if swap and quoted_elsewhere({**unit, "outlets": swap}, arts, same_outlet):
        swap = []
    unit["hit"] = hit
    return "；".join(bad), swap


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
    """職稱和本期報導寫的不一樣，而且報導只有一種寫法：照報導改。回傳 (新文字, 改了什麼)。"""
    notes = []
    for it in grounding.find_title_mismatch(grounding._norm(text), "\n".join(grounding._norm(a["text"]) for a in arts)):
        right, name = it["problem"].replace("本期資料寫的是", ""), it["quote"][-3:]
        if "、" not in right and it["quote"] in text:
            text = text.replace(it["quote"], right + name)
            notes.append(f"{it['quote']}→{right}{name}")
    return text, notes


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
        if (where == "table" and "id" not in p) or LIST_RE.search(p["text"]) or "上榜媒體" in pre:
            continue  # 上榜媒體、推論結論那幾欄
        p["text"], notes = fix_titles(p["text"], arts)
        titles += notes
        cites, named = outlets_in(p["text"], sources, same_outlet)
        if cites or named:
            p.setdefault("where", where)
            p.setdefault("head", pre.strip(" -*：:"))
            p.update(id=f"C{len(units) + 1}", cites=cites, named=named, outlets=list(dict.fromkeys(cites + named)))
            units.append(p)
    info["units"] = len(units)

    def ask_units(todo):
        return ev.parse_answers(ask(build_prompt(todo, arts))) if todo else {}

    recited, cut = [], []
    if units:
        answers = ask_units(units)
        if len(answers) * 2 < len(units):
            raise ValueError(f"AI 只回答 {len(answers)}／{len(units)} 句")
        # AI 有時抄了別家的原文，其實被引的那家也有寫：只針對這種句子再問一次，仍要過同樣的核對
        again = [u for u in units if "沒寫、" in judge(u, answers.get(u["id"]), arts, same_outlet)[0]]
        if again:
            info["asked_again"] = len(again)
            try:
                second = ask_units(again)
                answers.update({u["id"]: second[u["id"]] for u in again
                                if u["id"] in second and not judge(u, second[u["id"]], arts, same_outlet)[0]})
            except Exception as e:  # noqa: BLE001  第二次失敗就用第一次的回答
                print(f"⚠️ 出處再問一次失敗：{e}")
        bad = []
        for u in units:
            u["problem"], swap = judge(u, answers.get(u["id"]), arts, same_outlet)
            _trace(trace, u, answers.get(u["id"]))
            if not u["problem"]:
                _keep_hit(u)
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
                if new and ev.plain(new) != ev.plain(u["old"]):
                    u["text"] = new
                    u["cites"], u["named"] = outlets_in(new, sources, same_outlet)
                    u["outlets"] = list(dict.fromkeys(u["cites"] + u["named"]))
                if new and ev.plain(new) != ev.plain(u["old"]) and u["outlets"]:
                    retry.append(u)
                else:
                    u["drop"], u["why"] = True, u["why_first"]
        if retry:
            try:
                answers = ask_units(retry)
            except Exception as e:  # noqa: BLE001
                print(f"⚠️ 改寫後再核對失敗，拿掉這幾句：{e}")
                answers = {}
            for u in retry:
                problem, _ = judge(u, answers.get(u["id"]), arts, same_outlet)
                u["problem"] = problem
                _trace(trace, u, answers.get(u["id"]), "改寫後")
                if problem:
                    u["drop"], u["why"] = True, problem
                else:
                    _keep_hit(u)
                    cut.append({"old": u["old"].strip()[:120], "new": u["text"].strip()[:120]})

    # 數字、出處：grounding 抓到的句子拿掉（標籤列、時間軸、評分不在這裡查）
    for where, pre, p in checked:
        if p["drop"] or (where == "table" and "id" not in p) or p["text"].startswith("本期報導的原標題："):
            continue
        issues = [i for i in grounding.check_grounding(p["text"], articles, excerpts, same_outlet)["issues"] if i["kind"] != "title"]
        if issues:
            p.setdefault("where", where)
            p["drop"], p["why"] = True, f"「{issues[0]['quote']}」{issues[0]['problem']}"

    info["removed"] = [{"where": p["where"], "text": (p.get("old") or p["text"]).strip()[:80], "why": p["why"][:120]}
                       for _, _, p in checked if p["drop"]]
    info["removed"] += ev.drop_orphans(rows)
    info.update({k: v for k, v in (("recited", recited), ("cut", cut), ("titles", titles)) if v})
    if ev.refill_summary(rows, articles):
        info["summary_titles"] = True
    new = ev.render(rows)
    problem = check(new) if check else ""
    if problem:
        info["reverted"] = problem
        return report_md, info
    return new, info


def _keep_hit(u):
    """括號列了好幾家、只有幾家對得上：只留對得上的。"""
    ok = [c for c in u["cites"] if c in u["hit"]]
    if ok and len(ok) < len(u["cites"]):
        u["text"] = ev.keep_cites(ev.paren_cites(u["text"]), ok)


def _trace(trace, u, answer, note=""):
    if trace is not None:
        trace.append(f"{note}{'✗' if u.get('problem') else '○'}｜{u['text'].strip()[:160]}" + (f"\n    ！{u['problem']}" if u.get("problem") else "")
                     + "".join(f"\n    {c.get('by')}｜{c.get('same')}｜{c.get('claim')} ← {c.get('a')} {c.get('quote')}"
                               for c in (answer or {}).get("claims") or [] if isinstance(c, dict)))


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
    if "titles" in info:
        head += f"；職稱改正：{'、'.join(info['titles'])}"
    if "summary_titles" in info:
        head += "；⚠️ 事實摘要找不到根據，改列報導原標題"
    if "reverted" in info:
        head += f"；⚠️ 拿掉後{info['reverted']}，改回原報告"
    return [head] + [f"  - 拿掉（{r['where']}）「{r['text']}」：{r['why']}" for r in info["removed"]] + [
        f"  - {name}「{r['old']}」→「{r['new']}」" for k, name in (("cut", "刪短"), ("recited", "改正出處")) for r in info.get(k, [])]
