"""解析：基金清單 JSON、基金頁內嵌的投資分布、前十大持股、完整持股 CSV。

原則：一律依「欄位名稱」取值（JSON key、HTML class、CSV 表頭），不依位置。
"""
from __future__ import annotations

import csv
import io
import json
import re
from datetime import date

from bs4 import BeautifulSoup

# ---------------------------------------------------------------- 共用工具

_NULLS = {"", "-", "--", "—", "n/a", "N/A", "NA", "null", "None"}


def clean_text(v):
    """去掉不換行空白與前後空白；空值回傳 None。"""
    if v is None:
        return None
    s = str(v).replace("\xa0", " ").replace("　", " ").strip()
    s = re.sub(r"\s+", " ", s)
    return None if s in _NULLS else s


def to_num(v):
    """'1,234.50'、'42.12%'、'-'、''、'\\xa0' → float 或 None。"""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, dict):  # {"display": "4.71", "raw": 4.71023}
        return to_num(v.get("raw", v.get("display")))
    s = clean_text(v)
    if s is None:
        return None
    s = s.replace(",", "").replace("%", "").strip()
    try:
        return float(s)
    except ValueError:
        return None


_DATE_ZH = re.compile(r"(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日")
_DATE_ISO = re.compile(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})")
_DATE_8 = re.compile(r"\b(\d{4})(\d{2})(\d{2})\b")


def parse_date(v):
    """'截至 2026年10月30日' / '2026-10-30' / 20261030 → '2026-10-30'；無法解析回傳 None。"""
    s = clean_text(v)
    if not s:
        return None
    for rx in (_DATE_ZH, _DATE_ISO, _DATE_8):
        m = rx.search(s)
        if m:
            try:
                return date(int(m[1]), int(m[2]), int(m[3])).isoformat()
            except ValueError:
                continue
    return None


def loads_js_array(text: str):
    """頁面內嵌的陣列是 JS 寫法（物件結尾有多餘逗號），先清掉再用 json 解析。"""
    t = re.sub(r",\s*([}\]])", r"\1", text)
    return json.loads(t)


# ---------------------------------------------------------------- 基金清單

def parse_fund_list(raw_json: str, include_types=None) -> list[dict]:
    data = json.loads(raw_json)
    funds = []
    for key, f in data.items():
        if not isinstance(f, dict):
            continue
        ptype = f.get("productType")
        if include_types and ptype not in include_types:
            continue
        fid = str(f.get("portfolioId") or key)
        url = f.get("productPageUrl") if isinstance(f.get("productPageUrl"), str) else ""
        nav = f.get("navAmount") if isinstance(f.get("navAmount"), dict) else {}
        nav_asof = f.get("navAmountAsOf") if isinstance(f.get("navAmountAsOf"), dict) else {}
        funds.append({
            "基金ID": fid,
            "基金名稱": clean_text(f.get("fundName")),
            "級別": clean_text(f.get("investorClassName")),
            "級別代碼": clean_text(f.get("investorClassCode")),
            "幣別": clean_text(f.get("seriesBaseCurrencyCode")),
            "產品類型": "ETF" if ptype == "ISHARES_FUND_DATA" else "共同基金",
            "productType": ptype,
            "資產類別": clean_text(f.get("aladdinAssetClass")),
            "投資區域": clean_text(f.get("aladdinRegion")),
            "交易代號": clean_text(f.get("localExchangeTicker")),
            "配息頻率": clean_text(f.get("distributionFrequency")),
            "淨值": to_num(nav.get("r")),
            "淨值日期": parse_date(nav_asof.get("r") or nav_asof.get("d")),
            "網址": ("https://www.blackrock.com" + url) if url.startswith("/") else url,
            "_path": url,
        })
    funds.sort(key=lambda x: int(x["基金ID"]) if x["基金ID"].isdigit() else 0)
    return funds


# ---------------------------------------------------------------- 基金頁

def page_title(html: str):
    m = re.search(r"<title>(.*?)</title>", html, re.S)
    return clean_text(m.group(1)) if m else None


def _tab_labels(html: str) -> dict:
    """<a role="tab" href="#tabsSector">產業</a> → {'tabsSector': '產業'}"""
    labels = {}
    for m in re.finditer(r"<a\b[^>]*role=\"tab\"[^>]*>.*?</a>", html, re.S):
        tag = m.group(0)
        h = re.search(r'href="#([A-Za-z0-9_\-]+)"', tag)
        if not h:
            continue
        text = clean_text(re.sub(r"<[^>]+>", "", tag))
        if text:
            labels[h.group(1)] = text
    return labels


