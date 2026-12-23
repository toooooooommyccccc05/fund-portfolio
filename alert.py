"""更新異常時自動開 GitHub Issue，恢復後自動關閉。由「更新基金資料」最後一步執行，不需要手動跑。

用法：python alert.py <這次工作的結果 success/failure>
- 工作失敗：Issue 附上執行紀錄連結
- 工作成功但 data/health.json 有異常或提醒：列出哪裡、發生什麼、怎麼處理
- 全部正常：關閉先前的 Issue
同一時間只有一張 Issue；內容有變才留言，不會每次更新都寄信。
"""
import json
import os
import subprocess
import sys
from pathlib import Path

TITLE = "資料更新異常，需要處理"
ROOT = Path(__file__).resolve().parent


def gh(*args, check=True):
    r = subprocess.run(["gh", *args], capture_output=True, text=True)
    if check and r.returncode:
        sys.exit(f"gh {args[0]} {args[1]} 失敗：{r.stderr.strip()}")
    return r.stdout.strip()


def body(status, health, run_url):
    """回傳 Issue 內容；一切正常時回傳空字串。"""
    problems, notes = health.get("problems", []), health.get("notes", [])
    lines = []
    if status != "success":
        lines += ["## 這次更新沒有完成", "", "網站維持上一版，沒有被改動。",
                  f"請看[執行紀錄]({run_url})裡第一個紅色 ✗ 的步驟，再對照 README 的「交接急救手冊」。", ""]
    else:
        for title, items in (("異常（網頁沿用上一版資料）", problems), ("提醒（不影響其他資料）", notes)):
            if items:
                lines += [f"## {title}", ""] + [f"- **{x['name']}**：{x['why']}\n  - 處理：{x['fix']}" for x in items] + [""]
    return "\n".join(lines) + "\n恢復正常後，這張 Issue 會自動關閉。" if lines else ""


def main():
    status = sys.argv[1]
    repo = os.environ["GITHUB_REPOSITORY"]
    run_url = f"{os.environ.get('GITHUB_SERVER_URL', 'https://github.com')}/{repo}/actions/runs/{os.environ['GITHUB_RUN_ID']}"
    path = ROOT / "data" / "health.json"
    text = body(status, json.loads(path.read_text("utf-8")) if path.exists() else {}, run_url)
    found = [x for x in json.loads(gh("issue", "list", "-R", repo, "--state", "open", "--limit", "100", "--json", "number,title,body")) if x["title"] == TITLE]
    if not text:
        for x in found:
            gh("issue", "close", str(x["number"]), "-R", repo, "--comment", f"已恢復正常（[這次更新]({run_url})）。")
        print(f"資料正常{'，已關閉 Issue' if found else ''}")
    elif not found:
        url = gh("issue", "create", "-R", repo, "--title", TITLE, "--body", text)
        gh("issue", "edit", url, "--add-assignee", repo.split("/")[0], check=False)  # 指派給擁有者會寄信；組織帳號不能指派，略過
        print(f"::warning::已開 Issue：{url}")
    else:
        n, strip = str(found[0]["number"]), lambda s: s.replace("\r", "").split("actions/runs/")[0].strip()
        if strip(found[0]["body"]) != strip(text):
            gh("issue", "edit", n, "-R", repo, "--body", text)
            gh("issue", "comment", n, "-R", repo, "--body", f"狀況有變，內容已更新（[這次更新]({run_url})）。")
        print(f"::warning::Issue #{n} 仍未解決")


if __name__ == "__main__":
    main()
