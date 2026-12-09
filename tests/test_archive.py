# -*- coding: utf-8 -*-
"""報告永久封存（archive/）測試（《程式維護交接單20261210v3》第二節）。
用法：python tests/run_tests.py；或 python tests/test_archive.py <程式資料夾> <資料資料夾>"""
import copy
import json
import os
import shutil
import sys
import tempfile

SRC, DATA = sys.argv[1], sys.argv[2]
os.environ.pop("GEMINI_API_KEY", None)
os.environ.pop("GITHUB_STEP_SUMMARY", None)
sys.path.insert(0, SRC)
import fetch_and_analyze as fx  # noqa: E402

results = []


def check(name, cond, detail=""):
    results.append(bool(cond))
    print(("✅" if cond else "❌"), name, detail)


history = json.load(open(os.path.join(DATA, "news_history.json"), encoding="utf-8"))

print("=== 一、write_archive ===")
tmp = tempfile.mkdtemp()
try:
    arc = os.path.join(tmp, "archive")
    added, updated = fx.write_archive(history, arc)
    check("第一次：30 期都新增", (added, updated) == (30, 0), f"{added} {updated}")
    index = json.load(open(os.path.join(arc, "index.json"), encoding="utf-8"))
    check("目錄 30 筆、新到舊", len(index) == 30 and [r["id"] for r in index] == sorted([e["id"] for e in history], reverse=True))
    e0 = history[0]
    path0 = os.path.join(arc, e0["id"][:6], f"{e0['id']}.json")
    check("封存檔放在 archive/YYYYMM/<id>.json，內容和原本一樣", json.load(open(path0, encoding="utf-8")) == e0)
    check("目錄每筆有 id、日期、時段、議題、摘要、篇數",
          all(set(r) == {"id", "date_str", "period", "topic", "summary", "article_count"} for r in index)
          and all(r["summary"] for r in index), json.dumps(index[0], ensure_ascii=False)[:200])
    check("再跑一次：沒有任何檔案改變", fx.write_archive(history, arc) == (0, 0))

    h2 = copy.deepcopy(history)
    h2[3]["report"] += "\n（修正）"
    check("有一期內容改了：只更新那一期", fx.write_archive(h2, arc) == (0, 1))

    new = copy.deepcopy(history[0]); new["id"] = "20261210_0745"; new["topic"] = "測試新議題"
    shorter = [new] + h2[:29]  # 最舊的一期被擠出 30 期
    check("新的一期加入、最舊一期被擠出 30 期：新增 1", fx.write_archive(shorter, arc) == (1, 0))
    index = json.load(open(os.path.join(arc, "index.json"), encoding="utf-8"))
    ids = [r["id"] for r in index]
    check("被擠出 30 期的舊期數仍留在目錄和封存檔", len(index) == 31 and history[-1]["id"] in ids
          and os.path.exists(os.path.join(arc, history[-1]["id"][:6], f"{history[-1]['id']}.json")))
    check("目錄第一筆是最新一期", ids[0] == "20261210_0745")

    bad = copy.deepcopy(history[0]); bad["id"] = "../../oops"
    check("id 格式不對的不寫（避免寫到別的路徑）", fx.write_archive([bad], arc) == (0, 0)
          and not os.path.exists(os.path.join(tmp, "oops.json")))
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("\n=== 二、事實摘要（三種格式） ===")
check("新格式【多方對照事實摘要】", fx.report_summary("**【多方對照事實摘要】**：國民黨與民進黨今天同步公布。") == "國民黨與民進黨今天同步公布。")
check("11 月舊格式【中立客觀事實摘要】（內容在下一行）",
      fx.report_summary("**【中立客觀事實摘要】**：\n國民黨團提案普發2萬元。\n\n### 1.") == "國民黨團提案普發2萬元。")
check("更舊：🎯 標題下第一段", fx.report_summary("### 🎯 本時段焦點政治議題：立委補選\n國民黨面臨8席立委補選。\n\n**【議題主導陣營】**：…")
      == "國民黨面臨8席立委補選。")
check("摘要最多 160 字、去掉粗體記號", len(fx.report_summary("【多方對照事實摘要】：**" + "字" * 300)) == 160)

print("\n=== 三、repo 裡的 archive/（12/10 從 git 歷史補齊） ===")
repo_index_path = os.path.join(SRC, "archive", "index.json")
if os.path.exists(repo_index_path):
    rindex = json.load(open(repo_index_path, encoding="utf-8"))
    rids = {r["id"] for r in rindex}
    check("快照 30 期都在封存目錄裡", all(e["id"] in rids for e in history), f"共 {len(rindex)} 期")
    missing = [r["id"] for r in rindex if not os.path.exists(os.path.join(SRC, "archive", r["id"][:6], f"{r['id']}.json"))]
    check("目錄裡每一期都有封存檔", not missing, str(missing[:5]))
    check("目錄每一期都有摘要（官網 meta description 用）", all(r["summary"] for r in rindex))
    check("最早一期是 2026-11-17（git 歷史第一版）", min(rids) == "20261117_1626", min(rids))
else:
    check("repo 有 archive/index.json", False)

print("\n=== 四、儀表板連到單期網頁 ===")
app = open(os.path.join(SRC, "app.py"), encoding="utf-8").read()
check("app.py 每期標題下有 /r/<id> 連結，整頁開啟", 'https://unblindnews.com/r/' in app and 'target="_top"' in app)
wf = open(os.path.join(SRC, ".github", "workflows", "auto_news.yml"), encoding="utf-8").read()
check("auto_news 會把 archive/ 一起 commit", "git add archive" in wf)

print(f"\n=== 結果：{sum(results)}/{len(results)} 通過 ===")
sys.exit(0 if all(results) else 1)
