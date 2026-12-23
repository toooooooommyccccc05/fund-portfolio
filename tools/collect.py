"""把爬蟲輸出（output/）整理進 data/，供網站下載。

用法：python tools/collect.py output data

- 複製 blackrock_<站>_YYYYMMDD.xlsx
- 把 csv_<站>_YYYYMMDD/ 打包成 blackrock_<站>_YYYYMMDD_csv.zip
- 在 data/runs.json 記一筆（日期、成功/失敗檔數）
- 只保留最近 KEEP 次，避免 repo 越來越大
- 若這次一檔都沒抓成功，或成功檔數比上次少 20% 以上，就不更新（退出碼 1），網站維持上一版
"""
from __future__ import annotations

import json
import shutil
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

KEEP = 26  # 約半年（每週一次）


def main(out_dir: Path, data_dir: Path) -> int:
    data_dir.mkdir(parents=True, exist_ok=True)
    xlsx_files = sorted(out_dir.glob("blackrock_*_*.xlsx"))
    if not xlsx_files:
        print("找不到 Excel 輸出", file=sys.stderr)
        return 1
    xlsx = xlsx_files[-1]
    stem = xlsx.stem                                   # blackrock_hk_20261218
    _, site, stamp = stem.split("_")

    funds = pd.read_excel(xlsx, sheet_name="funds")
    ok = int((funds["抓取狀態"] == "成功").sum())
    failed = int((funds["抓取狀態"] != "成功").sum())
    if ok == 0:
        print("這次一檔都沒抓成功，不更新網站", file=sys.stderr)
        return 1

    runs_file = data_dir / "runs.json"
    runs = json.loads(runs_file.read_text("utf-8")) if runs_file.exists() else []
    if runs and ok < 0.8 * runs[0]["funds_ok"]:
        print(f"這次只成功 {ok} 檔，比上次 {runs[0]['funds_ok']} 檔少 20% 以上，不更新網站", file=sys.stderr)
        return 1

    shutil.copy2(xlsx, data_dir / xlsx.name)
    csv_dir = out_dir / f"csv_{site}_{stamp}"
    zip_name = None
    if csv_dir.is_dir():
        zip_name = f"{stem}_csv.zip"
        with zipfile.ZipFile(data_dir / zip_name, "w", zipfile.ZIP_DEFLATED) as z:
            for f in sorted(csv_dir.glob("*.csv")):
                z.write(f, f.name)

    runs = [r for r in runs if r["xlsx"] != xlsx.name]
    runs.append({
        "date": f"{stamp[:4]}-{stamp[4:6]}-{stamp[6:]}",
        "site": site,
        "xlsx": xlsx.name,
        "csv_zip": zip_name,
        "funds_ok": ok,
        "funds_failed": failed,
        "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    })
    runs.sort(key=lambda r: r["xlsx"], reverse=True)

    for old in runs[KEEP:]:                            # 刪掉太舊的檔案
        for name in (old["xlsx"], old.get("csv_zip")):
            if name and (data_dir / name).exists():
                (data_dir / name).unlink()
    runs = runs[:KEEP]
    runs_file.write_text(json.dumps(runs, ensure_ascii=False, indent=1), "utf-8")
    print(f"已存入 {data_dir}：{xlsx.name}（成功 {ok}、失敗 {failed}）")
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), Path(sys.argv[2])))
