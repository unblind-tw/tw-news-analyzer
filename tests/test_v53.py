# -*- coding: utf-8 -*-
"""英文版 v5.3 測試：12/10–12/11 試跑抽查的 A 類錯誤回歸、中立組漏寫、外國人名誤擋，加上不誤報。
資料：tests/data/news_history_20261212.json、news_history_en_20261212.json（12/10 早報到 12/12 早報，共 7 期，
v5.2 實際產出的英文版）。
用法：python tests/run_tests.py（會自動準備資料）；或 python tests/test_v53.py <程式與對照表資料夾> <資料資料夾>"""
import os, sys, json, shutil, tempfile, copy

SRC = sys.argv[1]; DATA = sys.argv[2]
tmp = tempfile.mkdtemp()
for f in ("english_edition.py", "glossary_en.json"):
    shutil.copy(os.path.join(SRC, f), tmp)
shutil.copy(os.path.join(DATA, "media_spectrum.json"), tmp)
os.environ["GEMINI_API_KEY"] = "dummy"
os.environ.pop("GITHUB_STEP_SUMMARY", None)
sys.path.insert(0, tmp)
import english_edition as ee

results = []
def check(name, cond, detail=""):
    results.append(bool(cond)); print(("✅" if cond else "❌"), name, detail)

SNAP = os.path.join(SRC, "tests", "data")
zh = {e["id"]: e for e in json.load(open(os.path.join(SNAP, "news_history_20261212.json"), encoding="utf-8"))}
en = {e["id"]: e for e in json.load(open(os.path.join(SNAP, "news_history_en_20261212.json"), encoding="utf-8"))}
# 12/9 以前的快照也拿來查「不誤報」
zh_old = {e["id"]: e for e in json.load(open(os.path.join(SNAP, "news_history_20261209.json"), encoding="utf-8"))}
en_old = {e["id"]: e for e in json.load(open(os.path.join(SNAP, "news_history_en_20261209.json"), encoding="utf-8"))}
gl = json.load(open(os.path.join(tmp, "glossary_en.json"), encoding="utf-8"))
rules = json.load(open(os.path.join(tmp, "media_spectrum.json"), encoding="utf-8"))
O = ee.Outlets(rules, gl)
people = ee.allowed_people(gl)
by_zh = {}
for p in gl["people"]:
    by_zh.setdefault(p["zh"], p)


def as_ai_output(item):
    d = {k: item[k] for k in ee.TEXT_FIELDS}
    d["framing"] = copy.deepcopy(item["framing"]); d["context_notes"] = list(item.get("context_notes", []))
    d["names_not_in_glossary"] = [dict(n) for n in item.get("names_to_check", [])]
    return d


def run_checks(d, e):
    fixes = ee.autofix_listed(d, gl) + ee.autofix(d, ee.entry_people(e, gl), people)
    return fixes, ee.validate(d, ee.number_table(e), people, e, gl)


def v53_only(d, e):
    return ee.framing_camp_problems(d, e) + ee.homonym_problems(d, e, gl) + ee.causal_problems(d, e, gl)


print("=== 一、對照表 v6 ===")
check("對照表版本是 v6 以後（v6 的內容都還在）", int(gl["version"].rsplit("v", 1)[1]) >= 6, gl["version"])
check("許宇甄 = Hsu Yu-chen（立法院英文名單 Hsu, Yu-Chen），有出處",
      by_zh.get("許宇甄", {}).get("en") == "Hsu Yu-chen" and by_zh["許宇甄"].get("source"))
check("許毓仁 = Hsu Yu-jen（用來擋同音不同人）", by_zh.get("許毓仁", {}).get("en") == "Hsu Yu-jen")
check("第 11 屆立委至少 100 人有官方英文名（另 21 人原本就在對照表，寫法不動）",
      sum(1 for p in gl["people"] if "nodeid=37104" in p.get("source", "")) >= 100)
check("已有的寫法不被覆蓋（江啟臣 Johnny Chiang、韓國瑜 Han Kuo-yu、黃珊珊 Vivian Huang）",
      by_zh["江啟臣"]["en"] == "Johnny Chiang" and by_zh["韓國瑜"]["en"] == "Han Kuo-yu" and by_zh["黃珊珊"]["en"] == "Vivian Huang")
