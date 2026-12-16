# -*- coding: utf-8 -*-
"""英文版 v5.4 測試：使用者 12/12 20:52「放寬人名拼音的審查，並且在人名後面放括號＋中文名」。
- 每個人名（對照表有的人也一樣）第一次出現時補上中文名；標題不加
- 拼法問題（中國大陸拼音、和對照表另一人同名）只提醒、不退回
- 對錯人仍退回：英文寫了中文沒有的對照表人物；列的中文名不在中文報告裡又和別人同名
資料：tests/data/news_history_20261212.json、news_history_en_20261212.json。
用法：python tests/run_tests.py（會自動準備資料）；或 python tests/test_v54.py <程式與對照表資料夾> <資料資料夾>"""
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
gl = json.load(open(os.path.join(tmp, "glossary_en.json"), encoding="utf-8"))
people = ee.allowed_people(gl)
by_zh = {p["zh"]: p for p in gl["people"]}


def as_ai_output(item):
    d = {k: item[k] for k in ee.TEXT_FIELDS}
    d["framing"] = copy.deepcopy(item["framing"]); d["context_notes"] = list(item.get("context_notes", []))
    d["names_not_in_glossary"] = [dict(n) for n in item.get("names_to_check", [])]
    return d


def body(out):
    return " ".join([out[k] for k in ee.TEXT_FIELDS if k != "headline"] + [f["summary"] for f in out["framing"]])


def strip_zh(d):
    """快照的英文已經補過中文名；拿掉括號，模擬 AI 剛寫好的樣子。"""
    import re
    for k in ee.TEXT_FIELDS:
        d[k] = re.sub(r"\s*[（(][㐀-鿿·．]+[）)]", "", d[k])
    for f in d["framing"]:
        f["summary"] = re.sub(r"\s*[（(][㐀-鿿·．]+[）)]", "", f["summary"])
    return d


print("=== 一、對照表上的人也補中文名 ===")
e = {"report": "行政院長卓榮泰表示……卓榮泰說……民眾黨主席黃國昌回應。", "sources": [{"title": "卓榮泰：不會覆議"}]}
d = {k: "" for k in ee.TEXT_FIELDS}
d.update(headline="Cho Jung-tai Says No Veto", what_all_sides_report="Premier Cho Jung-tai said no. Later Cho Jung-tai repeated it.",
         source_trail="TPP chairman Huang Kuo-chang replied.", framing=[], context_notes=[], names_not_in_glossary=[])
cho, huang = by_zh.get("卓榮泰", {}).get("en"), by_zh.get("黃國昌", {}).get("en")
check("對照表有卓榮泰＝Cho Jung-tai、黃國昌＝Huang Kuo-chang", cho == "Cho Jung-tai" and huang == "Huang Kuo-chang", f"{cho}／{huang}")
out = ee.clean(d, None, gl, e); added = out.pop("_zh_added")
check("對照表人物：正文第一次出現補上中文名，只補一次",
      out["what_all_sides_report"] == "Premier Cho Jung-tai (卓榮泰) said no. Later Cho Jung-tai repeated it.", out["what_all_sides_report"])
check("第二個欄位的另一個人也補", out["source_trail"] == "TPP chairman Huang Kuo-chang (黃國昌) replied.", out["source_trail"])
check("標題不加中文", not ee.CJK_RE.search(out["headline"]), out["headline"])
check("補了哪些記進紀錄", sorted(added) == ["Cho Jung-tai 補上 (卓榮泰)", "Huang Kuo-chang 補上 (黃國昌)"], str(added))
out2 = ee.clean(d, None, gl)
out2.pop("_zh_added")
check("沒給中文報告（舊的呼叫方式）→ 對照表人物不補，行為和 v5.3 一樣", "卓榮泰" not in body(out2))

d3 = copy.deepcopy(d); d3["what_all_sides_report"] = "Premier Cho Jung-tai's cabinet met. Cho Jung-tai said no."
out3 = ee.clean(d3, None, gl, e); out3.pop("_zh_added")
check("先補在不是所有格的地方", out3["what_all_sides_report"] == "Premier Cho Jung-tai's cabinet met. Cho Jung-tai (卓榮泰) said no.",
      out3["what_all_sides_report"])
d3["what_all_sides_report"] = "Premier Cho Jung-tai's cabinet met."
out3 = ee.clean(d3, None, gl, e); out3.pop("_zh_added")
check("只有所有格時補在所有格前面", out3["what_all_sides_report"] == "Premier Cho Jung-tai (卓榮泰)'s cabinet met.", out3["what_all_sides_report"])

e4 = {"report": "黃仁勳訪台", "sources": []}
d4 = copy.deepcopy(d); d4["what_all_sides_report"] = "Nvidia CEO Huang Jen-hsun visited Taiwan."; d4["source_trail"] = ""
out4 = ee.clean(d4, None, gl, e4); out4.pop("_zh_added")
check("名字的一部分不補（Huang Jen 不可以配到 Huang Jen-hsun）", out4["what_all_sides_report"] == "Nvidia CEO Huang Jen-hsun visited Taiwan.",
      out4["what_all_sides_report"])

print("\n=== 二、快照 7 期：補中文名 ===")
for i in sorted(en):
    if i not in zh:
        continue
    d = strip_zh(as_ai_output(en[i]))
    ee.autofix_listed(d, gl); ee.autofix(d, ee.entry_people(zh[i], gl), people)
    out = ee.clean(d, None, gl, zh[i]); added = out.pop("_zh_added")
    b = body(out)
    pres = [p for p in ee.glossary_people_pairs(zh[i], gl) if p["en"] in b]
    missing = [p["en"] for p in pres if f'{p["en"]} ({p["zh"]})' not in b]
    twice = [p["en"] for p in pres if b.count(f'({p["zh"]})') > 1]
    check(f"{i}：英文提到的對照表人物都補了中文名（{len(pres)} 人）、各只補一次、標題沒有中文",
          not missing and not twice and not ee.CJK_RE.search(out["headline"]), f"沒補：{missing}；重複：{twice}")