def _panel_date(html: str, panel_id: str, near: int):
    """取 panel 內第一個 component-date-list 的日期；找不到 panel 就從變數位置往後找。"""
    start = html.find(f'id="{panel_id}"')
    if start < 0:
        start = near
    m = re.compile(r'class="component-date-list"[^>]*>(.*?)</div>', re.S).search(html, start)
    if not m or m.start() - start > 20000:
        return None
    return parse_date(re.sub(r"<[^>]+>", " ", m.group(1)))


_FUND_KEYS = ("value", "fund", "fundValue")
_BENCH_KEYS = ("benchmark", "benchmarkValue", "index", "indexValue", "bm")
_DIFF_KEYS = ("net", "difference", "diff", "relative")
_VAR_RX = re.compile(r"var\s+([A-Za-z0-9_]+?)DataTable\s*=\s*(\[.*?\])\s*;", re.S)


def parse_exposures(html: str) -> tuple[list[dict], list[str]]:
    """回傳 (分布資料列, 偵測到的分類代碼)。"""
    labels = _tab_labels(html)
    rows, panels = [], []
    for m in _VAR_RX.finditer(html):
        panel_id, arr = m.group(1), m.group(2)
        try:
            items = loads_js_array(arr)
        except json.JSONDecodeError as e:
            raise ValueError(f"{panel_id} 內嵌資料無法解析：{e}") from e
        panels.append(panel_id)
        asof = _panel_date(html, panel_id, m.start())
        label = labels.get(panel_id) or re.sub(r"^(sub)?[Tt]abs", "", panel_id)
        for it in items:
            if not isinstance(it, dict):
                continue
            fund = next((to_num(it[k]) for k in _FUND_KEYS if k in it), None)
            bench = next((to_num(it[k]) for k in _BENCH_KEYS if k in it), None)
            diff = next((to_num(it[k]) for k in _DIFF_KEYS if k in it), None)
            if diff is None and fund is not None and bench is not None:
                diff = round(fund - bench, 6)
            rows.append({
                "分類代碼": panel_id,
                "分類類型": label,
                "項目名稱": clean_text(it.get("name")),
                "基金(%)": fund,
                "參考指標(%)": bench,
                "差異(百分點)": diff,
                "排序": it.get("rank"),
                "資料日期": asof,
            })
    return rows, panels


def parse_top10_html(html: str) -> tuple[list[dict], str | None]:
    """共同基金的前十大持股（伺服器端已輸出在 HTML，欄位以 td 的 class 辨識）。"""
    i = html.find('id="tabsTen-largest"')
    if i < 0:
        return [], None
    j = html.find('id="exposure', i)
    seg = html[i: j if j > 0 else i + 60000]
    soup = BeautifulSoup("<div " + seg, "html.parser")
    d = soup.find(class_="component-date-list")
    asof = parse_date(d.get_text(" ")) if d else None
    rows = []
    for tr in soup.select("table tbody tr"):
        rec = {}
        for td in tr.find_all("td"):
            for c in td.get("class", []):
                if c.startswith("holdings.ten-largest."):
                    rec[c.split(".")[-1]] = td.get_text(" ")
        if rec:
            rows.append(rec)
    out = []
    for n, r in enumerate(rows, 1):
        out.append({
            "排名": n,
            "名稱": clean_text(r.get("name") or r.get("issueName")),
            "代號": clean_text(r.get("ticker") or r.get("isin")),
            "權重(%)": to_num(r.get("fundPercentage") or r.get("holdingPercent") or r.get("weight")),
            "資料日期": asof,
        })
    return out, asof


def find_ajax(html: str, *patterns: str):
    """在頁面中找同時包含所有 patterns 的 .ajax 連結，例如 ('fileType=csv', '_holdings')。"""
    for m in re.finditer(r'["\'](/[^"\'<>\s]*?\.ajax\?[^"\'<>\s]*)["\']', html):
        u = m.group(1).replace("&amp;", "&")
        if all(p in u for p in patterns):
            return u
    return None


def parse_holdings_table_columns(html: str, table_id: str) -> list[str]:
    """<table id="topHoldingsTable"> 的 thead：['colTicker','colIssueName',...]，用來對應無欄名的 JSON 陣列。"""
    i = html.find(f'id="{table_id}"')
    if i < 0:
        return []
    j = html.find("</thead>", i)
    soup = BeautifulSoup(html[html.rfind("<table", 0, i): j + 8] + "</table>", "html.parser")
    cols = []
    for th in soup.find_all("th"):
        cls = [c for c in th.get("class", []) if c.startswith("col") and not re.fullmatch(r"col\d+", c)]
        cols.append(cls[0] if cls else None)
    return cols