check("范斯、萬斯 = JD Vance；盧比歐 = Marco Rubio",
      by_zh["范斯"]["en"] == by_zh["萬斯"]["en"] == "JD Vance" and by_zh["盧比歐"]["en"] == "Marco Rubio")
terms = {t["zh"]: t for t in gl["terms"]}
check("新詞：環境基本法、氣候變遷因應法、執法空窗期、倒行逆施（uncertain）",
      terms["環境基本法"]["en"] == "Basic Environment Act" and terms["氣候變遷因應法"]["en"] == "Climate Change Response Act"
      and "執法空窗期" in terms and terms["倒行逆施"]["status"] == "uncertain")
check("每個新條目都有 status；verified 一定有 source",
      all(p.get("status") in ("verified", "common", "uncertain") for p in gl["people"] + gl["terms"])
      and all(p.get("source") for p in gl["people"] + gl["terms"] if p.get("status") == "verified"))
zh_names = [p["zh"] for p in gl["people"]]
check("人名中文不重複", len(zh_names) == len(set(zh_names)))
en_to_zh = {}
for p in gl["people"]:
    en_to_zh.setdefault(p["en"], set()).add(p["zh"])
dup = {k: v for k, v in en_to_zh.items() if len(v) > 1}
check("英文名重複的只有同一人的不同譯名（范斯／萬斯、盧比歐／魯比歐）",
      set(dup) <= {"JD Vance", "Marco Rubio"}, str(dup))

print("\n=== 二、回歸：12/10–12/11 試跑抽查的錯誤 ===")
# A1：12/11 午報 沈伯洋收逾 200 萬抖內 prompting 內政部開 13 次跨部會會議（中文沒有這個因果）
d = as_ai_output(en["20261211_1145"]); e = zh["20261211_1145"]
fx, probs = run_checks(d, e)
check("A1 12/11 午報「prompting the Ministry of the Interior to hold 13 meetings」→ 退回",
      any("因果" in p and "prompting" in p for p in probs), str([p[:80] for p in probs]))
# 改成兩件事分開寫 → 這一項不再擋
d2 = as_ai_output(en["20261211_1145"])
d2["what_all_sides_report"] = d2["what_all_sides_report"].replace(
    "received over NT$2 million in online streaming donations, prompting the Ministry of the Interior to hold 13 cross-agency meetings.",
    "received over NT$2 million in online streaming donations. The Ministry of the Interior said it has held 13 cross-agency meetings.")
check("A1 改成兩件事分開寫 → 因果檢查通過", not ee.causal_problems(d2, e, gl), str(ee.causal_problems(d2, e, gl)))
# 中文同一句有寫因果時不擋（假造：中文明寫「沈伯洋…引發內政部開 13 次會議」）
e_fake = dict(e, report=e["report"] + "\n沈伯洋收抖內引發內政部已開13次跨部會會議。")
check("中文同一句有因果字眼（引發）→ 不擋", not ee.causal_problems(as_ai_output(en["20261211_1145"]), e_fake, gl))
# 後一句以「對此」開頭承接前一句 → 不擋
e_fake2 = dict(e, report=e["report"] + "\n沈伯洋直播收逾200萬抖內。對此內政部已開13次跨部會會議。")
check("後一句以「對此」開頭承接前一句 → 不擋", not ee.causal_problems(as_ai_output(en["20261211_1145"]), e_fake2, gl))

# A2：12/11 晚報 許宇甄寫成前立委許毓仁的 Hsu Yu-jen
d = as_ai_output(en["20261211_1845"]); e = zh["20261211_1845"]
check("A2 原文有 Hsu Yu-jen", "Hsu Yu-jen" in json.dumps(d, ensure_ascii=False))
fx, probs = run_checks(d, e)
check("A2 AI 把許宇甄列成 Hsu Yu-jen → 程式直接換成對照表的 Hsu Yu-chen",
      any("Hsu Yu-jen → Hsu Yu-chen" in x for x in fx) and "Hsu Yu-jen" not in json.dumps({k: d[k] for k in ee.TEXT_FIELDS}),
      str(fx))
