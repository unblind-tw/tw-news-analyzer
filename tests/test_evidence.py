# -*- coding: utf-8 -*-
"""原文根據檢查（evidence.py）：找不到報導原句就不寫。用法：python tests/run_tests.py"""
import json
import os
import sys

SRC, DATA = sys.argv[1], sys.argv[2]
os.environ.pop("GEMINI_API_KEY", None)
os.environ.pop("GITHUB_STEP_SUMMARY", None)
sys.path.insert(0, SRC)
import evidence as ev  # noqa: E402
import fetch_and_analyze as fx  # noqa: E402

results = []


def check(name, cond, detail=""):
    results.append(bool(cond))
    print(("✅" if cond else "❌"), name, detail)


# ---------- 1. 拆句 ----------
hist = json.load(open(os.path.join(DATA, "news_history.json"), encoding="utf-8"))
bad = [e["id"] for e in hist if ev.render(ev.parse(e["report"])[0]) != e["report"]]
check(f"{len(hist)} 期快照：不拿掉任何句子時，和原報告一字不差", hist and not bad, "、".join(bad))
check("每期都有挑出要查的句子", all(ev.parse(e["report"])[1] for e in hist))
check("引號裡的句號不切、出處括號跟著前一句",
      ev.split_sentences("甲說「好。不好」。（見中央社報導）乙說。") == ["甲說「好。不好」。（見中央社報導）", "乙說。"])

# ---------- 2. 一期假報告 ----------
ARTS = [
    {"source": "聯合新聞網", "title": "江和樹稱整合不是不可能 - 聯合新聞網", "snippet": "江和樹受訪表示，退讓不是不可能，但要顧全大局。"},
    {"source": "自由時報", "title": "張雪如跑票 民眾黨恐剩5個黨團", "snippet": ""},
    {"source": "鏡週刊", "title": "民眾黨議員違紀跑票", "snippet": ""},
]
EXC = [{"source": "鏡週刊", "title": "民眾黨議員違紀跑票", "kind": "page",
        "excerpt": "民眾黨彰化縣黨部主委温宗諭表示，將把完整事證移送中央處理。黃國昌說，打電話過去是熱臉貼冷屁股。"}]
REPORT = """### 🎯 本時段焦點政治議題：測試
**【多方對照事實摘要】**：民眾黨彰化縣議員張雪如在正副議長選舉跑票，民眾黨全台黨團恐怕只剩下5個，彰化縣黨部主委温宗諭表示要把完整事證移送中央處理。評論員譏諷民眾黨。
**【議題主導陣營】**：⬜ 民眾黨主導戰場｜祭出黨紀
**【當事人表態對照】**：
- 🟦 温宗諭：將把完整事證移送中央處理。
- ⬜ 江和樹：絕不考慮退讓。
- 🟩 王小明：痛批民眾黨。

---

### 1. 🧭 光譜
|立場分類|本次上榜媒體|主打敘事框架與具體引述|結論|
|---|---|---|---|
|泛綠傾向|自由時報|評論員譏諷「熱臉貼冷屁股」。（見鏡週刊報導）|凸顯危機|
- **🔍 兩邊怎麼切？**：黃國昌說打過去是「熱臉貼上了冷屁股」。（見鏡週刊、自由時報報導）

### 2. 🕳️ 盲點
- **只看泛藍／泛白媒體的受眾盲點**：泛藍報導較少提到民眾黨恐剩5個黨團（見自由時報報導）。
- **只看泛綠媒體的受眾盲點**：泛綠報導較少提到有300人抗議（見聯合新聞網報導）。

### 3. 🕵️ 源頭
- **🛡️ 消息可靠度評分**：80分"""
ANS = {
    "summary0": ("ok", [("A2", "張雪如跑票 民眾黨恐剩5個黨團"), ("A3", "温宗諭表示，將把完整事證移送中央處理")]),
    "summary1": ("none", []),
    "温宗諭": ("ok", [("A3", "民眾黨彰化縣黨部主委温宗諭表示，將把完整事證移送中央處理")]),
    "江和樹": ("none", []),
    "王小明": ("ok", [("A3", "民眾黨彰化縣黨部主委温宗諭表示，將把完整事證移送中央處理")]),
    "table": ("none", []),
    "other": ("ok", [("A3", "黃國昌說，打電話過去是熱臉貼冷屁股")]),
    "blind0": ("ok", [("A2", "張雪如跑票 民眾黨恐剩5個黨團")]),
    "blind1": ("ok", [("A1", "江和樹受訪表示，退讓不是不可能")]),
}


