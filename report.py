"""每檔基金一個工作表：國家、產業、市值…配置並排（本基金／參考指標／加減碼），最右邊放前十大持股。"""
from __future__ import annotations

import re

from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

# 區塊順序與標題；其他分類（到期日、債信評級、資產類別…）依頁面順序接在後面，標題用頁面上的名稱
BLOCK_ORDER = ["subTabsCountries", "tabsSector", "tabsMarketcap", "subTabsRegions", "tabsMaturity", "tabsRating"]
BLOCK_TITLE = {"subTabsCountries": "國家配置", "tabsSector": "產業配置", "tabsMarketcap": "市值配置",
               "subTabsRegions": "區域配置", "tabsMaturity": "到期日配置", "tabsRating": "信用評等配置"}

PCT = '0.0"%"'   # 值 42.12 顯示成 42.1%（儲存格裡仍是 42.12）
NUM = "0.00"
BOLD = Font(bold=True)
TITLE = Font(bold=True, color="FFFFFF")
TITLE_FILL = PatternFill("solid", fgColor="C00000")
HEAD_FILL = PatternFill("solid", fgColor="F2F2F2")
LINK = Font(color="0563C1", underline="single")


def sheet_name(fund: dict, used: set) -> str:
    short = (fund.get("基金名稱") or "").replace("貝萊德", "").strip()
    name = re.sub(r"[\[\]:*?/\\]", "", f"{fund['基金ID']} {short}")[:31]
    base, n = name, 2
    while name in used:
        name = f"{base[:28]}~{n}"
        n += 1
    used.add(name)
    return name


def _blocks(exposures: list[dict]) -> list[tuple[str, str, list[dict]]]:
    groups: dict[str, list[dict]] = {}
    labels: dict[str, str] = {}
    for e in exposures:
        groups.setdefault(e["分類代碼"], []).append(e)
        labels[e["分類代碼"]] = e["分類類型"]
    order = [p for p in BLOCK_ORDER if p in groups] + [p for p in groups if p not in BLOCK_ORDER]
    return [(p, BLOCK_TITLE.get(p) or f"{labels[p]}配置", groups[p]) for p in order]


def write_fund_sheet(wb, title: str, fund: dict, result: dict):
    ws = wb.create_sheet(title)
    short = (fund.get("基金名稱") or "")

    ws["A1"] = "URL"
    ws["A1"].font = BOLD
    if fund.get("網址"):
        ws["A2"] = fund["網址"]
        ws["A2"].hyperlink = fund["網址"]
        ws["A2"].font = LINK
    ws["A4"], ws["A5"] = "基金ID", fund["基金ID"]
    ws["A6"], ws["A7"] = "級別", f"{fund.get('級別') or ''} {fund.get('幣別') or ''}".strip()
    for c in ("A4", "A6"):
        ws[c].font = BOLD
    ws.column_dimensions["A"].width = 24
    ws.column_dimensions["B"].width = 2

    col = 3  # C 欄開始
    for _, block_title, rows in _blocks(result.get("exposures") or []):
        rows = sorted(rows, key=lambda r: (r["排序"] is None, r["排序"]))
        asof = next((r["資料日期"] for r in rows if r["資料日期"]), None)
        c1 = col
        ws.cell(1, c1, block_title).font = TITLE
        for k in range(4):
            ws.cell(1, c1 + k).fill = TITLE_FILL
        if asof:
            ws.cell(1, c1 + 2, f"截至 {asof}").font = TITLE
        for k, h in enumerate([short, "本基金", "參考指標", "加減碼"]):
            cell = ws.cell(2, c1 + k, h)
            cell.font = BOLD
            cell.fill = HEAD_FILL
            if k:
                cell.alignment = Alignment(horizontal="right")
        for i, r in enumerate(rows, start=3):
            ws.cell(i, c1, r["項目名稱"])
            for k, (key, fmt) in enumerate((("基金(%)", PCT), ("參考指標(%)", PCT), ("差異(百分點)", NUM)), 1):
                cell = ws.cell(i, c1 + k, r.get(key))
                cell.number_format = fmt
        ws.column_dimensions[get_column_letter(c1)].width = 30
        for k in (1, 2, 3):
            ws.column_dimensions[get_column_letter(c1 + k)].width = 10
        ws.column_dimensions[get_column_letter(c1 + 4)].width = 2
        col += 5

    # 前十大持股
    top = result.get("top10") or []
    asof = next((t.get("資料日期") for t in top if t.get("資料日期")), None)
    ws.cell(1, col, "前十大持股").font = TITLE
    for k in range(2):
        ws.cell(1, col + k).fill = TITLE_FILL
    if asof:
        ws.cell(1, col + 1, f"截至 {asof}").font = TITLE
    for k, h in enumerate(["名稱", "比重"]):
        cell = ws.cell(2, col + k, h)
        cell.font = BOLD
        cell.fill = HEAD_FILL
    for i, t in enumerate(top, start=3):
        ws.cell(i, col, t.get("名稱"))
        ws.cell(i, col + 1, t.get("權重(%)")).number_format = PCT
    if not top:
        ws.cell(3, col, "（網站未提供）")
    ws.column_dimensions[get_column_letter(col)].width = 38
    ws.column_dimensions[get_column_letter(col + 1)].width = 10
    ws.freeze_panes = "C3"
    return ws
