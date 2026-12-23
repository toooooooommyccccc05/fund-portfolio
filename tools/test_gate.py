"""資料閘門測試：用 data/ 最新的 Excel 做出幾種壞資料，確認都不會蓋掉上一版。每次更新前自動執行。"""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import build_site  # noqa: E402
import collect  # noqa: E402


def main():
    runs = json.loads((ROOT / "data" / "runs.json").read_text("utf-8"))
    src = next(r for r in runs if r.get("classes", collect.DEFAULT_CLASSES) == collect.DEFAULT_CLASSES)
    base = pd.read_excel(ROOT / "data" / src["xlsx"], sheet_name=["funds", "exposures", "top10"], dtype={"基金ID": str})
    ids = list(base["funds"]["基金ID"])

    def attempt(change, classes=collect.DEFAULT_CLASSES, accept="", runs_edit=None):
        """回傳 (是否採用新資料, health, 網頁資料)。"""
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "out").mkdir()
            (d / "data").mkdir()
            shutil.copy2(ROOT / "data" / src["xlsx"], d / "data" / src["xlsx"])
            (d / "data" / "runs.json").write_text(json.dumps([{**src, **(runs_edit or {})}]), "utf-8")
            x = {k: v.copy() for k, v in base.items()}
            if change:
                change(x)
                with pd.ExcelWriter(d / "out" / "blackrock_hk_20991231.xlsx") as w:
                    for k, v in x.items():
                        v.to_excel(w, sheet_name=k, index=False)
            os.environ.update(CLASSES=classes, ACCEPT=accept)
            with contextlib.redirect_stdout(io.StringIO()):  # 測試用的警告不要出現在執行紀錄
                assert collect.main(d / "out", d / "data") == 0
                assert build_site.main(d / "data", d / "docs") == 0
            now = json.loads((d / "data" / "runs.json").read_text("utf-8"))
            page = (d / "docs" / "index.html").read_text("utf-8")
            data = json.loads(page.split("const DATA = ", 1)[1].split(";\n", 1)[0])
            return now[0]["xlsx"].endswith("20991231.xlsx"), json.loads((d / "data" / "health.json").read_text("utf-8")), data

    def blank(sheet, col, only=None):
        def f(x):
            df = x[sheet]
            df.loc[df["基金ID"].isin(only) if only else df.index, col] = None
        return f

    def drop(sheet, only=None):
        def f(x):
            x[sheet] = x[sheet][~x[sheet]["基金ID"].isin(only or ids)]
        return f

    used, health, data = attempt(lambda x: None)
    assert used and not health["problems"] and len(data["funds"]) == len(ids), "正常資料應採用"
    for name, change in {"沒有產出": None, "配置全空": drop("exposures"), "參考指標全空": blank("exposures", ["參考指標(%)", "差異(百分點)"]),
                         "持股全空": drop("top10"), "少 20% 基金": drop("funds", ids[:len(ids) // 5]), "三成基金沒有持股": drop("top10", ids[:len(ids) // 3]),
                         "日期倒退": lambda x: x["exposures"].__setitem__("資料日期", "2020-01-01")}.items():
        used, health, data = attempt(change)
        assert not used and health["problems"] and data["status"]["problem"] and len(data["funds"]) == len(ids), name + "應沿用上一版"
    assert attempt(drop("funds", ids[:len(ids) // 5]), accept="true")[0], "人工放行後應採用"
    assert not attempt(drop("exposures"), accept="true")[0], "完全空白的資料不可放行"
    assert attempt(lambda x: None, runs_edit={"classes": "all", "funds_ok": 350})[0], "抓過其他範圍後，預設範圍仍應能更新"

    slow = [{"date": d, "funds_ok": n} for d, n in (("2026-12-21", 46), ("2026-12-14", 48), ("2026-12-07", 50), ("2026-06-01", 90))]
    assert collect.recent_peak(slow, "2026-12-28") == 50, "應取 90 天內的最高檔數"
    slow[0]["accepted"] = True
    assert collect.recent_peak(slow, "2026-12-28") == 46, "放行後應重新起算"
    few = {"ok": set(ids[:44]), "failed": [], "names": {}, "date": "", "usual": "", **{k: {i: 1 for i in ids[:44]} for k in ("配置", "參考指標", "前十大持股", "配置種類")}}
    prev = {**few, "ok": set(ids[:46])}
    assert not collect.compare(few, prev, 46)[1] and "逐漸減少" in collect.compare(few, prev, 50)[1][0], "慢慢變少應擋下"

    has = [i for i in ids if (base["top10"]["基金ID"] == i).any()][:2]
    used, health, data = attempt(lambda x: (drop("top10", has)(x), drop("exposures", has)(x)))
    got = [f for f in data["funds"] if f["id"] in has]
    assert used and health["notes"] and all(f["old"] and f["blocks"] and f["top"]["rows"] for f in got), "個別基金變空白應用上一版補"
    print("資料閘門測試通過")


if __name__ == "__main__":
    main()
