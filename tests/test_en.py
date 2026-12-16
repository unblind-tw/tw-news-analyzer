# -*- coding: utf-8 -*-
"""英文版主流程與檢查的測試（原樹屋 test_en_20261207v3.py，68 項）。
用法：python tests/run_tests.py（會自動準備資料）；或 python tests/test_en.py <程式資料夾> <資料資料夾>"""
import os, sys, json, shutil, tempfile, importlib
SRC = sys.argv[1]; LIVE = sys.argv[2]
tmp = tempfile.mkdtemp()
for f in ("english_edition.py", "glossary_en.json"):
    shutil.copy(os.path.join(SRC, f), tmp)
for f in ("news_history.json", "media_spectrum.json"):
    shutil.copy(os.path.join(LIVE, f), tmp)
os.environ["GEMINI_API_KEY"] = "dummy"
os.environ.pop("GITHUB_STEP_SUMMARY", None)
sys.path.insert(0, tmp)
import english_edition as ee
results = []
def check(name, cond, detail=""):
    results.append(bool(cond)); print(("✅" if cond else "❌"), name, detail)

hist = json.load(open(os.path.join(tmp, "news_history.json"), encoding="utf-8"))
by_id = {e["id"]: e for e in hist}
rules = json.load(open(os.path.join(tmp, "media_spectrum.json"), encoding="utf-8"))
gl = json.load(open(os.path.join(tmp, "glossary_en.json"), encoding="utf-8"))
O = ee.Outlets(rules, gl)

# --- 1. 抽分數 ---
ok = [e["id"] for e in hist if ee.extract_scores(e["report"])["score"] is not None]
full = [e["id"] for e in hist if len(ee.extract_scores(e["report"])["parts"]) == 4]
check("可靠度總分：30 期中抽得到的期數", len(ok) >= 26, f"{len(ok)}/30，四項細分 {len(full)}/30")
s = ee.extract_scores(by_id["20261204_1145"]["report"])
check("12/4 午報：85 分，細分 22/20/21/22", s["score"] == 85 and [p["got"] for p in s["parts"]] == [22, 20, 21, 22], json.dumps(s))
miss = [e["id"] for e in hist if e["id"] not in ok]
print("   抽不到總分的期別：", miss)

# --- 2. 立場分布、全文、連結 ---
cov = ee.coverage_of(by_id["20261203_1845"], O)
check("12/3 晚報：30 篇，未分類 7（媒體光譜 20261204v1 套用後）", cov["total"] == 30 and cov["counts"]["unclassified"] == 7, json.dumps(cov))
b_new = ee.basis_of(by_id["20261204_1145"]); b_old = ee.basis_of(by_id["20261203_1845"])
check("新資料寫出讀到全文的篇數", b_new["fulltext"] == 6 and "6 of 30" in b_new["note"], b_new["note"])
check("舊資料不寫全文篇數（舊算法含摘要）", b_old["fulltext"] is None and "mainly on headlines" in b_old["note"])
links = ee.pick_links(by_id["20261204_1145"], O)
check("連結最多 8 筆、每立場最多 2 筆、媒體不重複", len(links) <= 8 and all(sum(1 for l in links if l["camp"] == c) <= 2 for c in ee.CAMP_ORDER) and len({(l['camp'], l['outlet']) for l in links}) == len(links), str([(l['camp'], l['outlet']) for l in links]))
check("連結的媒體名稱都是英文（名單內）", all(not ee.CJK_RE.search(l["outlet"]) for l in links if l["outlet_listed"]))

# --- 3. 提示詞 ---
pr = ee.build_prompt(by_id["20261204_1145"], gl, O, b_new, s, False)
for zh, en in [("盧秀燕", "Lu Shiow-yen"), ("蔣萬安", "Chiang Wan-an"), ("陳學聖", "Apollo Chen"), ("國民黨", "Kuomintang (KMT)"), ("自由時報電子報", "Liberty Times")]:
    check(f"對照表有 {zh} = {en}", f"= {en}" in pr and zh in pr.split("GLOSSARY")[1].split("BACKGROUND")[0])
