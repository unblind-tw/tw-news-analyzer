# -*- coding: utf-8 -*-
"""英文版 v5.5 測試：人物職務（S11 試跑 12/15 早報把柯文哲寫成 TPP chair，A 類）。
- CURRENT ROLES：本期出現的人照 roles_zh.json 寫現任職稱；卸任者寫 former
- role_problems_en：「現任職稱＋別人名字」退回；現任者、前面有 former／founding 的不算
- 職位過了 review_by 就不檢查
- 提示詞、AI 對照檢查都有 CURRENT ROLES；validate 會擋 12/15 早報那句
用法：python tests/run_tests.py（會自動準備資料）；或 python tests/test_v55.py <程式與對照表資料夾> <資料資料夾>"""
import os, sys, json, shutil, tempfile, copy

SRC = sys.argv[1]; DATA = sys.argv[2]
tmp = tempfile.mkdtemp()
for f in ("english_edition.py", "glossary_en.json", "roles_zh.json"):
    shutil.copy(os.path.join(SRC, f), tmp)
shutil.copy(os.path.join(DATA, "media_spectrum.json"), tmp)
os.environ["GEMINI_API_KEY"] = "dummy"
os.environ.pop("GITHUB_STEP_SUMMARY", None)
sys.path.insert(0, tmp)
import english_edition as ee

results = []
def check(name, cond, detail=""):
    results.append(bool(cond)); print(("✅" if cond else "❌"), name, detail)

gl = json.load(open(os.path.join(tmp, "glossary_en.json"), encoding="utf-8"))
roles = ee.load_roles()
TODAY = "2026-12-15"

check("讀得到 roles_zh.json", len(roles.get("positions", [])) >= 8 and roles.get("former"))
check("每個職位都有英文職稱", all(p["position"] in ee.ROLE_EN for p in roles["positions"]), [p["position"] for p in roles["positions"] if p["position"] not in ee.ROLE_EN])
check("每個卸任者都有英文寫法", all(f["name"] in ee.FORMER_EN for f in roles["former"]))
check("現任者都在英文對照表", all(p["holder"] in ee.glossary_people_by_zh(gl) for p in roles["positions"]))

entry = {"report": "民眾黨前主席柯文哲表示盧秀燕是適當人選，建議找民眾黨主席黃國昌商量；行政院長卓榮泰回應。", "sources": []}
ctx = ee.roles_context_en(entry, gl, roles, TODAY)
check("CURRENT ROLES：黃國昌＝current TPP chair", "- Huang Kuo-chang: current TPP chair" in ctx, ctx)
check("CURRENT ROLES：卓榮泰＝current Premier", "- Cho Jung-tai: current Premier" in ctx)
check("CURRENT ROLES：柯文哲＝founder and former chair、不是現任", "- Ko Wen-je: Taiwan People's Party (TPP) founder and former chair — NOT the current holder" in ctx)
check("CURRENT ROLES：本期沒出現的人不列", "Cheng Li-wun" not in ctx and "Han Kuo-yu" not in ctx)
check("CURRENT ROLES：沒人時有說明", "none of the listed" in ee.roles_context_en({"report": "無關", "sources": []}, gl, roles, TODAY))
ctx_late = ee.roles_context_en(entry, gl, roles, "2027-01-21")
check("過了 review_by（行政院長 1/20）就不寫現任", "Cho Jung-tai" not in ctx_late and "Huang Kuo-chang: current TPP chair" in ctx_late, ctx_late)

def probs(t, today=TODAY):
    return ee.role_problems_en(t, gl, roles, today)