# AI 沒列進 names_not_in_glossary、直接寫 Hsu Yu-jen（對照表上是許毓仁）→ 同音不同人，退回
d = as_ai_output(en["20261211_1845"])
d["names_not_in_glossary"] = [n for n in d["names_not_in_glossary"] if n.get("zh") != "許宇甄"]
probs = ee.homonym_problems(d, e, gl)
check("A2 沒列、直接寫 Hsu Yu-jen → 退回（中文沒有許毓仁）", any("Hsu Yu-jen" in p and "許毓仁" in p for p in probs), str(probs))
# AI 把許宇甄列成另一位立委的英文名 → 退回
d = as_ai_output(en["20261211_1845"])
for n in d["names_not_in_glossary"]:
    if n.get("zh") == "許宇甄":
        n["zh"] = "許宇真"  # 假設 AI 寫錯中文、英文卻用了對照表上許毓仁的寫法
probs = ee.homonym_problems(d, e, gl)
check("names_not_in_glossary 的英文名是對照表上另一人的寫法 → 退回", any("許毓仁" in p for p in probs), str(probs))

# 中立組：12/10 三期、12/11 午報漏掉公媒／通訊社與商業綜合
for i in ("20261210_0745", "20261210_1145", "20261210_1845", "20261211_1145"):
    check(f"{i} 中文表格有中立組", "neutral" in (ee.required_camps(zh[i]) or []))
    check(f"{i} 英文漏中立組 → 退回", ee.framing_camp_problems(as_ai_output(en[i]), zh[i]))
for i in ("20261211_0745", "20261211_1845", "20261212_0745"):
    check(f"{i} 有寫中立組 → 不擋", not ee.framing_camp_problems(as_ai_output(en[i]), zh[i]))
pr = ee.build_prompt(zh["20261210_0745"], gl, O, ee.basis_of(zh["20261210_0745"]),
                     ee.extract_scores(zh["20261210_0745"]["report"]), False)
check("提示詞明列要寫的陣營，不再寫「usually blue and green」",
      "exactly one item for each of these camps" in pr and "blue, green, neutral" in pr and "usually blue and green" not in pr)
check("提示詞有第 21 條（因果、先後）", "21. Cause and sequence" in pr)
check("提示詞的外國人名規則有 Western", '"origin": "Western"' in pr and "Japanese or Korean" in pr)

print("\n=== 三、不誤報：v5.3 新檢查對其他期 ===")
for i in sorted(en):
    if i in ("20261211_1145", "20261210_0745", "20261210_1145", "20261210_1845"):
        continue
    d = as_ai_output(en[i])
    run_checks(d, zh[i])
    check(f"{i} 新檢查不誤報", not v53_only(d, zh[i]), str(v53_only(d, zh[i])))
for i in sorted(en_old):
    if i not in zh_old:
        continue
    d = as_ai_output(en_old[i])
    ee.autofix_listed(d, gl); ee.autofix(d, ee.entry_people(zh_old[i], gl), people)
    extra = ee.homonym_problems(d, zh_old[i], gl) + ee.causal_problems(d, zh_old[i], gl)
    check(f"{i}（12/9 以前）同音、因果檢查不誤報", not extra, str(extra))

print("\n=== 四、單元測試：陣營表格 ===")
e_white_empty = {"report": "|立場分類|本次上榜媒體|a|b|\n|---|---|---|---|\n|泛藍傾向|UDN|x|y|\n|泛綠傾向|自由時報|x|y|\n"
                           "|泛白／第三勢力傾向|（無專屬原生媒體上榜）|（無）|（無）|\n|公媒／通訊社與商業綜合|ETtoday新聞雲|x|y|\n"}
check("泛白寫（無…）不算，要求 blue、green、neutral", ee.required_camps(e_white_empty) == ["blue", "green", "neutral"],
      str(ee.required_camps(e_white_empty)))