check("提示詞含分數與全文說明", "85/100" in pr and "6 of 30" in pr)
e14 = by_id["20261204_1145"]; txt14 = e14["report"] + "".join(a["title"] for a in e14["sources"])
unused = [p["zh"] for p in gl["people"] if p["zh"] not in txt14]
gsec = pr.split("GLOSSARY")[1].split("BACKGROUND")[0]
check("沒有用到的人名不放進對照表", unused and not any(f"\n{zh}" in "\n" + gsec for zh in unused), f"未出現的 {len(unused)} 人都沒放進去")
check("連結不含未分類媒體、標題沒有換行", all(l["camp"] != "unclassified" and "\n" not in l["title_zh"] for x in hist for l in ee.pick_links(x, O)))
# v5.3：加了第 21 條（因果）、中立組與外國人名規則，上限由 16k 調到 17.5k
check("提示詞長度合理（< 17.5k 字元）", len(pr) < 17500, f"{len(pr)} 字元")
pr_c = ee.build_prompt(by_id["20261204_1145"], gl, O, b_new, s, True)
check("一致性被標記時，提示詞加上提醒", "引述與發言者可能不一致" in pr_c and "引述與發言者可能不一致" not in pr)

# --- 4. 檢查 ---
GOOD = {
  "headline": "KMT figures float drafting Lu Shiow-yen for legislative by-election",
  "what_all_sides_report": "After the 28 November local elections, eight legislative seats need by-elections. Some KMT Central Standing Committee members proposed drafting outgoing Taichung mayor Lu Shiow-yen.",
  "framing": [{"camp": "blue", "outlets": ["China Times", "UDN"], "summary": "Framed the idea as a strategic opening for 2028."},
              {"camp": "green", "outlets": ["Liberty Times", "SETN"], "summary": "Focused on internal rivalry and doubts about Lu's prospects."},
              # v5.3：中文表格有中立組，合格輸出也要有
              {"camp": "neutral", "outlets": ["CTS"], "summary": "Quoted Lu's own reply that the KMT must carry out sweeping reform."}],
  "missed_if_blue_only": "Criticism from a TPP official who called the plan a calculation aimed at an outright KMT majority.",
  "missed_if_green_only": "Grassroots KMT calls for party reform and stronger opposition cooperation.",
  "nobody_explained": "The legal timetable for the eight by-elections and when the seats formally fall vacant.",
  "source_trail": "CTS first reported Lu's response at 18:33 on 2 December.",
  "reliability_verdict": "Lu's public response is confirmed; motives attributed to party figures are commentary.",
  "context_notes": ["The Kuomintang (KMT) is Taiwan's main opposition party."],
  "names_not_in_glossary": [{"zh": "江和樹", "en": "Chiang Ho-shu"}]}
check("合格輸出通過檢查", ee.validate(GOOD) == [], str(ee.validate(GOOD)))
bad = dict(GOOD); bad["headline"] = "盧秀燕 by-election"
check("英文欄位有中文字 → 退回", any("中文字" in p for p in ee.validate(bad)))
bad = dict(GOOD); bad["framing"] = [GOOD["framing"][0]]
check("只有一個陣營 → 退回", ee.validate(bad))
bad = dict(GOOD); del bad["nobody_explained"]
check("缺欄位 → 退回", ee.validate(bad))
bad = dict(GOOD); bad["headline"] = "x" * 200
check("標題太長 → 退回", ee.validate(bad))
check("names_not_in_glossary 的中文欄位允許中文", ee.validate(GOOD) == [])

# --- 4b. 20261204v2 新增的檢查（依 12/4 四期試產發現的問題）---
e18 = by_id["20261203_1845"]
nums = ee.number_table(e18)
nt = {zh: en for zh, en, _ in nums}
check("金額表：857億＝85.7 billion、4700億＝470 billion", nt.get("857億") == "85.7 billion" and nt.get("4700億") == "470 billion", str(nt))
people = ee.allowed_people(gl)
def V(**kw):
    d = json.loads(json.dumps(GOOD)); d.update(kw); return ee.validate(d, nums, people)