bad = "Meanwhile, the opposition Taiwan People's Party (TPP) chair Ko Wen-je stated that Lu is a suitable candidate and suggested she consult TPP chair Huang Kuo-chang if she decides to run."
p = probs(bad)
check("12/15 早報那句：抓到 TPP chair Ko Wen-je（只抓這一個）", len(p) == 1 and "Ko Wen-je" in p[0] and "Huang Kuo-chang" in p[0], p)
for t in ["TPP founder and former chair Ko Wen-je said", "former TPP chair Ko Wen-je said", "the TPP chairman Huang Kuo-chang said",
          "Taiwan People's Party (TPP) chair Huang Kuo-chang", "Vice President Hsiao Bi-khim", "President Lai Ching-te",
          "Premier Cho Jung-tai", "KMT chair Cheng Li-wun", "Legislative Speaker Han Kuo-yu", "the Premier said Ko Wen-je", "then-Premier Lai Ching-te", "ex-KMT chair Eric Chu"]:
    check(f"不誤判：{t}", not probs(t), probs(t))
for t, who in [("KMT chairman Eric Chu said", "Eric Chu"), ("Premier Lai Ching-te said", "Lai Ching-te"),
               ("President Hsiao Bi-khim", "Hsiao Bi-khim"), ("Kuomintang (KMT) chairwoman Lu Shiow-yen", "Lu Shiow-yen")]:
    if any(x["en"] == who for x in gl["people"]):
        check(f"抓到：{t}", probs(t) and who in probs(t)[0], probs(t))
check("過了 review_by：1/21 寫 Premier Lai Ching-te 不檢查", not probs("Premier Lai Ching-te said", "2027-01-21"))
check("同一個錯只列一次", len(probs(bad + " " + bad)) == 1)

# validate 會把 role 問題放進退回清單（用 12/15 早報的英文版當 AI 輸出）
case = json.load(open(os.path.join(SRC, "tests", "data", "case_20261215_0745.json"), encoding="utf-8"))
en_items = {"20261215_0745": case["en"]}
zh_items = {"20261215_0745": case["zh"]}
if "20261215_0745" in en_items and "20261215_0745" in zh_items:
    item, zh = en_items["20261215_0745"], zh_items["20261215_0745"]
    d = {k: item[k] for k in ee.TEXT_FIELDS}
    for k in ee.TEXT_FIELDS:
        d[k] = d[k].replace(" (盧秀燕)", "").replace(" (韓國瑜)", "").replace(" (李四川)", "").replace(" (柯文哲)", "").replace(" (黃國昌)", "")
    d["framing"] = copy.deepcopy(item["framing"]); d["context_notes"] = list(item.get("context_notes", [])); d["names_not_in_glossary"] = []
    pv = [x for x in ee.validate(d, ee.number_table(zh), ee.allowed_people(gl), zh, gl) if "職稱寫錯" in x]
    check("validate：12/15 早報英文版會因為職稱退回", len(pv) == 1 and "Ko Wen-je" in pv[0], pv)
else:
    print("（資料快照沒有 20261215_0745，略過 validate 實例）")

prompt = ee.build_prompt(zh_items.get("20261215_0745") or {"report": entry["report"], "sources": [], "date_str": "", "period": "", "topic": ""},
                         gl, ee.Outlets(json.load(open(os.path.join(tmp, "media_spectrum.json"), encoding="utf-8")), gl),
                         {"note": "n"}, {"score": None}, False)
check("提示詞有 CURRENT ROLES 和第 22 條", "CURRENT ROLES (verified office holders; use these titles)" in prompt and "22. Job titles: follow CURRENT ROLES" in prompt)
check("提示詞：柯文哲寫 former", "Ko Wen-je: Taiwan People's Party (TPP) founder and former chair" in prompt or "20261215_0745" not in zh_items)
rp = ee.build_review_prompt(zh_items.get("20261215_0745") or entry, {k: "x" for k in ee.TEXT_FIELDS})
check("AI 對照檢查也有 CURRENT ROLES", "VERIFIED CURRENT ROLES" in rp)
check("對照表 v7：柯文哲有加註", any(x["zh"] == "柯文哲" and "前主席" in x.get("note", "") for x in gl["people"]) and gl["version"] == "20261215v7")

print(f"=== test_v55：{sum(results)}/{len(results)} 通過")
sys.exit(0 if all(results) else 1)