def fake(report):
    seen, out = {}, []
    for u in ev.parse(report)[1]:
        n = seen[u["where"]] = seen.get(u["where"], -1) + 1
        key = u["head"] if u["where"] == "stance" else (f"{u['where']}{n}" if u["where"] in ("summary", "blind") else u["where"])
        v, evs = ANS[key]
        out.append({"id": u["id"], "verdict": v, "speaker": {"王小明": "民眾黨彰化縣黨部主委温宗諭"}.get(u["head"], u["head"]) if u["where"] == "stance" else "民眾黨彰化縣黨部主委温宗諭、黃國昌", "evidence": [{"a": a, "quote": q} for a, q in evs]})
    return json.dumps({"units": out}, ensure_ascii=False)


prompts = []
new, info = ev.enforce(REPORT, ARTS, EXC, lambda p: (prompts.append(p), fake(REPORT))[1], fx.same_outlet, fx.PEOPLE_PARTY)
why = {r["text"][:3]: r["why"] for r in info["removed"]}
check("提示詞不透露報告寫的當事人是誰", "〔說話者待填〕：絕不考慮退讓" in prompts[0] and "王小明" not in prompts[0])
check("提示詞有每一則報導和內文", "[A3] 鏡週刊" in prompts[0] and "熱臉貼冷屁股" in prompts[0] and "[A4]" not in prompts[0])
check("找不到原文的人物表態拿掉", "絕不考慮" not in new and "江和樹" not in new)
check("原句是真的、但那則沒有這個人：拿掉", "王小明" not in new and "說話者是" in why.get("王小明", ""), str(why))
check("有根據的表態留著，黨籍照報導改成民眾黨", "- ⬜ 温宗諭：將把完整事證移送中央處理。" in new, str(info.get("party_fixed")))
check("說話者寫錯的表格句子拿掉、換成說明，表格欄數不變", "評論員譏諷「" not in new and f"| {ev.NOTE_OTHER} |凸顯危機|" in new)
check("摘要只拿掉沒根據的那一句", "評論員譏諷民眾黨" not in new and "張雪如在正副議長選舉跑票" in new)
check("出處只留有根據的媒體、引號不是原文就拿掉引號", "打過去是熱臉貼上了冷屁股。（見鏡週刊報導）" in new, new[new.find("🔍"):][:80])
check("數字不在根據的報導：拿掉，盲點欄位留說明", "300人" not in new and "受眾盲點**：" + ev.NOTE_BLIND in new)
check("有根據的盲點留著", "恐剩5個黨團（見自由時報報導）" in new)
check("沒有逐句檢查的段落不動", "80分" in new and "祭出黨紀" in new)

# ---------- 3. 邊界 ----------
arts = ev.article_list(ARTS, EXC)
check("說話者核對", ev.same_speaker("羅智強", "國民黨立委羅智強") and ev.same_speaker("民進黨", "民進黨發言人韓瑩")
      and ev.same_speaker("監察院", "監察院") and not ev.same_speaker("盧秀燕", "民進黨") and not ev.same_speaker("民進黨立委王定宇", "民進黨"))
good = ev.parse_answers('{"units":[{"id":"S1","verdict":"ok"} {"id":"S2","verdict":"none","why":"a"}]} 多的字')
check("JSON 壞掉時撿回完整的句子", set(good) == {"S1", "S2"})
seq = []


def dodge(prompt):
    seq.append(prompt)
    units = [u["id"] for u in ev.parse(REPORT)[1] if u["where"] == "table"]
    if len(seq) == 1:
        d = json.loads(fake(REPORT))
        for x in d["units"]:
            if x["id"] in units:
                x["why"] = "屬於框架分析評論"
        return json.dumps(d)
    return json.dumps({"units": [{"id": units[0], "verdict": "ok", "evidence": [{"a": "A3", "quote": "打電話過去是熱臉貼冷屁股"}]}]})