def tab_date(html: str, div_id: str):
    i = html.find(f'id="{div_id}"')
    if i < 0:
        return None
    m = re.compile(r'class="component-date-list"[^>]*>(.*?)</div>', re.S).search(html, i)
    if not m:
        return None
    sel = re.search(r"<option[^>]*selected[^>]*>(.*?)</option>", m.group(1), re.S)
    return parse_date(sel.group(1) if sel else re.sub(r"<[^>]+>", " ", m.group(1)))


_COL_MAP = {"colTicker": "代號", "colIssueName": "名稱", "colSectorName": "行業",
            "colHoldingPercent": "權重(%)", "colUnitsHeld": "持股數"}


def parse_top_json(raw: str, columns: list[str], asof) -> list[dict]:
    """ETF 前十大：aaData 是陣列，依 thead 的欄位 class 對應名稱。"""
    data = json.loads(raw).get("aaData") or []
    out = []
    for n, row in enumerate(data, 1):
        rec = {"排名": n, "名稱": None, "代號": None, "權重(%)": None}
        for col, val in zip(columns, row):
            name = _COL_MAP.get(col or "")
            if not name:
                continue
            rec[name] = to_num(val) if name in ("權重(%)", "持股數") else clean_text(
                val.get("display") if isinstance(val, dict) else val)
        rec["資料日期"] = asof
        out.append(rec)
    return out


# CSV 表頭 → 輸出欄名（數值欄轉成 float）
HOLDING_COLS = {
    "Ticker": "代號", "Name": "名稱", "Sector": "行業", "Location": "地區",
    "Weight (%)": "權重(%)", "Market Value": "市值", "Asset Class": "資產類別",
    "Notional Value": "名目價值", "Shares": "持股數", "Par Value": "面額", "Price": "價格",
    "Exchange": "交易所", "Currency": "幣別", "Market Currency": "市場幣別", "FX Rate": "匯率",
    "Duration": "存續期間", "Maturity": "到期日", "Coupon (%)": "票面利率(%)",
    "Effective Date": "生效日", "ISIN": "ISIN", "SEDOL": "SEDOL", "CUSIP": "CUSIP",
    # 共同基金前十大 CSV 的中文表頭
    "投資標的": "名稱", "比重(%)": "權重(%)",
}
NUMERIC_COLS = {"權重(%)", "市值", "名目價值", "持股數", "面額", "價格", "匯率", "存續期間", "票面利率(%)"}
DATE_COLS = {"到期日", "生效日"}


def parse_holdings_csv(text: str) -> tuple[list[dict], str | None]:
    """持股 CSV：第一行「截至,"日期"」，接著空行，再來是表頭與資料。依表頭名稱取值。"""
    text = text.lstrip("﻿")
    lines = text.splitlines()
    asof, header_idx = None, None
    for i, line in enumerate(lines[:20]):
        if asof is None and ("截至" in line or "as of" in line.lower()):
            asof = parse_date(line)
        cells = next(csv.reader([line]), [])
        if len([c for c in cells if c.strip()]) >= 2 and ("Name" in cells or "投資標的" in cells or "Ticker" in cells):
            header_idx = i
            break
    if header_idx is None:
        return [], asof
    # 有些基金（例如貨幣市場基金）表頭有空白欄名：Name,,Market Value,...，改名為「未命名欄N」避免互相覆蓋
    header = next(csv.reader([lines[header_idx]]))
    header = [h.strip() or f"未命名欄{i + 1}" for i, h in enumerate(header)]
    reader = csv.DictReader(io.StringIO("\n".join(lines[header_idx + 1:])), fieldnames=header)
    out = []
    for row in reader:
        if not row or len([v for v in row.values() if v and str(v).strip()]) < 2:
            continue  # 空行、結尾的說明文字
        if None in row:  # 欄數比表頭多：多半是頁尾說明，略過
            continue
        rec = {}
        for k, v in row.items():
            k = (k or "").strip()
            name = HOLDING_COLS.get(k, k)
            if name in NUMERIC_COLS:
                rec[name] = to_num(v)
            elif name in DATE_COLS:
                rec[name] = parse_date(v) or clean_text(v)
            else:
                rec[name] = clean_text(v)
        rec["資料日期"] = asof
        out.append(rec)
    return out, asof