e_variant = {"report": "|【立場分類】|媒體|a|b|\n|---|---|---|---|\n|🟦 泛藍傾向|UDN|x|y|\n|🟩 泛綠／本土派傾向|自由時報|x|y|\n|泛白／第三勢力|民眾之聲|x|y|\n"}
check("其他寫法（🟦、泛綠／本土派、【立場分類】、泛白）也認得", ee.required_camps(e_variant) == ["blue", "green", "white"],
      str(ee.required_camps(e_variant)))
check("沒有表格 → 只要求藍綠（舊格式）", ee.required_camps({"report": "沒有表格"}) is None
      and "blue and green" in ee.framing_camps_rule({"report": "沒有表格"}))

print("\n=== 五、單元測試：外國人名（12/10 晚報 Vance、Rubio 被擋三次） ===")
e = zh["20261210_1845"]
base = as_ai_output(en["20261210_1845"])
d = copy.deepcopy(base)
d["what_all_sides_report"] += " US Vice President JD Vance and Secretary of State Marco Rubio were also discussed."
d["names_not_in_glossary"] = [n for n in d["names_not_in_glossary"] if n.get("zh") not in ("范斯", "盧比歐")]
check("Vance、Rubio 在對照表裡 → 不擋", not ee.foreign_name_problems(d, e, gl) and not ee.homonym_problems(d, e, gl),
      str(ee.foreign_name_problems(d, e, gl) + ee.homonym_problems(d, e, gl)))
d = copy.deepcopy(base)
d["what_all_sides_report"] += " California Governor Gavin Newsom was also mentioned."
d["names_not_in_glossary"].append({"zh": "紐森", "en": "Gavin Newsom", "type": "person", "origin": "Western"})
check("對照表沒有的美國人（origin: Western）→ 可以寫英文原名", not ee.foreign_name_problems(d, e, gl))
d = copy.deepcopy(base)
d["names_not_in_glossary"].append({"zh": "高市早苗", "en": "Sanae Takaichi", "type": "person", "origin": "other"})
check("日本人（origin: other）自己拼名字 → 仍退回", ee.foreign_name_problems(d, e, gl))

print("\n=== 六、AI 對照檢查提示詞 ===")
r = ee.build_review_prompt(zh["20261211_1145"], as_ai_output(en["20261211_1145"]))
check("第 10 項：中文沒講的因果、先後", "10. A cause, purpose or time order" in r and "prompting" in r)
check("第 8 項：逐一核對所有人名（含美國、歐洲）", "Check every name in the English one by one" in r and "American and European" in r)

print("\n=== 七、v5.3.1 特殊字母（12/11 午報試產：Yeh Yuan-c\u210eih） ===")
d = copy.deepcopy(as_ai_output(en["20261211_1145"]))
d["missed_if_blue_only"] = "KMT legislators Hsu Chiao-hsin and Yeh Yuan-c\u210eih also collected donations."
d["names_not_in_glossary"] = list(d.get("names_not_in_glossary") or []) + [{"zh": "測試", "en": "\uff21bc Def", "type": "person", "origin": "Taiwan"}]
fx = ee.normalize_letters(d)
check("ℎ → h：Yeh Yuan-chih", "Yeh Yuan-chih" in d["missed_if_blue_only"] and fx, str(fx))
check("全形 Ａ → A（names_not_in_glossary 也換）", d["names_not_in_glossary"][-1]["en"] == "Abc Def")
check("重音字母（é、ü）與中文不動", ee.normalize_letters({"what_all_sides_report": "Café Müller 中文"}) == [])
check("odd_letters：俄文、希臘字母要抓", ee.odd_letters("Y\u0435h Yuan-chih \u03b1") == ["\u03b1", "\u0435"])
check("odd_letters：一般英文、重音字母、中文不抓", ee.odd_letters("Café Müller 沈伯洋 NT$2 million — “quoted”") == [])
d = copy.deepcopy(as_ai_output(en["20261211_1145"]))
d["what_all_sides_report"] += " Y\u0435h Yuan-chih said so."
check("validate：換不掉的特殊字母 → 退回", any("特殊字母" in p for p in ee.validate(d, None, people, zh["20261211_1145"], gl)))

print(f"\n=== {sum(results)}/{len(results)} 通過 ===")
shutil.rmtree(tmp, ignore_errors=True)
sys.exit(0 if all(results) else 1)