rep_d, inf_d = ev.enforce(REPORT, ARTS, EXC, dodge, fx.same_outlet, fx.PEOPLE_PARTY)
check("AI 用「屬於評論」帶過、或數字不在根據裡（300人）：只把那幾句再問一次", len(seq) == 2 and inf_d["asked_again"] == 2 and "評論員譏諷「熱臉貼冷屁股」" in rep_d
      and "江和樹" not in rep_d)
check("「（見鏡週刊）」沒寫報導也算出處", ev._cites("甲（見鏡週刊）。乙（見三立新聞、民視報導）") == ["鏡週刊", "三立新聞", "民視"])
U = {"where": "stance", "head": "江和樹", "text": "絕不考慮退讓，要求對方先道歉。"}
E1 = [{"a": "A1", "quote": "江和樹受訪表示，退讓不是不可能，但要顧全大局"}]
check("縮短版：照抄原文就採用", ev.judge(U, {"verdict": "fix", "fix": "江和樹：退讓不是不可能，但要顧全大局。", "speaker": "江和樹", "evidence": E1}, arts, fx.same_outlet)
      == (True, "", "退讓不是不可能，但要顧全大局。"))
check("縮短版：加了原文沒有的內容、或比原句長，都不採用",
      not ev.judge(U, {"verdict": "fix", "fix": "願意全面支持國民黨提名人", "speaker": "江和樹", "evidence": E1}, arts, fx.same_outlet)[0]
      and not ev.judge(U, {"verdict": "fix", "fix": "退讓不是不可能，但要顧全大局，退讓不是不可能，但要顧全大局", "speaker": "江和樹", "evidence": E1}, arts, fx.same_outlet)[0])
UB = {"where": "blind", "head": "", "text": "泛藍報導較少提到民眾黨恐剩5個黨團及內部會議紀錄（見自由時報、鏡週刊報導）。"}
E2 = [{"a": "A2", "quote": "民眾黨恐剩5個黨團"}]
check("縮短版：漏寫出處會補回，而且只留有根據的媒體",
      ev.judge(UB, {"verdict": "fix", "fix": "泛藍報導較少提到民眾黨恐剩5個黨團。", "evidence": E2}, arts, fx.same_outlet)[2]
      == "泛藍報導較少提到民眾黨恐剩5個黨團（見自由時報報導）。")
check("「風向總評」換行寫的內容不查", not [u for u in ev.parse("- **🧭 風向總評**：\n本時段藍營質疑外交成效。\n- **🔍 切**：甲表示乙事很重要。")[1] if "藍營質疑" in u["text"]])
check("AI 自己編的原句不算", ev.find_article("温宗諭表示絕對不會移送中央處理", "A3", arts) is None)
check("當事人表態引錯媒體：改成真正有報的；盲點引錯媒體：拿掉",
      ev.judge({"where": "stance", "head": "江和樹", "text": "退讓不是不可能（見三立新聞報導）。"}, {"verdict": "ok", "speaker": "江和樹", "evidence": E1}, arts, fx.same_outlet)[2]
      == "退讓不是不可能（見聯合新聞網報導）。"
      and not ev.judge({"where": "blind", "head": "", "text": "泛綠報導較少提到退讓不是不可能（見三立新聞報導）。"}, {"verdict": "ok", "evidence": E1}, arts, fx.same_outlet)[0])
check("用「…」接起來的兩句都對得上才算",
      ev.find_article("温宗諭表示，將把完整事證移送中央處理...打電話過去是熱臉貼冷屁股", "A3", arts) is arts[2]
      and ev.find_article("温宗諭表示...民眾黨決定全面退出縣議會並解散地方黨部", "A3", arts) is None)
for shape in ("- 🟩 泛綠傾向：自由時報｜強調甲說乙很重要｜結論主張丙很好", "- 泛綠傾向 | 自由時報 | 強調甲說乙很重要 | 結論主張丙很好"):
    check("清單寫法的光譜表：只查框架那一欄", [u["text"].strip() for u in ev.parse(shape)[1]] == ["強調甲說乙很重要"])