print("\n=== 三、拼法只提醒、不退回 ===")
base = as_ai_output(en["20261212_0745"])
d = copy.deepcopy(base); d["what_all_sides_report"] += " KMT councillor Chen Shih-hsiung spoke."
d["names_not_in_glossary"] = d["names_not_in_glossary"] + [{"zh": "陳世軒", "en": "Chen Shih-hsiung", "type": "person", "origin": "Taiwan"}]
check("12/12 午報 陳世軒 拼成 Chen Shih-hsiung（軒＝hsuan）：程式不退回", not any("Chen Shih-hsiung" in p for p in ee.validate(d, [], people)))
d = copy.deepcopy(base); d["what_all_sides_report"] += " Legislator Qin Huizhu spoke."
d["names_not_in_glossary"] = [{"zh": "秦慧珠", "en": "Qin Huizhu", "type": "person", "origin": "Taiwan"}]
check("台灣人用中國大陸拼音：不退回", not any("拼音" in p for p in ee.validate(d, [], people)))
w = ee.name_warnings(d, people, gl)
check("台灣人用中國大陸拼音：列在人名提醒", any("Qin Huizhu" in x for x in w), str(w))
e5 = {"report": "國民黨市議員秦慧珠表示", "sources": []}
out = ee.clean(d, None, gl, e5); out.pop("_zh_added")
check("拼法不對的人名後面一樣補中文名，讀者看得出是誰", "Qin Huizhu (秦慧珠)" in out["what_all_sides_report"])

print("\n=== 四、對錯人仍退回 ===")
e6 = zh["20261211_1845"]
d = as_ai_output(en["20261211_1845"])
d["names_not_in_glossary"] = [n for n in d["names_not_in_glossary"] if n.get("zh") != "許宇甄"]
check("沒列、直接寫 Hsu Yu-jen（對照表上是許毓仁，中文沒有）→ 退回",
      any("許毓仁" in p for p in ee.homonym_problems(d, e6, gl)), str(ee.homonym_problems(d, e6, gl)))
d = as_ai_output(en["20261211_1845"])
for n in d["names_not_in_glossary"]:
    if n.get("zh") == "許宇甄":
        n["zh"] = "許宇真"
check("列的中文名不在中文報告裡、英文名又是對照表上別人的 → 退回",
      any("許宇真" in p for p in ee.homonym_problems(d, e6, gl)), str(ee.homonym_problems(d, e6, gl)))
d = strip_zh(as_ai_output(en["20261211_1845"]))
d["names_not_in_glossary"] = [{"zh": "許宇甄", "en": "Hsu Yu-jen", "type": "person", "origin": "Taiwan"}]
gl2 = copy.deepcopy(gl); gl2["people"] = [p for p in gl2["people"] if p["zh"] != "許宇甄"]
check("列的中文名在中文報告裡、只是英文名和別人一樣 → 不退回",
      not ee.homonym_problems(d, e6, gl2), str(ee.homonym_problems(d, e6, gl2)))
w = ee.name_warnings(d, ee.allowed_people(gl2), gl2)
check("…但列在人名提醒", any("Hsu Yu-jen" in x and "許毓仁" in x for x in w), str(w))
out = ee.clean(d, None, gl2, e6); out.pop("_zh_added")
check("…而且補上這個人自己的中文名", "Hsu Yu-jen (許宇甄)" in body(out), body(out)[:200])
d = copy.deepcopy(base); d["names_not_in_glossary"] = [{"zh": "王小明", "en": "Wang Hsiao-ming", "type": "person", "origin": "Taiwan"}]
d["what_all_sides_report"] += " Wang Hsiao-ming spoke."
out = ee.clean(d, None, gl, {"report": "沒有這個人", "sources": []}); out.pop("_zh_added")
check("列的中文名不在中文報告裡 → 不補（不把可能寫錯的中文名放上去）", "王小明" not in body(out))
d = copy.deepcopy(base); d["what_all_sides_report"] += " The Japanese scholar Ogasawara Yoshiyuki spoke."
d["names_not_in_glossary"] = [{"zh": "小笠原欣幸", "en": "Ogasawara Yoshiyuki", "type": "person", "origin": "other"}]
check("日本人名自己拼（中文沒寫英文拼法）→ 仍退回",
      ee.foreign_name_problems(d, {"report": "日本學者小笠原欣幸表示", "sources": []}, gl) != [])

print("\n=== 五、提示詞 ===")
p = ee.build_prompt(zh["20261212_0745"], gl, ee.Outlets(json.load(open(os.path.join(tmp, "media_spectrum.json"), encoding="utf-8")), gl),
                    ee.basis_of(zh["20261212_0745"]), {"score": None, "parts": []}, False)
check("產生提示詞說明程式會幫每個人補中文名", "including glossary names" in p)
r = ee.build_review_prompt(zh["20261212_0745"], as_ai_output(en["20261212_0745"]))
check("AI 對照檢查：中文人名的拼法不報", "romanisation or spelling of Chinese names" in r)
check("AI 對照檢查：仍要報「對錯人」", "clearly refers to a different person" in r)

print(f"\n=== {sum(results)}/{len(results)} 通過 ===")
shutil.rmtree(tmp, ignore_errors=True)
sys.exit(0 if all(results) else 1)
