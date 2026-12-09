# -*- coding: utf-8 -*-
"""一次跑完所有離線測試。自動合併流程（claude_automerge.yml）也是跑這支。

用法：python tests/run_tests.py

做的事：
1. 所有 .py 語法檢查（py_compile）。
2. 根目錄的 JSON 設定檔能不能讀（media_spectrum.json、glossary_en.json）。
3. 準備測試資料：tests/data 的快照 + 根目錄目前的 media_spectrum.json，
   放進暫存資料夾，檔名改成程式要的 news_history.json、news_history_en.json。
4. 依序執行 tests/test_*.py，任何一支失敗就回傳 1。

不呼叫 Gemini、不連網路、不改根目錄的任何檔案。
"""
import glob
import json
import os
import py_compile
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "tests", "data")

# 測試資料快照：換新快照時，改這兩個檔名就好
SNAPSHOT_ZH = "news_history_20261209.json"
SNAPSHOT_EN = "news_history_en_20261209.json"


def main():
    failed = []

    # 1. 語法檢查
    py_files = [p for p in glob.glob(os.path.join(ROOT, "**", "*.py"), recursive=True)
                if os.sep + ".git" + os.sep not in p]
    for p in py_files:
        try:
            py_compile.compile(p, doraise=True)
        except py_compile.PyCompileError as e:
            failed.append(f"語法錯誤：{os.path.relpath(p, ROOT)}：{e.msg}")
    print(f"語法檢查：{len(py_files)} 個 .py")

    # 2. JSON 設定檔
    for name in ("media_spectrum.json", "glossary_en.json"):
        try:
            with open(os.path.join(ROOT, name), encoding="utf-8") as f:
                json.load(f)
        except Exception as e:  # noqa: BLE001
            failed.append(f"JSON 讀不了：{name}：{e}")
    print("JSON 設定檔：media_spectrum.json、glossary_en.json")

    # 3. 測試資料
    tmp = tempfile.mkdtemp(prefix="unblind-tests-")
    shutil.copy(os.path.join(DATA, SNAPSHOT_ZH), os.path.join(tmp, "news_history.json"))
    shutil.copy(os.path.join(DATA, SNAPSHOT_EN), os.path.join(tmp, "news_history_en.json"))
    shutil.copy(os.path.join(ROOT, "media_spectrum.json"), os.path.join(tmp, "media_spectrum.json"))

    # 4. 各測試
    env = dict(os.environ)
    env.pop("GITHUB_STEP_SUMMARY", None)
    env.pop("ENGLISH_EDITION", None)
    env.pop("ENGLISH_REVIEW", None)
    env.pop("GEMINI_API_KEY", None)
    for t in sorted(glob.glob(os.path.join(ROOT, "tests", "test_*.py"))):
        name = os.path.basename(t)
        print(f"\n########## {name}")
        r = subprocess.run([sys.executable, t, ROOT, tmp], cwd=ROOT, env=env,
                           capture_output=True, text=True, encoding="utf-8")
        lines = (r.stdout + r.stderr).splitlines()
        # 只印失敗的項目和總結，避免紀錄太長
        for line in lines:
            if line.startswith("❌") or line.startswith("===") or line.startswith("Traceback"):
                print(line)
        if r.returncode != 0:
            failed.append(f"{name} 失敗（exit {r.returncode}）")
            print("\n".join(lines[-30:]))

    shutil.rmtree(tmp, ignore_errors=True)

    print("\n==========")
    if failed:
        print("❌ 測試沒有全過：")
        for f in failed:
            print(" -", f)
        return 1
    print("✅ 全部通過")
    return 0


if __name__ == "__main__":
    sys.exit(main())