check("太短的原句不算", ev.find_article("民眾黨議員", "A3", arts) is None)
check("標點、全形數字不同仍找得到", ev.find_article("張雪如跑票，民眾黨恐剩５個黨團！", "A9", arts)["id"] == "A2")
check("機關簡稱、並列的人", ev.who_in("監察院", ev.plain("監察院發布三點聲明")) and not ev.who_in("司法院", ev.plain("監察院發布聲明"))
      and ev.who_in("温宗諭、黃國昌", arts[2]["plain"]) and not ev.who_in("温宗諭、柯文哲", arts[2]["plain"]))
P = [{"text": t} for t in ("民眾黨批國民黨立委王大明不配合",)]
check("黨籍：看最靠近名字的政黨", ev.party_from_text("王大明", P) == "🟦")
check("黨籍：前黨員、批評對象、說法不一致都不判斷",
      not ev.party_from_text("王大明", [{"text": "前民進黨王大明"}, {"text": "民進黨轟王大明"}][:2])
      and not ev.party_from_text("王大明", [{"text": "民進黨立委王大明"}, {"text": "國民黨立委王大明"}]))
none_all = json.dumps({"units": [{"id": u["id"], "verdict": "none"} for u in ev.parse(REPORT)[1]]})
new2, info2 = ev.enforce(REPORT, ARTS, EXC, lambda p: none_all)
check("全部沒根據：表態寫說明、摘要改列原標題", ev.NOTE_STANCE in new2 and info2.get("summary_titles") and "張雪如在正副" not in new2 and "原標題：「江和樹稱整合不是不可能」（聯合新聞網）" in new2)
new3, info3 = ev.enforce(REPORT, ARTS, EXC, lambda p: none_all, check=lambda r: "太短")
check("拿掉後不能用：改回原報告", new3 == REPORT and info3["reverted"] == "太短")
for e in hist[:5]:
    r, _ = ev.enforce(e["report"], e["sources"], [], lambda p, e=e: json.dumps({"units": [{"id": u["id"], "verdict": "none"} for u in ev.parse(e["report"])[1]]}))
    if fx.find_missing_markers(e["report"]) == [] and (fx.find_missing_markers(r) or fx.validate_report(r)):
        check(f"{e['id']}：全部拿掉後必要欄位仍在", False, str(fx.find_missing_markers(r)) + fx.validate_report(r))
check("快照全部拿掉後必要欄位仍在（上面沒有 ❌ 就是通過）", True)

seq2 = []


def other_outlet(prompt):
    seq2.append(prompt)
    d = json.loads(fake(REPORT))
    for x in d["units"]:
        if len(seq2) == 1 and any(e["a"] == "A2" for e in x["evidence"]) and len(x["evidence"]) == 1:
            x["evidence"] = E1
    return json.dumps(d)


rep_o, inf_o = ev.enforce(REPORT, ARTS, EXC, other_outlet, fx.same_outlet, fx.PEOPLE_PARTY)
check("AI 抄了別家媒體：再問一次它引的那家", len(seq2) == 2 and "恐剩5個黨團（見自由時報報導）" in rep_o and "300人" not in rep_o)

# ---------- 獨立審查找到的情況（2026-12-28） ----------
for t in ("民進黨籲王大明道歉", "民進黨質疑王大明", "民進黨要求王大明說明", "國民黨與王大明協商破局", "國民黨告王大明", "民進黨籲桃園市議員王大明道歉"):
    check(f"黨籍不亂認：{t}", not ev.party_from_text("王大明", [{"text": t}]))
check("黨籍：緊接職稱、縣市才算", ev.party_from_text("王大明", [{"text": "國民黨籍桃園市議員王大明說"}]) == "🟦" and ev.party_from_text("王大明", [{"text": "民進黨立委王大明"}]) == "🟩")
wrong_party = [(e["id"], n) for e in hist for n, p in fx.PEOPLE_PARTY.items() if len(n) >= 3
               for got in [ev.party_from_text(n, [{"text": a["title"]} for a in e["sources"]])] if got and fx.PARTY_EMOJI[p] != got]
check("黨籍：對照表裡的人拿快照標題測，沒有認錯", not wrong_party, str(wrong_party[:5]))
for a, b in (("民進黨立院黨團", "國民黨立院黨團"), ("民眾黨立院黨團", "國民黨立院黨團"), ("國民黨發言人", "民進黨發言人"), ("台北市政府", "新北市政府"),
             ("總統府發言人", "行政院發言人"), ("國民黨立委王鴻薇、民眾黨主席黃國昌", "黃國昌"), ("王鴻薇、黃國昌", "黃國昌")):
    check(f"不是同一個說話者：{a}／{b}", not ev.same_speaker(a, b))
