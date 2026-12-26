# -*- coding: utf-8 -*-
"""出處檢查（grounding.py）的離線測試：不連網路、不呼叫 AI。
用法：python tests/run_tests.py；或 python tests/test_grounding.py <程式資料夾> <資料資料夾>"""
import json
import os
import sys

SRC, DATA = sys.argv[1], sys.argv[2]
sys.path.insert(0, SRC)
import grounding as g  # noqa: E402

results = []


def check(name, cond, detail=""):
    results.append(bool(cond))
    print(("✅" if cond else "❌"), name, "" if cond else detail)


def kinds(rep, arts=(), exs=()):
    return [(i["kind"], i["quote"]) for i in g.check_grounding(rep, list(arts), list(exs))["issues"]]


ARTS = [{"source": "自由時報", "title": "國民黨發不出薪水 每月開銷約3,000萬元", "snippet": ""},
        {"source": "中央社", "title": "全民防衛動員署副署長吳來益說明教召新制", "snippet": "12.50%的人受影響"}]
PAGES = [{"source": "自由時報", "title": "國民黨發不出薪水", "excerpt": "每月開銷約3000萬元", "kind": "page"},
         {"source": "聯合報", "title": "律師費", "excerpt": "前朝留下2700萬律師費", "kind": "page"}]

# 數字
check("找不到的數字會記錄", ("number", "8888萬") in kinds("月開銷8888萬。", ARTS))
check("千分位和小數尾端的 0 視為同一個數字", kinds("月開銷3000萬元，12.5%受影響。", ARTS) == [])
check("評分的（20/25分）和時間軸不算新聞數字",
      kinds("- **具名來源（20/25分）**：說明\n- **🕒 傳播時間軸還原**：共99人", ARTS) == [])
check("一位數不查", kinds("共5人出席。", ARTS) == [])
# 出處
check("數字只在別家內文：記成出處可疑（12/16 早報「2700萬」）",
      any(k == "cite" and "2700萬" in q for k, q in kinds("月開銷高達2700萬（見自由時報報導）。", ARTS, PAGES)))
check("被引媒體的內文有這個數字：不報", kinds("月開銷3000萬（見自由時報報導）。", ARTS, PAGES) == [])
check("被引媒體沒抓到內文：不猜", kinds("律師費2700萬（見中央社報導）。", ARTS, PAGES) == [])
check("媒體不在來源清單會記錄", ("cite", "見鏡週刊報導") in kinds("有人爆料（見鏡週刊報導）。", ARTS))
check("「見各家皆如實報導」這類句子不當成媒體", kinds("未見明顯標題黨扭曲，各家皆如實報導。", ARTS) == [])
# 職稱
check("職稱和資料不同會記錄（12/16 午報吳來益）", ("title", "副總長吳來益") in kinds("動員署副總長吳來益表示。", ARTS))
check("職稱相同不報", kinds("動員署副署長吳來益表示。", ARTS) == [])
check("資料沒寫職稱不猜", kinds("立委王小明表示。", [{"source": "中央社", "title": "王小明：會再討論"}]) == [])
check("前立委不報", kinds("前立委吳來益表示。", ARTS) == [])
check("職稱後面不是人名不報", kinds("副議長選舉未定。", [{"source": "中央社", "title": "議長選舉未定"}]) == [])
check("「日前」不當成卸任", ("title", "副總長吳來益") in kinds("日前副總長吳來益表示。", ARTS))
check("正副寫錯抓得到：副主任委員／主任委員",
      ("title", "主任委員梁文傑") in kinds("陸委會主任委員梁文傑說。", [{"source": "中央社", "title": "陸委會副主任委員梁文傑受訪"}]))
check("副主任委員＝副主委", kinds("陸委會副主任委員梁文傑說。", [{"source": "中央社", "title": "副主委梁文傑受訪"}]) == [])
check("行政院長和立法院長不是同一個職稱",
      ("title", "行政院長韓國瑜") in kinds("行政院長韓國瑜說。", [{"source": "中央社", "title": "立法院長韓國瑜受訪"}]))
check("資料只寫「前立委」：不拿來比對", kinds("主席黃國昌說。", [{"source": "中央社", "title": "前立委黃國昌受訪"}]) == [])
check("「議長藍白合」不當成人名", kinds("副議長藍白合破局。", [{"source": "中央社", "title": "議長藍白合談判"}]) == [])
# 數字寫法
check("1億2000萬＝1.2億；三千萬＝3000萬；全形數字",
      kinds("共1.2億元、3000萬元、45%。", [{"source": "中央社", "title": "1億2000萬元 三千萬元 ４５％"}]) == [])
# 出處
check("同一家的另一篇標題有這個數字：不報",
      kinds("律師費2700萬（見自由時報報導）。", ARTS + [{"source": "自由時報", "title": "2700萬律師費"}], PAGES) == [])
check("引用兩家、有一家沒抓到內文：不猜",
      kinds("律師費2700萬（見自由時報、中央社報導）。", ARTS,
            PAGES + [{"source": "自由時報電子報", "title": "x", "excerpt": "y", "kind": "page"}]) == [])
check("數字問題很多時，職稱問題還留在清單",
      ("title", "副總長吳來益") in kinds("".join(f"{n}萬、" for n in range(50, 70)) + "副總長吳來益說。", ARTS))
import fetch_and_analyze as fa  # noqa: E402
check("主流程的媒體比對：中央社不等於中央廣播電臺，UDN 不分大小寫",
      not fa.same_outlet("中央社", "中央廣播電臺") and fa.same_outlet("UDN", "udn"))