bad_money = V(what_all_sides_report="The Cabinet said the remaining fiscal surplus is only NT$857 billion, against a cost of NT$470 billion.")
check("試產錯誤重現：NT$857 billion → 退回，並附正確換算", any("857億＝NT$85.7 billion" in p for p in bad_money), str(bad_money))
check("正確金額通過", V(what_all_sides_report="The Cabinet said the usable surplus is NT$85.7 billion, against a cost of NT$470 billion.") == [])
check("換算成美元 → 退回", any("US$" in p for p in V(what_all_sides_report="The payment costs NT$470 billion (about US$14.3 billion) in total, the Cabinet said.")))
bad_name = V(what_all_sides_report="Taipei Mayor Chiang Wan-asia said the party has a nomination mechanism and must reform itself.")
check("試產錯誤重現：Chiang Wan-asia → 退回", any("Chiang Wan-asia" in p for p in bad_name), str(bad_name))
check("對照表拼法通過", V(what_all_sides_report="Taipei Mayor Chiang Wan-an said the party has a nomination mechanism and must reform itself.") == [])
check("對照表沒有、但列進待核對的人名可通過", V(what_all_sides_report="A TPP figure, Chiang Ho-shu, criticised the proposal as a calculation for a majority.") == [])
check("一般英文連字號詞不誤判（Post-election、Cross-camp）", V(what_all_sides_report="Post-election Cross-camp talks continued, said Taipei Mayor Chiang Wan-an at a briefing.") == [])
fr = json.loads(json.dumps(GOOD["framing"])); fr.append({"camp": "neutral", "outlets": ["CTS"], "summary": "Reported objectively on the apology."})
check("framing 用 objectively → 退回", any("objectively" in p for p in V(framing=fr)))
cl = ee.clean(dict(GOOD, framing=[{"camp": "blue", "outlets": ["China Times", "中時新聞網", "Formosa E-Paper"], "summary": "x y z"}, GOOD["framing"][1]],
                   missed_if_blue_only="Readers of only blue-leaning outlets would have missed the online petition.",
                   missed_if_green_only="Readers relying solely on green-leaning outlets would have missed detailed specifics of the case.",
                   context_notes=["the Kuomintang (KMT), Taiwan's main opposition party", "short"]),
              ee.allowed_outlets(by_id["20261204_1145"], O))
check("中文媒體名、名單外媒體名被濾掉", cl["framing"][0]["outlets"] == ["China Times"], str(cl["framing"][0]["outlets"]))
check("「Readers...missed」開頭被拿掉", cl["missed_if_blue_only"] == "The online petition." and cl["missed_if_green_only"].startswith("Detailed specifics"), cl["missed_if_blue_only"] + " | " + cl["missed_if_green_only"])
check("背景說明補成句子、太短的丟掉", cl["context_notes"] == ["The Kuomintang (KMT), Taiwan's main opposition party."], str(cl["context_notes"]))
pr18 = ee.build_prompt(e18, gl, O, ee.basis_of(e18), ee.extract_scores(e18["report"]), False)
check("提示詞含金額表與允許的媒體名（附立場）", "857億 = 85.7 billion" in pr18 and "- Liberty Times (green-leaning)" in pr18.split("ALLOWED OUTLET NAMES")[-1].split("NUMBER TABLE")[0])
check("洋流有固定譯法", any(x["zh"] == "洋流" for x in gl["terms"]) and "洋流" in ee.glossary_for(by_id["20261203_0745"], gl, O))

# --- 4c. 20261204v3（第二輪試產發現的問題）---
check("音譯中文詞 → 退回（Wu-hu-chiang）", any("Wu-hu-chiang" in p for p in V(headline="KMT members suggest Wu-hu-chiang for legislative by-elections")))
check("一般英文三段連字號不誤判", V(what_all_sides_report="Up-to-date figures were released, the Cabinet said in a brief statement today.") == [])
fr2 = json.loads(json.dumps(GOOD["framing"])); fr2.append({"camp": "neutral", "outlets": ["CTS"], "summary": "Reported the figures without added commentary."})
check("framing 寫 without added commentary → 退回", any("without added commentary" in p for p in V(framing=fr2)))
allow14 = ee.allowed_outlets(by_id["20261204_1145"], O)
cl2 = ee.clean(dict(GOOD, framing=[{"camp": "green", "outlets": ["Liberty Times", "Mirror Media"], "summary": "Outlets highlighted doubts."},
                                   {"camp": "blue", "outlets": ["China Times", "China Times"], "summary": "emphasised strategy."},
                                   {"camp": "neutral", "outlets": ["CTS", "Mirror Media"], "summary": "These outlets focused on Lu's reply."}],
                   nobody_explained="the statutory timeline for the eight by-elections."), allow14)
fx = {f["camp"]: f for f in cl2["framing"]}
check("鏡週刊只留在綠營組（中立組被濾掉）", "Mirror Media" in fx["green"]["outlets"] and "Mirror Media" not in fx["neutral"]["outlets"], json.dumps(cl2["framing"], ensure_ascii=False))
check("重複媒體名去掉", fx["blue"]["outlets"] == ["China Times"])
check("framing 開頭的 Outlets／These outlets 拿掉、首字大寫", fx["green"]["summary"] == "Highlighted doubts." and fx["neutral"]["summary"] == "Focused on Lu's reply." and fx["blue"]["summary"] == "Emphasised strategy.")
check("欄位首字大寫", cl2["nobody_explained"].startswith("The statutory"))
g14 = ee.glossary_for(by_id["20261204_1145"], gl, O)
check("對照表有五虎將、立法院長", "五虎將 = the 'five tiger generals'" in g14 and "立法院長 = Legislative Speaker" in g14)

