# -*- coding: utf-8 -*-
"""備用排程遲到的測試（2026-12-22 03:58 的備用排程被當成早報，07:45 的正式觸發因此略過）。
用法：python tests/run_tests.py；或 python tests/test_backup_schedule.py <程式資料夾> <資料資料夾>

不呼叫 Gemini、不連網路：load_history、fetch_rss 換成假的，用「有沒有走到抓新聞」判斷有沒有略過。
"""
import os
import sys
from datetime import datetime

SRC = sys.argv[1]
os.environ.pop("GITHUB_STEP_SUMMARY", None)
sys.path.insert(0, SRC)
import fetch_and_analyze as fx  # noqa: E402

results = []


def check(name, cond, detail=""):
    results.append(bool(cond))
    print(("✅" if cond else "❌"), name, detail)


class Reached(Exception):
    pass


def reached(event, hm, history=()):
    """在台北時間 2026-12-22 hm、由 event 觸發時，main() 有沒有開始抓新聞。"""
    class FakeDT(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 22, *hm, tzinfo=tz)

    def fake_rss(*_a, **_k):
        raise Reached

    fx.datetime, fx.API_KEY, fx.FORCE_RUN, fx.DRY_RUN = FakeDT, "test", False, False
    fx.load_history = lambda: list(history)
    fx.fetch_rss = fake_rss
    os.environ["GITHUB_EVENT_NAME"] = event
    try:
        fx.main()
    except Reached:
        return True
    return False


check("備用排程 03:58：略過（12/22 的情況）", not reached("schedule", (3, 58)))
check("備用排程 18:13：略過，不搶在晚報前（12/20 的情況）", not reached("schedule", (18, 13)))
for hm in [(0, 0), (7, 44), (11, 0), (11, 44), (17, 0), (18, 44)]:
    check(f"備用排程 {hm[0]:02d}:{hm[1]:02d}：略過", not reached("schedule", hm))
for hm in [(7, 45), (10, 59), (11, 45), (12, 23), (16, 59), (18, 45), (18, 53), (23, 59)]:
    check(f"備用排程 {hm[0]:02d}:{hm[1]:02d}：正式觸發失敗時仍會補產", reached("schedule", hm))
for hm in [(3, 58), (7, 45), (11, 45), (18, 13), (18, 45)]:
    check(f"cron-job.org／手動 {hm[0]:02d}:{hm[1]:02d}：不受限", reached("workflow_dispatch", hm))
done = [{"date_str": "2026-12-22 07:45", "period": "早報", "topic": "測試"}]
check("同一時段已有報告：備用排程照舊略過", not reached("schedule", (8, 30), done))

print("全部通過" if all(results) else f"{results.count(False)} 項失敗")
sys.exit(0 if all(results) else 1)