check("機關簡稱、並列都對得上", ev.same_speaker("國民黨立法院黨團", "國民黨立院黨團") and ev.same_speaker("王鴻薇、黃國昌", "王鴻薇與黃國昌"))
UO = {"where": "other", "head": "", "text": "綠委王大明痛批藍營賣台。"}
check("指名發言不接受「只是評論」，而且會再問一次", not ev.judge(UO, {"verdict": "opinion"}, arts, fx.same_outlet)[0] and ev._dodged({"verdict": "opinion"}, UO))
two = ev.judge({"where": "summary", "head": "", "text": "江和樹表示退讓不是不可能（見TVBS報導），但要顧全大局（見三立新聞報導）。"}, {"verdict": "ok", "evidence": E1}, arts, fx.same_outlet)[2]
check("引錯媒體有兩處：都改掉", two == "江和樹表示退讓不是不可能，但要顧全大局（見聯合新聞網報導）。", two)
bare = ev.judge({"where": "blind", "head": "", "text": "泛綠報導較少提到退讓不是不可能，見三立新聞報導。"}, {"verdict": "ok", "evidence": E1}, arts, fx.same_outlet)
check("沒加括號的出處也核對", not bare[0] and ev._cites("甲，見三立新聞報導）。") == ["三立新聞"] and not ev._cites("甲，見到多家媒體報導。"), str(bare))
check("縮短版：出處留在各自的位置",
      ev.clean_fix({"where": "other", "text": "江和樹說退讓不是不可能（見聯合新聞網報導），黃國昌說熱臉貼冷屁股而且很生氣（見鏡週刊報導）。"},
                   {"fix": "江和樹說退讓不是不可能（見聯合新聞網報導），黃國昌說熱臉貼冷屁股（見鏡週刊報導）。", "evidence": E1}, arts)
      == "江和樹說退讓不是不可能（見聯合新聞網報導），黃國昌說熱臉貼冷屁股（見鏡週刊報導）。")
for old, bad_fix in (("王大明表示不支持預算全數退回，也要求院長說明。", "王大明表示支持預算全數退回。"), ("國民黨批評民進黨杯葛預算審查，要求道歉。", "民進黨批評國民黨杯葛預算審查。")):
    check(f"縮短版意思相反不採用：{bad_fix}", ev.clean_fix({"where": "other", "text": old}, {"fix": bad_fix, "evidence": []}, arts) == "")
check("縮短版正常刪減可用", ev.clean_fix({"where": "other", "text": "王大明表示不支持預算全數退回，也要求院長說明。"}, {"fix": "王大明表示不支持預算全數退回。", "evidence": []}, arts))
gap = "- **🧩 各陣營都沒講的「缺失拼圖」（事實基準線）**："
check("缺失拼圖：「沒人說明」不查，指名發言和數字仍查", not ev.parse(gap + "各方均未說明預算來源。")[1] and len(ev.parse(gap + "王大明表示預算不足。")[1]) == 1 and len(ev.parse(gap + "未說明300人從哪裡來。")[1]) == 1)
part = lambda t, d=False: {"text": t, "drop": d, "why": ""}  # noqa: E731
row = [{"kind": "text", "field": "other", "pre": "", "parts": [part("王大明支持。"), part("李四痛批。", True), part("他並質疑官員。")]}]
check("前一句拿掉，代名詞開頭的下一句一起拿掉", len(ev.drop_orphans(row)) == 1 and ev.render(row) == "王大明支持。")
check("連接詞不切壞字", ev._join([part("甲。", True), part("此外交部表示遺憾。")]) == "此外交部表示遺憾。" and ev._join([part("甲。", True), part("此外，乙說好。")]) == "乙說好。")
import threads_post as tp  # noqa: E402
none_h = [dict(e, report=ev.enforce(e["report"], e["sources"], [], lambda p, e=e: json.dumps({"units": [{"id": u["id"], "verdict": "none"} for u in ev.parse(e["report"])[1]]}))[0]) for e in hist[:6]]
f6 = [tp.extract_fields(e) for e in none_h]
check("Threads：兩邊盲點都不列就不發，說明文字不會少括號", all(not f or (not ("因此不列" in f["blue"] and "因此不列" in f["green"]) and f["gap"].count("（") == f["gap"].count("）")) for f in f6))
check("GitHub Variables 的關閉開關有傳進流程", "EVIDENCE_CHECK: ${{ vars.EVIDENCE_CHECK }}" in open(os.path.join(SRC, ".github/workflows/auto_news.yml"), encoding="utf-8").read()
      if os.path.exists(os.path.join(SRC, ".github/workflows/auto_news.yml")) else True)