# --- 5. 產生流程（模擬 AI）---
class Fake:
    def __init__(self, outs): self.outs, self.prompts = list(outs), []
    def __call__(self, prompt):
        self.prompts.append(prompt); o = self.outs.pop(0)
        if isinstance(o, Exception): raise o
        return o, {"promptTokenCount": 7000, "candidatesTokenCount": 1200, "thoughtsTokenCount": 800}
f = Fake([json.dumps(GOOD)]); ee.call_gemini = f
item, log = ee.generate(by_id["20261204_1145"], gl, O)
check("一次通過：1 次呼叫，欄位齊全", item and log["calls"] == 1 and item["reliability"]["score"] == 85 and item["coverage"]["total"] == 30 and item["period_en"] == "midday edition")
check("待核對人名有記錄", [(n["zh"], n["en"]) for n in item["names_to_check"]] == [("江和樹", "Chiang Ho-shu")])
bad = dict(GOOD); bad["headline"] = "盧秀燕"
f = Fake([json.dumps(bad), json.dumps(GOOD)]); ee.call_gemini = f
item, log = ee.generate(by_id["20261204_1145"], gl, O)
check("第一次有中文字 → 附原因重產 → 通過", item and log["calls"] == 2 and "REJECTED" in f.prompts[1] and "中文字" in f.prompts[1])
f = Fake(["不是 JSON", "還是不是", "仍然不是"]); ee.call_gemini = f
item, log = ee.generate(by_id["20261204_1145"], gl, O)
check("三次都失敗 → 不產生", item is None and log["calls"] == 3)

# --- 5b. 20261204v4：自動修正與累積回饋（依主流程實測：Chiang Wan-ahn、第 2 次又用 objectively）---
e14 = by_id["20261204_1145"]
pres = ee.entry_people(e14, gl)
check("這一期出現的人包含蔣萬安、盧秀燕", "Chiang Wan-an" in pres and "Lu Shiow-yen" in pres)
for wrong in ("Chiang Wan-ahn", "Chiang Wan-asia"):
    d = json.loads(json.dumps(GOOD)); d["what_all_sides_report"] = f"Taipei Mayor {wrong} said the party has a nomination mechanism and must reform."
    d["framing"][0]["summary"] = f"Quoted {wrong} on reform."
    fx = ee.autofix(d, pres, ee.allowed_people(gl))
    check(f"人名 {wrong} 自動改成 Chiang Wan-an，之後通過檢查", "Chiang Wan-an said" in d["what_all_sides_report"] and "Quoted Chiang Wan-an" in d["framing"][0]["summary"] and ee.validate(d, ee.number_table(e14), ee.allowed_people(gl)) == [], str(fx))