check("媒體別名：用主流程的比對不誤報",
      g.check_grounding("有人說（見ETtoday新聞網報導）。", [{"source": "ETtoday新聞雲", "title": "x"}], [], fa.same_outlet)["issues"] == [])
check("聯合報＝聯合新聞網＝UDN",
      kinds("有人說（見聯合報報導）。", [{"source": "聯合新聞網", "title": "x"}]) == []
      and kinds("有人說（見UDN報導）。", [{"source": "聯合新聞網", "title": "x"}]) == [])
two = [{"source": "自由時報", "title": "a", "excerpt": "月開銷3000萬元", "kind": "page"},
       {"source": "聯合報", "title": "b", "excerpt": "2700萬律師費", "kind": "page"}]
check("出處寫在句號後面：配到正確的句子",
      kinds("月開銷3000萬。（見自由時報報導）律師費2700萬。（見聯合報報導）", [], two) == []
      and any(k == "cite" for k, _ in kinds("律師費2700萬。（見自由時報報導）", [], two)))
check("「報導者」是媒體名，不會切掉",
      kinds("共2700萬（見自由時報、報導者報導）。", [], two + [{"source": "報導者", "title": "c", "excerpt": "2700萬", "kind": "page"}]) == [])
check("一個括號寫兩次報導：兩家都查",
      ("cite", "見鏡週刊報導") in kinds("有人說（見自由時報報導、鏡週刊報導）。", [], two))
check("前台北市長不拿來比對", kinds("部長柯文哲說。", [{"source": "中央社", "title": "前台北市長柯文哲受訪"}]) == [])
check("兼職常見的職稱不比對", kinds("發言人吳來益說，議長吳來益說。", [{"source": "中央社", "title": "議員吳來益受訪"}]) == [])
check("「市長連任成功」不當成人名", kinds("市長連任成功。", [{"source": "中央社", "title": "議長連任成功"}]) == [])
check("有空格、多、成的寫法都認得",
      kinds("共3000萬元、2700萬元、60%、45%。",
            [{"source": "中央社", "title": "3,000 萬元 2700多萬元 6成民眾 四成五"}]) == [])
check("中文逗號不會把兩個數字黏起來",
      kinds("去年的2026，120人未投票。", [{"source": "中央社", "title": "120人未投票"}]) == [])
check("「300億 2026年」不會黏成一個數字；「1 億 2000 萬」會合併",
      kinds("砍300億元、1.2億元。", [{"source": "中央社", "title": "預算砍300億 2026年上路 1 億 2000 萬"}]) == [])
check("副部長寫成部長會記錄",
      ("title", "部長徐斯儉") in kinds("國防部長徐斯儉說。", [{"source": "中央社", "title": "國防部副部長徐斯儉受訪"}]))
check("4.35兆＝4兆3500億（沒有浮點誤差）", kinds("共4.35兆元。", [{"source": "中央社", "title": "4兆3500億元"}]) == [])
check("準台中市長、代理花蓮縣長不拿來比對",
      kinds("準台中市長江啟臣說，代理花蓮縣長顏新章說。",
            [{"source": "中央社", "title": "立法院副院長江啟臣 副縣長顏新章"}]) == [])
check("3萬5＝3.5萬", kinds("月薪3.5萬元、35000元。", [{"source": "中央社", "title": "月薪3萬5"}]) == [])
check("前原民會副主任委員：資料端不當成現任",
      kinds("縣長陳某某說。", [{"source": "中央社", "title": "前原民會副主任委員陳某某"}]) == [])
SHORT = [{"source": s, "title": "x"} for s in ("聯合新聞網", "中時新聞網", "民視新聞網", "中央廣播電臺")]
check("媒體簡稱認得，中央社仍不等於中央廣播電臺",
      kinds("有人說（見聯合、中時、民視報導）。", SHORT) == [] and ("cite", "見中央社報導") in kinds("有人說（見中央社報導）。", SHORT))
check("顧立雄認得",
      ("title", "副部長顧立雄") in kinds("副部長顧立雄說。", [{"source": "中央社", "title": "國防部長顧立雄受訪"}]))
check("錯誤訊息是空字串也不會中斷", "未完成" in g.summary_line({"error": ""}))
check("十人＝10人、一一三席＝113席、一二五〇億＝1250億、一百零五人＝105人",
      kinds("共10人、113席、1250億元、105人。", [{"source": "中央社", "title": "十人 一一三席 一二五〇億 一百零五人"}]) == [])
# 快照與格式
hist = json.load(open(os.path.join(DATA, "news_history.json"), encoding="utf-8"))
runs = [g.check_grounding(e["report"], e["sources"], [], fa.same_outlet) for e in hist]
check("快照 30 期都能跑，欄位齊全", all({"mode", "numbers", "cites", "counts", "issues"} <= set(r) for r in runs))
check("只記錄模式", all(r["mode"] == "record" for r in runs))
check("快照：職稱、出處誤報很少（30 期合計 3 個以下）", sum(r["counts"]["title"] + r["counts"]["cite"] for r in runs) <= 3,
      str([r["issues"] for r in runs if r["counts"]["title"] + r["counts"]["cite"]]))
check("空報告、沒有來源不會出錯", g.check_grounding("", [], [])["issues"] == [])
check("Summary 行：正常和失敗都寫得出來", "出處檢查" in g.summary_line(runs[0]) and "未完成" in g.summary_line({"error": "x"}))
src = open(os.path.join(SRC, "fetch_and_analyze.py"), encoding="utf-8").read()
check("主流程有接上，而且出錯不擋報告", "grounding.check_grounding(report_md" in src and '"grounding": grounding_info' in src)

print(f"=== test_grounding：{sum(results)}/{len(results)} 通過")
sys.exit(0 if all(results) else 1)
