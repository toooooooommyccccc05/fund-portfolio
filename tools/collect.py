"""把爬蟲輸出（output/）整理進 data/，供網站下載。

用法：python tools/collect.py output data

- 複製 blackrock_<站>_YYYYMMDD.xlsx
- 把 csv_<站>_YYYYMMDD/ 打包成 blackrock_<站>_YYYYMMDD_csv.zip
- 在 data/runs.json 記一筆（日期、成功/失敗檔數）
- 只保留最近幾次（config.py 的 KEEP_RUNS），避免 repo 越來越大
- 資料閘門：與上一次「同範圍」的資料相比，檔數、筆數、參考指標、持股大量減少或日期倒退時，不採用新資料，
  網站維持上一版。結果寫進 data/health.json，由 alert.py 開 Issue，網頁也會標示

環境變數：CLASSES = 這次的級別範圍；ACCEPT=true = 已確認資料真的變少，這次放行（完全空白的資料仍不放行）
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config  # noqa: E402

DEFAULT_CLASSES = "A2 USD"
FIX = "開 https://www.blackrock.com/hk/zh/products/product-list 看網站是否正常，再查 README「交接急救手冊」的對照表"


def measure(xlsx: Path) -> dict:
    """每檔成功的基金各有幾筆配置、參考指標、持股，以及資料日期。"""
    x = pd.read_excel(xlsx, sheet_name=["funds", "exposures", "top10"], dtype={"基金ID": str})
    f, e, t = x["funds"], x["exposures"], x["top10"]
    ok = set(f.loc[f["抓取狀態"] == "成功", "基金ID"])
    count = lambda df, col: {k: int(v) for k, v in df[df[col].notna()].groupby("基金ID").size().items() if k in ok}  # noqa: E731
    dates = [str(d)[:10] for d in e["資料日期"].dropna()]
    return {"ok": ok, "failed": list(f.loc[f["抓取狀態"] != "成功", "基金名稱"]), "names": dict(zip(f["基金ID"], f["基金名稱"])),
            "配置": count(e, "基金(%)"), "參考指標": count(e, "參考指標(%)"), "前十大持股": count(t, "權重(%)"),
            "配置種類": {k: int(v) for k, v in e.groupby("基金ID")["分類代碼"].nunique().items() if k in ok},
            "date": max(dates, default=""), "usual": max(set(dates), key=dates.count) if dates else ""}


def recent_peak(runs: list[dict], today: str) -> int:
    """同範圍最近 PEAK_DAYS 天的最高成功檔數；只算到上次人工放行為止。runs 由新到舊。"""
    since = f"{datetime.fromisoformat(today) - timedelta(days=config.PEAK_DAYS):%Y-%m-%d}"
    peak = 0
    for r in runs:
        if r["date"] < since:
            break
        peak = max(peak, r["funds_ok"])
        if r.get("accepted"):
            break
    return peak


def compare(new: dict, old: dict | None, peak: int = 0) -> tuple[list[str], list[str], list[str]]:
    """回傳 (資料本身有問題, 與上次相差太多, 個別基金的提醒)。"""
    bad, jump, notes = [], [], []
    if not new["ok"]:
        return ["一檔都沒有抓成功"], [], []
    bad += [f"全部基金的{k}都是空白" for k in ("配置", "參考指標", "前十大持股") if not new[k]]
    if new["failed"]:
        notes.append(f"{len(new['failed'])} 檔抓取失敗：{'、'.join(map(str, new['failed'][:10]))}")
    if old:
        limit = config.MAX_DROP_PERCENT / 100
        if len(new["ok"]) < (1 - limit) * len(old["ok"]):
            jump.append(f"成功檔數由 {len(old['ok'])} 變成 {len(new['ok'])}")
        elif len(new["ok"]) < (1 - limit) * peak:
            jump.append(f"成功檔數逐漸減少，由 {peak}（{config.PEAK_DAYS} 天內最高）變成 {len(new['ok'])}")
        both = new["ok"] & old["ok"]
        a, b = (sum(m["配置"].get(i, 0) for i in both) for m in (old, new))
        if b < (1 - limit) * a:
            jump.append(f"配置總筆數由 {a} 變成 {b}")
        for k in ("配置", "參考指標", "前十大持股", "配置種類"):
            had = [i for i in both if old[k].get(i)]
            lost = [i for i in had if new[k].get(i, 0) < (old[k][i] if k == "配置種類" else 1)]
            what = "少了部分配置種類" if k == "配置種類" else f"的{k}變成空白"
            if len(lost) > limit * len(had):
                jump.append(f"{len(lost)}／{len(had)} 檔{what}")
            elif lost:
                notes.append(f"{len(lost)} 檔{what}：{'、'.join(str(new['names'][i]) for i in lost[:10])}")
        if new["date"] < old["date"]:
            jump.append(f"資料日期由 {old['date']} 倒退到 {new['date']}")
    if new["usual"] and new["usual"] < f"{datetime.now() - timedelta(days=100):%Y-%m-%d}":
        notes.append(f"多數基金的配置資料日停在 {new['usual']}，已超過 100 天")
    return bad, jump, notes


def main(out_dir: Path, data_dir: Path) -> int:
    data_dir.mkdir(parents=True, exist_ok=True)
    classes = os.environ.get("CLASSES", "").strip() or DEFAULT_CLASSES
    runs_file = data_dir / "runs.json"
    runs = json.loads(runs_file.read_text("utf-8")) if runs_file.exists() else []
    now = datetime.now(timezone(timedelta(hours=8)))

    def report(problems, notes=()):
        """寫下這次的結果。沿用舊資料時也會更新，網站與 Issue 才知道狀況。"""
        shown = f"。網頁沿用 {runs[0]['date']} 的資料" if runs else ""
        health = {"checked": f"{now:%Y-%m-%d %H:%M}",
                  "problems": [{"name": "貝萊德官網資料", "why": "；".join(problems) + shown, "fix": FIX}] if problems else [],
                  "notes": [{"name": "部分基金", "why": n, "fix": "網頁會用較早版本補上並標示日期；連續幾週都出現再處理"} for n in notes]}
        (data_dir / "health.json").write_text(json.dumps(health, ensure_ascii=False, indent=1) + "\n", "utf-8")
        for p in problems:
            print(f"::warning::不採用這次的資料：{p}")
        return 0

    xlsx_files = sorted(out_dir.glob("blackrock_*_*.xlsx"))
    if not xlsx_files:
        return report(["沒有抓到資料（被網站擋下、連不上，或基金清單改版）"])
    xlsx = xlsx_files[-1]
    stem = xlsx.stem                                   # blackrock_hk_20261218
    _, site, stamp = stem.split("_")

    same = [r for r in runs if r.get("classes", DEFAULT_CLASSES) == classes]  # 只跟同範圍的比
    last = same[0] if same else None
    new = measure(xlsx)
    bad, jump, notes = compare(new, measure(data_dir / last["xlsx"]) if last else None, recent_peak(same, f"{now:%Y-%m-%d}"))
    accepted = os.environ.get("ACCEPT") == "true" and bool(jump)
    if accepted:
        jump = []
    if bad or jump:
        return report(bad + jump)
    ok, failed = len(new["ok"]), len(new["failed"])
    report([], notes)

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
        "classes": classes,
        "funds_ok": ok,
        "funds_failed": failed,
        **({"accepted": True} if accepted else {}),
        "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    })
    runs.sort(key=lambda r: r["xlsx"], reverse=True)

    for old in runs[config.KEEP_RUNS:]:                            # 刪掉太舊的檔案
        for name in (old["xlsx"], old.get("csv_zip")):
            if name and (data_dir / name).exists():
                (data_dir / name).unlink()
    runs = runs[:config.KEEP_RUNS]
    runs_file.write_text(json.dumps(runs, ensure_ascii=False, indent=1), "utf-8")
    print(f"已存入 {data_dir}：{xlsx.name}（成功 {ok}、失敗 {failed}）")
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), Path(sys.argv[2])))