d = json.loads(json.dumps(GOOD)); d["what_all_sides_report"] = "A TPP figure, Chiang Ho-chu, criticised the plan as a calculation aimed at a majority."
d["names_not_in_glossary"] = []
ee.autofix(d, pres, ee.allowed_people(gl))
check("名字第一個字不同的人不亂改（Chiang Ho-chu 保持原樣、仍要退回）", "Chiang Ho-chu" in d["what_all_sides_report"] and ee.validate(d, ee.number_table(e14), ee.allowed_people(gl)))
d = json.loads(json.dumps(GOOD)); d["framing"].append({"camp": "neutral", "outlets": ["CTS"], "summary": "Reported objectively on Lu's reply, without added commentary."})
fx = ee.autofix(d, pres, ee.allowed_people(gl))
check("評價副詞與 without commentary 直接刪掉", d["framing"][-1]["summary"] == "Reported on Lu's reply." and ee.validate(d, ee.number_table(e14), ee.allowed_people(gl)) == [], d["framing"][-1]["summary"])
d = json.loads(json.dumps(GOOD)); d["framing"].append({"camp": "neutral", "outlets": ["CTS"], "summary": "Provided a factual timeline of events."})
ee.autofix(d, pres, ee.allowed_people(gl))
check("v5.1：factual 形容詞直接刪掉（v4 是退回重寫）", d["framing"][-1]["summary"] == "Provided a timeline of events." and ee.validate(d, ee.number_table(e14), ee.allowed_people(gl)) == [], d["framing"][-1]["summary"])
d = json.loads(json.dumps(GOOD)); d["framing"].append({"camp": "neutral", "outlets": ["CTS"], "summary": "Provided balanced coverage of events."})
ee.autofix(d, pres, ee.allowed_people(gl))
check("balanced 仍退回重寫（刪掉可能改變意思）", any("balanced" in p for p in ee.validate(d, ee.number_table(e14), ee.allowed_people(gl))))
bad1 = json.loads(json.dumps(GOOD)); bad1["headline"] = "KMT members suggest Wu-hu-chiang for by-elections"
bad2 = json.loads(json.dumps(GOOD)); bad2["framing"].append({"camp": "neutral", "outlets": ["CTS"], "summary": "Gave a balanced account of the dispute."})
f = Fake([json.dumps(bad1), json.dumps(bad2), json.dumps(GOOD)]); ee.call_gemini = f
item, log = ee.generate(e14, gl, O)
check("累積回饋：第 3 次的提示詞同時列出第 1、2 次的問題", item and log["calls"] == 3 and "Wu-hu-chiang" in f.prompts[2] and "balanced" in f.prompts[2])
d = json.loads(json.dumps(GOOD)); d["what_all_sides_report"] = "Taipei Mayor Chiang Wan-ahn said the party has a nomination mechanism and must reform."
f = Fake([json.dumps(d)]); ee.call_gemini = f
item, log = ee.generate(e14, gl, O)
check("拼錯人名一次就過（不必重寫），紀錄有寫自動修正", item and log["calls"] == 1 and any("Chiang Wan-ahn → Chiang Wan-an" in x for x in log["autofix"]))
md = ee.render_markdown(ee.generate.__globals__["clean"](GOOD) | {"id": "x", "date_str": "2026-12-04 11:45", "period_en": "midday edition", "reliability": s, "coverage": cov, "basis": b_new, "links": links, "caution": "", "ai_disclosure": ee.AI_DISCLOSURE})
check("預覽 Markdown 有日期、分數、連結", "Friday 4 December 2026" in md and "85/100" in md and "Read the originals" in md)

# --- 6. 主程式 ---
os.chdir(tmp)
def run(argv, env):
    os.environ["ENGLISH_EDITION"] = env
    importlib.reload(ee)
    ee.call_gemini = Fake([json.dumps(GOOD), json.dumps(GOOD)])
    # 這一段只測開關與寫檔。GOOD 是 12/4 午報的內容，v5.3 起會被其他期的檢查擋下（人名、陣營對不上），所以這裡跳過內容檢查
    ee.validate = lambda *a, **k: []
    return ee.run(argv)
EN = os.path.join(tmp, "news_history_en.json")
run([], "off")
check("off：不產生檔案", not os.path.exists(EN))
run([], "")
check("沒設定：視同 off", not os.path.exists(EN))
run(["--entry", "20261203_1145", "--dry-run"], "off")
check("--entry --dry-run：off 也能試產，但不寫檔", not os.path.exists(EN))
run([], "preview")
d = json.load(open(EN, encoding="utf-8"))
check("preview：寫入最新一期", len(d) == 1 and d[0]["id"] == hist[0]["id"])
before = open(EN, "rb").read()
run([], "preview")
check("同一期不重產", open(EN, "rb").read() == before)
run(["--entry", "20261203_1845"], "preview")
d = json.load(open(EN, encoding="utf-8"))
check("指定舊期別：加入並依期別排序（新到舊）", [x["id"] for x in d] == [hist[0]["id"], "20261203_1845"])
run(["--entry", hist[0]["id"], "--force"], "preview")
d = json.load(open(EN, encoding="utf-8"))
check("--force：覆蓋同一期，不重複", len(d) == 2)
os.environ["ENGLISH_EDITION"] = "preview"; importlib.reload(ee)
def boom(p): raise RuntimeError("網路斷了")
ee.call_gemini = boom
check("任何錯誤都不讓流程失敗（main 回傳 0）", ee.main.__call__() == 0 if (sys.argv.__setitem__(slice(1, None), ["--entry", "20261203_0745", "--force"]) or True) else False)
check("中文資料檔沒有被改動", open("news_history.json", "rb").read() == open(os.path.join(LIVE, "news_history.json"), "rb").read())
print(f"\n=== {sum(results)}/{len(results)} 通過 ===")
shutil.rmtree(tmp, ignore_errors=True)
sys.exit(0 if all(results) else 1)
