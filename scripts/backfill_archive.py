# -*- coding: utf-8 -*-
"""一次性補檔：從 git 歷史裡每一版 news_history.json，找回所有出現過的期數，寫進 archive/。

用法（repo 根目錄、完整 git 歷史）：python scripts/backfill_archive.py [到哪個 commit，預設 HEAD]
- 同一期出現在很多版本裡時，用最新那一版（後來的清理、手動修正都在裡面）。
- 報告文字再用目前的 sanitize_report 清一次（欄位名稱修正等），和每次正式執行清理舊紀錄的方式相同。
- 之後每期由 fetch_and_analyze.py 的 write_archive 自動寫入，不需要再跑這支。
2026-12-10 第一次執行（《程式維護交接單20261210v3》第二節）。
"""
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.pop("GEMINI_API_KEY", None)
import fetch_and_analyze as fx  # noqa: E402


def git(*args):
    return subprocess.run(["git", "-C", ROOT, *args], capture_output=True, check=True).stdout


def main():
    upto = sys.argv[1] if len(sys.argv) > 1 else "HEAD"
    commits = git("log", "--format=%H", upto, "--", fx.DATA_FILE).decode().split()
    found, skipped = {}, 0
    for c in commits:  # 新到舊：第一次看到的就是最新版
        try:
            data = json.loads(git("show", f"{c}:{fx.DATA_FILE}"))
        except (subprocess.CalledProcessError, json.JSONDecodeError):
            skipped += 1
            continue
        for e in data if isinstance(data, list) else []:
            eid = str(e.get("id", "")) if isinstance(e, dict) else ""
            if re.fullmatch(r"\d{8}_\d{4}", eid) and eid not in found and isinstance(e.get("report"), str):
                e["report"] = fx.sanitize_report(e["report"])
                found[eid] = e
    entries = sorted(found.values(), key=lambda e: e["id"], reverse=True)
    added, updated = fx.write_archive(entries, os.path.join(ROOT, fx.ARCHIVE_DIR))
    print(f"讀了 {len(commits)} 個版本（{skipped} 個讀不到）；共 {len(entries)} 期；新增 {added}、更新 {updated}")
    print(f"最早 {entries[-1]['id']}，最新 {entries[0]['id']}")


if __name__ == "__main__":
    main()