# ---------- 第二輪獨立審查 ----------
for t in ("黃國昌說將提告柯建銘到底。", "王鴻薇抨擊行政院濫用預算。", "賴清德稱國會已經失控。", "卓榮泰要求藍白道歉。"):
    check(f"發言動詞要送查：{t}", len(ev.parse("**【多方對照事實摘要】**：" + t)[1]) == 1)
A9 = ev.article_list([{"source": "聯合新聞網", "title": "預算攻防", "snippet": "王大明表示預算不應該刪減，剩下5個黨團。"}], [])
E9 = [{"a": "A1", "quote": "王大明表示預算不應該刪減，剩下5個黨團"}]
J9 = lambda t, sp="王大明", v="ok", w="summary": ev.judge({"where": w, "head": "", "text": t}, {"verdict": v, "speaker": sp, "evidence": E9}, A9, fx.same_outlet, ["黃國昌", "王大明"])  # noqa: E731
check("摘要寫錯說話的人：拿掉；寫對：留", not J9("黃國昌表示預算不應該刪減。")[0] and J9("王大明表示預算不應該刪減。")[0])
check("摘要沒填說話者：先再問", J9("王大明表示預算不應該刪減。", "")[1] == ev.NO_SPEAKER)
check("職稱後面的陌生人名也核對", not J9("立委陳小華表示預算不應該刪減。")[0])
check("一位數也核對", not J9("恐怕只剩3個黨團。")[0] and J9("恐怕只剩5個黨團。")[0])
check("兩件事各引一家、只有一家對得上：不留", J9("王大明表示預算不應該刪減（見聯合新聞網報導），另外有收賄疑雲（見自由時報報導）。")[1] == ev.WRONG_OUTLET)
for a, b in (("柯文哲", "柯文哲律師鄭深元"), ("賴清德", "賴清德辦公室發言人"), ("柯文哲", "柯文哲的妻子陳佩琪")):
    check(f"代為說話的不算本人：{b}", not ev.same_speaker(a, b))
check("本人：職稱在前在後、並列都認得", all(ev.same_speaker(a, b) for a, b in (("羅智強", "國民黨立委羅智強"), ("羅智強", "羅智強委員"), ("羅智強", "許宇甄、羅智強"), ("江和樹", "江和樹"), ("國民黨立委羅智強", "羅智強"))))
for old, bad_fix in (("王大明表示不會支持預算全數退回，也要求院長說明。", "王大明表示支持預算全數退回。"), ("尚未決定是否支持預算案通過，將再討論說明。", "支持預算案通過，將再討論說明。"),
                     ("王大明批評李小華收賄三千萬。", "李小華收賄三千萬。"), ("若協商破局，民眾黨將退出談判。", "民眾黨將退出談判。")):
    check(f"縮短版改變意思不採用：{bad_fix}", ev.clean_fix({"where": "other", "text": old}, {"fix": bad_fix, "evidence": []}, arts) == "")
check("「不滿…並表示」不算沒人說", len(ev.parse(gap + "王大明不滿預算遭刪並表示將提告。")[1]) == 1)
for t in ("- **🟦 王大明**：反對預算案通過", "🟦 王大明：反對預算案通過", "• 🟨 王大明：反對預算案通過", "- ⚖️ 王大明：反對預算案通過"):
    r = "**【當事人表態對照】**：\n" + t + "\n\n---"
    check(f"表態各種寫法都查：{t[:9]}", [u["head"] for u in ev.parse(r)[1]] == ["王大明"] and ev.render(ev.parse(r)[0]) == r)
