"""貝萊德台灣網站基金：投資分布與持股爬蟲。

用法（詳見 README.md）：
    python main.py --test          # 先用 3 檔（股票、債券、ETF）測試
    python main.py                 # 全部基金
    python main.py --force         # 忽略已抓紀錄，全部重抓
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
import traceback
from datetime import datetime
from pathlib import Path

import pandas as pd
from openpyxl.worksheet.hyperlink import Hyperlink

import config
import parse
import report
from fetch import BlockedError, Fetcher

log = logging.getLogger("blackrock_tw")

FUND_COLS = ["基金ID", "基金名稱", "級別", "級別代碼", "幣別", "產品類型", "資產類別", "投資區域",
             "交易代號", "配息頻率", "淨值", "淨值日期", "網址",
             "分布類型", "前十大筆數", "完整持股筆數", "抓取狀態", "抓取時間"]
EXPO_COLS = ["基金ID", "基金名稱", "級別", "分類類型", "分類代碼", "項目名稱",
             "基金(%)", "參考指標(%)", "差異(百分點)", "排序", "資料日期"]
TOP_COLS = ["基金ID", "基金名稱", "級別", "排名", "名稱", "代號", "行業", "權重(%)", "持股數", "資料日期"]
HOLD_FIRST = ["基金ID", "基金名稱", "級別", "名稱", "代號", "行業", "地區", "權重(%)", "市值", "資料日期"]
ERR_COLS = ["時間", "基金ID", "基金名稱", "級別", "步驟", "錯誤", "網址"]


def setup_logging(out_dir: Path, verbose: bool):
    out_dir.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S")
    root = logging.getLogger()
    root.setLevel(logging.DEBUG if verbose else logging.INFO)
    fh = logging.FileHandler(out_dir / config.LOG_FILE_NAME, encoding="utf-8")
    fh.setFormatter(fmt)
    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(fmt)
    root.handlers[:] = [fh, sh]
    logging.getLogger("urllib3").setLevel(logging.WARNING)


# ---------------------------------------------------------------- 單一基金

def scrape_fund(fetcher: Fetcher, fund: dict) -> dict:
    """抓一檔基金，回傳 {'exposures': [...], 'top10': [...], 'holdings': [...], 'notes': [...]}。"""
    path = fund["_path"]
    html = fetcher.get(path)
    if 'id="holdings"' not in html and "DataTable" not in html:
        raise ValueError("頁面沒有投資標的或投資分布區塊（可能是錯誤頁或被導向）")
    notes = []

    # 1. 投資分布
    exposures, panels = parse.parse_exposures(html)
    if not panels:
        notes.append("無投資分布區塊")

    # 2. 前十大
    top10, top_asof = [], None
    if 'id="tabsTen-largest"' in html:                     # 共同基金：HTML 表格
        top10, top_asof = parse.parse_top10_html(html)
        json_url = parse.find_ajax(html, "tab=ten-largest", "fileType=json")
        if not top10 and json_url:                          # 備援：同一端點的 CSV
            rows, _ = parse.parse_holdings_csv(fetcher.get(json_url.split("?")[0] + "?fileType=csv"))
            top10 = [{"排名": i, **r} for i, r in enumerate(rows, 1)]
    elif 'id="topHoldingsTab"' in html:                    # ETF：JSON + thead 欄位
        url = parse.find_ajax(html, "tab=top&fileType=json")
        cols = parse.parse_holdings_table_columns(html, "topHoldingsTable")
        if url and cols:
            top10 = parse.parse_top_json(fetcher.get(url), cols, parse.tab_date(html, "topHoldingsTab"))
    if not top10:
        notes.append("無前十大持股")

    # 3. 完整持股（目前只有 ETF 提供）
    holdings = []
    csv_url = parse.find_ajax(html, "fileType=csv", "_holdings")
    if csv_url:
        holdings, _ = parse.parse_holdings_csv(fetcher.get(csv_url))
        if not holdings:
            notes.append("完整持股檔為空")
    else:
        notes.append("無完整持股")

    return {"exposures": exposures, "top10": top10, "holdings": holdings,
            "panels": panels, "notes": notes, "title": parse.page_title(html)}


# ---------------------------------------------------------------- 輸出

def write_outputs(out_dir: Path, funds: list[dict], results: dict, errors: list[dict], site: str = "tw") -> Path:
    def tag(fid):
        f = by_id[fid]
        return {"基金ID": fid, "基金名稱": f["基金名稱"], "級別": f["級別"]}

    by_id = {f["基金ID"]: f for f in funds}
    fund_rows, expo, top, hold = [], [], [], []
    for f in funds:
        r = results.get(f["基金ID"])
        row = {k: f.get(k) for k in FUND_COLS}
        if r:
            row.update({"分布類型": "、".join(dict.fromkeys(e["分類類型"] for e in r["exposures"])),
                        "前十大筆數": len(r["top10"]), "完整持股筆數": len(r["holdings"]),
                        "抓取狀態": "成功", "抓取時間": r.get("scraped_at")})
            expo += [{**tag(f["基金ID"]), **e} for e in r["exposures"]]
            top += [{**tag(f["基金ID"]), **t} for t in r["top10"]]
            hold += [{**tag(f["基金ID"]), **h} for h in r["holdings"]]
        else:
            row["抓取狀態"] = "失敗" if any(e["基金ID"] == f["基金ID"] for e in errors) else "未抓"
        fund_rows.append(row)

    sheets = {
        "funds": pd.DataFrame(fund_rows, columns=FUND_COLS),
        "exposures": pd.DataFrame(expo, columns=EXPO_COLS),
        "top10": pd.DataFrame(top).reindex(columns=TOP_COLS) if top else pd.DataFrame(columns=TOP_COLS),
        "holdings": _holdings_df(hold),
        "errors": pd.DataFrame(errors, columns=ERR_COLS),
    }
    if not hold:  # 沒有任何完整持股就不放這張表
        sheets.pop("holdings")
    stamp = datetime.now().strftime("%Y%m%d")
    xlsx = out_dir / f"blackrock_{site}_{stamp}.xlsx"

    # 每檔基金的工作表名稱，放進 funds 表方便點過去
    used = set(sheets)
    fund_sheet = {f["基金ID"]: report.sheet_name(f, used) for f in funds if results.get(f["基金ID"])}
    sheets["funds"].insert(0, "工作表", [fund_sheet.get(fid) for fid in sheets["funds"]["基金ID"]])

    with pd.ExcelWriter(xlsx, engine="openpyxl") as xw:
        def dump(name):
            df = sheets[name]
            df.to_excel(xw, sheet_name=name, index=False)
            ws = xw.sheets[name]
            ws.freeze_panes = "A2"
            for col in ws.columns:  # 粗略調整欄寬
                width = max((len(str(c.value)) if c.value is not None else 0) for c in col[:200])
                ws.column_dimensions[col[0].column_letter].width = min(max(8, width * 1.3), 60)
            return ws

        ws = dump("funds")
        for row in range(2, ws.max_row + 1):  # 工作表名稱加上內部連結
            cell = ws.cell(row, 1)
            if cell.value:
                cell.hyperlink = Hyperlink(ref=cell.coordinate, location=f"'{cell.value}'!A1")
                cell.font = report.LINK
        for f in funds:
            if f["基金ID"] in fund_sheet:
                report.write_fund_sheet(xw.book, fund_sheet[f["基金ID"]], f, results[f["基金ID"]])
        for name in sheets:
            if name != "funds":
                dump(name)
    csv_dir = out_dir / f"csv_{site}_{stamp}"
    csv_dir.mkdir(exist_ok=True)
    for name, df in sheets.items():
        df.to_csv(csv_dir / f"{name}.csv", index=False, encoding="utf-8-sig")
    return xlsx


def _holdings_df(rows):
    if not rows:
        return pd.DataFrame(columns=HOLD_FIRST)
    df = pd.DataFrame(rows)
    rest = [c for c in df.columns if c not in HOLD_FIRST]
    return df.reindex(columns=HOLD_FIRST + rest)


# ---------------------------------------------------------------- 主程式

def main(argv=None):
    ap = argparse.ArgumentParser(description="貝萊德台灣網站基金：投資分布與持股爬蟲")
    ap.add_argument("--test", action="store_true", help=f"只抓測試用的 3 檔：{','.join(config.TEST_FUND_IDS)}")
    ap.add_argument("--ids", help="只抓指定基金 ID，以逗號分隔，例如 230010,228326")
    ap.add_argument("--types", help="產品類型：mutual（共同基金）、etf，逗號分隔；預設依 config.py")
    ap.add_argument("--classes", help='級別篩選，格式「級別 幣別」逗號分隔，例如 "A2 USD,A2 避險股份 TWD"；all = 全部級別。預設依 config.py')
    ap.add_argument("--limit", type=int, help="最多抓幾檔（測試用）")
    ap.add_argument("--force", action="store_true", help="忽略已抓紀錄，強制重抓")
    ap.add_argument("--out", type=Path, default=config.OUTPUT_DIR, help="輸出資料夾（預設 ./output）")
    ap.add_argument("--delay", type=float, nargs=2, metavar=("MIN", "MAX"), help="請求間隔秒數，預設 1 3")
    ap.add_argument("--site", choices=["hk", "tw"], default=config.DATA_SITE,
                    help="投資分布與持股從哪個站抓（預設 %(default)s；hk 有參考指標與加減碼）")
    ap.add_argument("--universe", choices=["tw", "hk"], default=config.UNIVERSE_SITE,
                    help="基金範圍以哪個站的清單為準（預設 %(default)s）")
    ap.add_argument("--engine", choices=["requests", "playwright"], default="requests",
                    help="requests（預設）；被網站擋下時改用 playwright")
    ap.add_argument("--verbose", action="store_true")
    a = ap.parse_args(argv)

    out_dir: Path = a.out
    state_dir = out_dir / config.STATE_DIR_NAME / a.site
    state_dir.mkdir(parents=True, exist_ok=True)
    setup_logging(out_dir, a.verbose)
    log.info("資料來源：%s 站；基金範圍：%s 站清單", a.site, a.universe)

    types = config.INCLUDE_PRODUCT_TYPES
    if a.types:
        m = {"mutual": "BLK_MUTUAL_FUND_DATA", "etf": "ISHARES_FUND_DATA"}
        types = [m[t.strip()] for t in a.types.split(",") if t.strip() in m]

    classes = set(config.INCLUDE_CLASSES or [])
    if a.classes is not None:
        classes = {tuple(x.strip().rsplit(" ", 1)) for x in a.classes.split(",") if x.strip()} if a.classes.strip() not in ("", "all") else set()

    delay = tuple(a.delay) if a.delay else config.DELAY_RANGE
    if a.engine == "playwright":
        from fetch import PlaywrightFetcher
        fetcher = PlaywrightFetcher(delay_range=delay)
    else:
        fetcher = Fetcher(delay_range=delay)

    errors: list[dict] = []
    try:
        log.info("下載基金清單（%s 站）…", a.universe)
        try:
            all_funds = parse.parse_fund_list(fetcher.get(config.FUND_LIST_URLS[a.universe]),
                                              types if a.universe == "tw" else None)
            data_map = None
            if a.site != a.universe:
                log.info("下載基金清單（%s 站，用來找資料頁網址）…", a.site)
                data_map = {f["基金ID"]: f for f in parse.parse_fund_list(fetcher.get(config.FUND_LIST_URLS[a.site]))}
        except BlockedError as e:
            log.error("%s\n請改用：python main.py --engine playwright", e)
            return 2
        except Exception as e:
            log.error("無法下載基金清單：%s\n請確認網路／proxy 設定後再試。", e)
            return 2
        (out_dir / "fund_list.json").write_text(json.dumps(all_funds, ensure_ascii=False, indent=1), "utf-8")
        log.info("基金清單共 %d 檔", len(all_funds))

        ids = config.TEST_FUND_IDS if a.test else (a.ids.split(",") if a.ids else None)
        if ids:
            targets = [f for f in all_funds if f["基金ID"] in ids]
        elif classes:
            targets = [f for f in all_funds if (f["級別"], f["幣別"]) in classes]
            log.info("級別篩選 %s：%d 檔", "、".join(f"{c} {cur}" for c, cur in classes), len(targets))
        else:
            targets = list(all_funds)
        if ids:
            missing = set(ids) - {f["基金ID"] for f in targets}
            if missing:
                log.warning("基金清單中找不到：%s", ",".join(sorted(missing)))
        if data_map is not None:  # 改用資料站（香港站）的網址
            for f in targets:
                d = data_map.get(f["基金ID"])
                f["_path"] = d["_path"] if d else None
                f["網址"] = d["網址"] if d else None
        if a.limit:
            targets = targets[: a.limit]

        results = {}
        todo = []
        for f in targets:
            sf = state_dir / f"{f['基金ID']}.json"
            if sf.exists() and not a.force:
                results[f["基金ID"]] = json.loads(sf.read_text("utf-8"))
            else:
                todo.append(f)
        log.info("本次要抓 %d 檔，已抓過跳過 %d 檔（--force 可強制重抓）", len(todo), len(targets) - len(todo))

        blocked = 0
        for n, f in enumerate(todo, 1):
            fid = f["基金ID"]
            label = f"{fid} {f['基金名稱']} {f['級別'] or ''}".strip()
            try:
                if not f.get("_path"):
                    raise ValueError(f"{a.site} 站沒有這檔基金")
                r = scrape_fund(fetcher, f)
                r["scraped_at"] = datetime.now().isoformat(timespec="seconds")
                (state_dir / f"{fid}.json").write_text(json.dumps(r, ensure_ascii=False), "utf-8")
                results[fid] = r
                blocked = 0
                log.info("[%d/%d] OK %s｜分布 %d 列（%s）、前十大 %d、完整持股 %d%s",
                         n, len(todo), label, len(r["exposures"]), ",".join(r["panels"]) or "-",
                         len(r["top10"]), len(r["holdings"]),
                         ("｜略過：" + "、".join(r["notes"])) if r["notes"] else "")
            except Exception as e:
                step = "被網站擋下" if isinstance(e, BlockedError) else type(e).__name__
                errors.append({"時間": datetime.now().isoformat(timespec="seconds"), "基金ID": fid,
                               "基金名稱": f["基金名稱"], "級別": f["級別"], "步驟": step,
                               "錯誤": str(e), "網址": f["網址"]})
                log.error("[%d/%d] 失敗 %s：%s", n, len(todo), label, e)
                log.debug(traceback.format_exc())
                if isinstance(e, BlockedError):
                    blocked += 1
                    if blocked >= 3:
                        log.error("連續 3 檔被網站擋下，停止。稍後再跑，或改用 --engine playwright。")
                        break
        if errors:
            with open(out_dir / "errors.jsonl", "a", encoding="utf-8") as fh:
                for e in errors:
                    fh.write(json.dumps(e, ensure_ascii=False) + "\n")

        xlsx = write_outputs(out_dir, targets, results, errors, a.site)
        log.info("完成：成功 %d 檔、失敗 %d 檔 → %s", len(results), len(errors), xlsx)
        return 0 if not errors else 1
    finally:
        fetcher.close()


if __name__ == "__main__":
    sys.exit(main())