check("「某陣營無相關報導」的固定說明不查", not ev.parse("- **只看泛藍媒體的受眾盲點**：本次收集到的泛綠報導尚無相關內容可供檢視（見各陣營無相關報導）。")[1])
check("內容提到「跨陣營共識」照樣查", len(ev.parse("**【多方對照事實摘要】**：藍綠達成跨陣營共識，王大明表示有300人。")[1]) == 1)
seq3 = []
rep_n, _ = ev.enforce(REPORT, ARTS, EXC, lambda p: (seq3.append(p), json.dumps({"units": [x for x in json.loads(fake(REPORT))["units"] if len(seq3) > 1 or x["speaker"] != "温宗諭"]}))[1], fx.same_outlet, fx.PEOPLE_PARTY)
check("AI 漏答的表態會再問一次", len(seq3) == 2 and "温宗諭：將把完整事證" in rep_n)
import ast  # noqa: E402
import re as _re  # noqa: E402
tree = ast.parse(open(os.path.join(SRC, "app.py"), encoding="utf-8").read())
ns = {"re": _re}
exec(compile(ast.Module([n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "extract_stances"], []), "app.py", "exec"), ns)  # noqa: S102
REP_S = "**【當事人表態對照】**：\n- ⬜ 民眾黨：未表態\n\n---"
SUM_S = {"summary": "國民黨立委質疑預算編列不當。行政院長卓榮泰回應依法行政。"}
check("儀表板：查過的期別不從摘要拼湊立場，舊期別照舊", ns["extract_stances"]({"report": REP_S, "evidence": {"units": 5}}, SUM_S) == [] and ns["extract_stances"]({"report": REP_S, "evidence": {"error": "x"}, "cite_check": {"units": 5}}, SUM_S) == [] and ns["extract_stances"]({"report": REP_S}, SUM_S))
import english_edition as ee  # noqa: E402
src_en = open(os.path.join(SRC, "english_edition.py"), encoding="utf-8").read()
check("英文版：拿掉的欄位不可自己補", "{unlisted_rule}" in src_en and ev.NOTE_OTHER.endswith("因此不列。") and ev.NOTE_BLIND.endswith("因此不列。"))

wrong, planted = ev.plant_errors(REPORT)
check("故意改錯：當事人的話互換、數字改掉", "温宗諭：絕不考慮退讓" in wrong and "307人" in wrong and len(planted) == 4, str(planted))
check("故意改錯的統計：錯句還在就算沒抓到，只少引號也一樣", len(ev.still_wrong(planted, wrong.replace("「", "").replace("」", ""))) == 4 and not ev.still_wrong(planted, REPORT))

# ---------- 4. 接到主程式 ----------
check("沒有金鑰時不檢查、報告照原樣", fx.enforce_evidence(REPORT, ARTS, EXC)[0] == REPORT)
keep = fx.API_KEY, fx.call_gemini
calls = []


def broken(prompt, **k):
    calls.append(k)
    raise RuntimeError("timeout")


fx.API_KEY, fx.call_gemini = "test", broken
rep, inf = fx.enforce_evidence(REPORT, ARTS, EXC)
check("AI 失敗：再試一次後照原報告，留錯誤紀錄", rep == REPORT and inf["error"] == "timeout" and len(calls) == 2)
fx.call_gemini = lambda prompt, **k: '{"units":[{"id":"S1","verdict":"ok"}]}'
rep, inf = fx.enforce_evidence(REPORT, ARTS, EXC)
check("AI 只回答一小部分：不拿來刪句子", rep == REPORT and "只回答" in inf["error"])
fx.API_KEY, fx.call_gemini = keep
check("Summary 說明", "未完成" in ev.summary_lines(inf)[0] and "拿掉" in ev.summary_lines(info)[0])

src = open(os.path.join(SRC, "app.py"), encoding="utf-8").read()
check("官網儀表板認得「不列」的說明，不從摘要拼湊", "當事人發言，因此不列" in src and "當事人發言，因此不列" in ev.NOTE_STANCE)
code = open(os.path.join(SRC, "fetch_and_analyze.py"), encoding="utf-8").read()
check("提示詞有第 12 條", "找不到原句就不寫" in code)

print(f"\n=== {sum(results)}/{len(results)} 通過")
sys.exit(0 if all(results) else 1)
