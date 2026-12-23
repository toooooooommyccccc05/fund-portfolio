"""產生 GitHub Pages 靜態網站：下載最新 Excel／CSV、瀏覽每檔基金、歷史版本。

用法：python tools/build_site.py data _site
"""
from __future__ import annotations

import html
import json
import math
import shutil
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config  # noqa: E402


def _clean(v):
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return None
    return v


def load_latest(data_dir: Path, run: dict) -> dict:
    """把最新 Excel 的 funds / exposures / top10 轉成網頁用的 JSON。"""
    xl = data_dir / run["xlsx"]
    funds = pd.read_excel(xl, sheet_name="funds", dtype={"基金ID": str})
    expo = pd.read_excel(xl, sheet_name="exposures", dtype={"基金ID": str})
    top = pd.read_excel(xl, sheet_name="top10", dtype={"基金ID": str})

    out = []
    for _, f in funds.iterrows():
        fid = f["基金ID"]
        blocks = {}
        for _, e in expo[expo["基金ID"] == fid].iterrows():
            key = (e["分類類型"], _clean(e["資料日期"]))
            blocks.setdefault(key, []).append([e["項目名稱"], _clean(e["基金(%)"]),
                                               _clean(e["參考指標(%)"]), _clean(e["差異(百分點)"])])
        t = top[top["基金ID"] == fid]
        out.append({
            "id": fid,
            "name": _clean(f.get("基金名稱")),
            "cls": " ".join(str(x) for x in (_clean(f.get("級別")), _clean(f.get("幣別"))) if x),
            "asset": _clean(f.get("資產類別")),
            "url": _clean(f.get("網址")),
            "blocks": [{"type": k[0], "date": k[1], "rows": v} for k, v in blocks.items()],
            "top": {"date": _clean(t["資料日期"].iloc[0]) if len(t) else None,
                    "rows": [[r["名稱"], _clean(r["權重(%)"])] for _, r in t.iterrows()]},
        })
    return {"funds": out}


def fill_from_older(data: dict, data_dir: Path, runs: list[dict]) -> int:
    """個別基金這次沒抓到（或配置、參考指標、持股變空白）時，用最近 4 個同範圍的舊版本補上，並標示日期。回傳補了幾檔。"""
    bench = lambda f: any(r[2] is not None for b in f["blocks"] for r in b["rows"])  # noqa: E731
    gaps = lambda f: (not f["blocks"], not bench(f), not f["top"]["rows"])  # noqa: E731
    todo, filled = [f for f in data["funds"] if any(gaps(f))], set()
    same = [r for r in runs[1:] if r.get("classes", "A2 USD") == runs[0].get("classes", "A2 USD")]
    for run in same[:4]:
        if not todo:
            break
        old = {f["id"]: f for f in load_latest(data_dir, run)["funds"]}
        for f in todo:
            o = old.get(f["id"])
            if not o:
                continue
            if (not f["blocks"] and o["blocks"]) or (not bench(f) and bench(o)):
                f["blocks"], f["old"] = o["blocks"], run["date"]
                filled.add(f["id"])
            if not f["top"]["rows"] and o["top"]["rows"]:
                f["top"], f["old"] = o["top"], run["date"]
                filled.add(f["id"])
        todo = [f for f in todo if any(gaps(f))]
    data["funds"] = [f for f in data["funds"] if f["blocks"] or f["top"]["rows"]]
    return len(filled)


PAGE = """<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>貝萊德基金 投資配置查詢</title>
<style>
:root{color-scheme:light;--bg:#fff;--ink:#111;--sub:#555;--line:#c9c9c9;--soft:#f2f2f2;--on:#ffce00;--onink:#111;--pos:#0a7a32;--neg:#c8102e}
*{box-sizing:border-box;min-width:0}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 "Noto Sans TC","PingFang TC","Microsoft JhengHei",sans-serif;overflow-x:clip}
header{background:#000;color:#fff;border-bottom:6px solid #ffce00}
.w{max-width:1320px;margin:auto;padding:0 20px}
header .w{padding-block:18px;display:flex;flex-wrap:wrap;gap:4px 24px;align-items:baseline;justify-content:space-between}
h1{font-size:clamp(24px,3.4vw,34px);line-height:1.15;margin:0;font-weight:800}
header p{margin:0;color:#d0d0d0;font-size:14px}
button,select,input{font:inherit;color:inherit}
button,a.b{cursor:pointer;min-height:44px;border:1px solid var(--line);background:var(--bg);border-radius:6px;padding:6px 14px;text-decoration:none;color:var(--ink);display:inline-flex;align-items:center}
button[aria-pressed=true]{background:var(--on);color:var(--onink);border-color:var(--on);font-weight:700}
a.b.dark{background:#111;color:#fff;border-color:#111;font-weight:700}
:focus-visible{outline:3px solid #2f7de1;outline-offset:2px}
.f{display:flex;flex-wrap:wrap;gap:10px 22px;align-items:center;padding-block:20px 18px}
.f>div{display:flex;flex-wrap:wrap;gap:6px;align-items:center}.f span{color:var(--sub);font-size:14px;margin-right:2px}#cats{display:flex;flex-wrap:wrap;gap:6px}#cats button{color:var(--ink)}
input[type=search]{min-height:44px;border:1px solid var(--line);border-radius:6px;background:var(--bg);padding:6px 10px;width:260px}
.bar{display:flex;flex-wrap:wrap;gap:8px 12px;align-items:center;justify-content:space-between;margin-bottom:10px}
.bar h2{font-size:21px;margin:0}.bar div{display:flex;flex-wrap:wrap;gap:8px}
.scroll{overflow-x:auto}
#t{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
#t th{background:#111;color:#fff;padding:7px 8px;font-size:14px;text-align:left;white-space:nowrap}
#t td{border:1px solid var(--line);padding:6px 8px;vertical-align:middle}
#t th:first-child,#t td.cat{width:96px}
#t td.cat{color:#fff;font-weight:700;text-align:center;white-space:nowrap}
#t tbody tr.r{cursor:pointer}#t tbody tr.r:hover td:not(.cat){background:#fafafa}
.x::before{content:"▸";display:inline-block;width:1.1em;color:#777}tr.open .x::before{content:"▾"}
.nm{font-weight:700}
tr.d>td{border:1px solid #333;background:#f7f7f7;padding:12px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(290px,1fr));gap:14px}
.grid h3{font-size:15px;margin:0 0 4px}.grid h3 small{color:var(--sub);font-weight:400}
.dv table{width:100%;border-collapse:collapse;font-size:14px;background:#fff;border:1px solid var(--line)}
.dv th{background:#333;color:#fff;padding:4px 8px;white-space:nowrap;font-weight:600;text-align:right}.dv th:first-child{text-align:left}
.dv td{padding:3px 8px;border-top:1px solid #e3e3e3;text-align:right}.dv td:first-child{text-align:left}
.pos{color:var(--pos);font-weight:600}.neg{color:var(--neg);font-weight:600}
.note{color:var(--sub);font-size:14px;margin:14px 0 0}
header .w{position:relative;padding-right:84px}#menu{position:absolute;right:20px;top:14px}
#menu summary{list-style:none;cursor:pointer;width:44px;height:44px;display:grid;place-items:center;border-radius:6px;color:#fff}#menu summary::-webkit-details-marker{display:none}#menu summary:hover,#menu[open] summary{background:#333}
#menu nav{position:absolute;right:0;top:50px;z-index:20;width:min(300px,calc(100vw - 28px));background:#fff;color:#111;border:1px solid var(--line);border-radius:8px;box-shadow:0 8px 24px #0004;overflow:hidden}
#menu a{display:block;padding:12px 16px;color:#111;text-decoration:none;font-weight:700}#menu a+a{border-top:1px solid var(--line)}#menu a:hover{background:var(--soft)}#menu a[aria-current]{box-shadow:inset 5px 0 #ffce00}#menu small{display:block;color:var(--sub);font-weight:400;font-size:13px}
@media(max-width:860px){#menu{right:14px;top:10px}header .w{padding-right:66px}}
.hd{text-align:right}@media(max-width:860px){.hd{text-align:left}}#badge{display:inline-block;margin-top:4px;padding:1px 10px;border-radius:99px;font-size:13px;font-weight:700;text-decoration:none;background:#1d6b3a;color:#fff}#badge.warn{background:#ffce00;color:#111}#badge.bad{background:#c8102e;color:#fff}.old{background:#fff3b0;color:#5c4300;border-radius:4px;padding:1px 6px}
h2.s{font-size:19px;margin:36px 0 10px}
#hist{border-collapse:collapse;font-size:15px}#hist td,#hist th{border-bottom:1px solid var(--line);padding:6px 14px 6px 0;text-align:left}
@media(max-width:860px){.w{padding-inline:14px}#t{min-width:640px}input[type=search]{width:100%}}
</style>
</head>
<body>
<header><div class="w"><h1>貝萊德基金投資配置查詢</h1><div class="hd"><p>資料更新 __RUN__，最新配置資料日 __ASOF__</p><p id="use" hidden></p><p><a id="badge" href="#note"></a></p></div>
<details id="menu"><summary aria-label="選單" title="選單"><svg width="22" height="18" viewBox="0 0 22 18" aria-hidden="true"><path d="M0 1.5h22M0 9h22M0 16.5h22" stroke="currentColor" stroke-width="3"/></svg></summary>
<nav aria-label="切換網站"><a href="__QUERY_URL__">基金通路查詢<small>配息率、風險等級、下單代碼</small></a><a href="./" aria-current="page">投資配置查詢<small>貝萊德官網資料：配置、參考指標、前十大持股</small></a><a href="__QUERY_URL__stats.html">使用統計<small>兩個網站的人數與用量</small></a></nav></details></div></header>
<div class="w">
<div class="f">
  <div><span>資產類別</span><span id="cats"></span></div>
  <div><input type="search" id="q" placeholder="搜尋基金，例如：科技"></div>
</div>
<div class="bar"><h2 id="cnt"></h2><div>__BUTTONS__</div></div>
<div class="scroll"><table id="t"><thead><tr><th>資產類別</th><th>基金名稱</th><th>級別</th><th>基金ID</th><th>配置類型</th></tr></thead><tbody></tbody></table></div>
<p class="note" id="note">__STATUS__點基金可展開各項配置（本基金／參考指標／加減碼，單位 %）與前十大持股。資料來源：BlackRock 香港站，基金範圍：台灣有銷售的 __SCOPE__。__FAILED__</p>

<h2 class="s">歷史版本下載</h2>
<div class="scroll"><table id="hist"><thead><tr><th>日期</th><th>成功</th><th>失敗</th><th>Excel</th><th>CSV</th></tr></thead><tbody>__HISTORY__</tbody></table></div>
<p class="note" id="usen" hidden>線上人數為最近約 2 分半內開著本頁的瀏覽器數，累計人數為不重複的瀏覽器數，同一瀏覽器隔 30 分鐘以上再使用則人次加 1。只記錄隨機編號、最後使用時間，以及各通路、基金與功能每天被點的總次數；不記錄是誰點的，也不記錄姓名、IP 或搜尋文字。<a href="__QUERY_URL__stats.html">看使用統計</a></p>
<p class="note" style="margin-bottom:48px">非貝萊德官方網站，資料由程式自動整理，不構成投資建議；請以 BlackRock 官方公布為準。</p>
</div>
<script>
const DATA = __DATA__;
// 狀態徽章：太久沒更新（紅）＞沿用舊資料（黃）＞正常（綠）；天數由瀏覽器計算，排程停掉也看得出來
{ const s = DATA.status, age = s.run ? Math.floor((Date.now() - new Date(s.run.replace(' ','T') + ':00+08:00')) / 864e5) : 0, b = document.querySelector('#badge');
  [b.className, b.textContent] = age >= s.max ? ['bad', `資料已 ${age} 天未更新`] : s.problem ? ['warn', '沿用上次的資料'] : DATA.funds.some(f => f.old) ? ['warn', '部分基金沿用舊資料'] : ['', '資料正常']; }
const COLORS = {"股票":"#e8141b","固定收益":"#e2679a","多元資產":"#0d6b3b","貨幣市場":"#4a6fa5"};
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const pct = v => v == null ? '-' : (+v).toFixed(2);
const net = v => v == null ? '-' : `<span class="${v>0?'pos':v<0?'neg':''}">${v>0?'+':''}${(+v).toFixed(2)}</span>`;
const order = Object.keys(COLORS);
const cats = ['全部', ...[...new Set(DATA.funds.map(f => f.asset || '其他'))].sort((a,b)=>(order.indexOf(a)+99)%99-(order.indexOf(b)+99)%99)];
let cat = '全部';
const catBox = document.querySelector('#cats');
for (const c of cats){
  const b = document.createElement('button'); b.textContent = c; b.setAttribute('aria-pressed', c===cat);
  b.onclick = () => { cat = c; catBox.querySelectorAll('button').forEach(x => x.setAttribute('aria-pressed', x===b)); render(); };
  catBox.appendChild(b);
}
function detail(f){
  let h = (f.old ? `<p><span class="old">這次未取得完整資料，部分內容沿用 ${esc(f.old)} 的版本</span></p>` : '') + '<div class="grid">';
  for (const b of f.blocks){
    h += `<div class="dv"><h3>${esc(b.type)} <small>${esc(b.date||'')}</small></h3><table><tr><th>項目</th><th>本基金</th><th>參考指標</th><th>加減碼</th></tr>`;
    for (const r of b.rows) h += `<tr><td>${esc(r[0])}</td><td>${pct(r[1])}</td><td>${pct(r[2])}</td><td>${net(r[3])}</td></tr>`;
    h += '</table></div>';
  }
  if (f.top.rows.length){
    h += `<div class="dv"><h3>前十大持股 <small>${esc(f.top.date||'')}</small></h3><table><tr><th>名稱</th><th>比重</th></tr>`;
    for (const r of f.top.rows) h += `<tr><td>${esc(r[0])}</td><td>${pct(r[1])}</td></tr>`;
    h += '</table></div>';
  }
  h += '</div>';
  if (f.url) h += `<p class="note"><a href="${esc(f.url)}" target="_blank" rel="noopener">在 BlackRock 網站開啟 ↗</a></p>`;
  return h;
}
function render(){
  const q = document.querySelector('#q').value.trim().toLowerCase();
  const list = DATA.funds.filter(f => (cat==='全部' || (f.asset||'其他')===cat) && (!q || (f.id+' '+(f.name||'')).toLowerCase().includes(q)))
    .sort((a,b) => ((order.indexOf(a.asset)+99)%99 - (order.indexOf(b.asset)+99)%99) || String(a.name).localeCompare(String(b.name),'zh-Hant'));
  document.querySelector('#cnt').textContent = `${cat==='全部'?'全部基金':cat}　${list.length} 檔`;
  const tb = document.querySelector('#t tbody'); tb.innerHTML = '';
  let i = 0, cell;
  while (i < list.length){
    let j = i; while (j < list.length && list[j].asset === list[i].asset) j++;
    list.slice(i, j).forEach((f, k) => {
      const tr = document.createElement('tr'); tr.className = 'r';
      tr.innerHTML = (k===0 ? `<td class="cat" rowspan="${j-i}" style="background:${COLORS[f.asset]||'#666'}">${esc(f.asset||'其他')}</td>` : '') +
        `<td><span class="x"></span><span class="nm">${esc(f.name)}</span></td><td>${esc(f.cls)}</td><td>${esc(f.id)}</td><td style="color:var(--sub);font-size:14px">${esc(f.blocks.map(b=>b.type).join('、'))}</td>`;
      if (k===0) cell = tr.querySelector('.cat');
      const own = cell;  // 展開時類別格要跟著加高，否則同類別最後幾檔會往左錯位
      tr.onclick = () => {
        const nx = tr.nextElementSibling;
        if (nx && nx.classList.contains('d')) { nx.remove(); own.rowSpan--; tr.classList.remove('open'); return; }
        const d = document.createElement('tr'); d.className = 'd';
        d.innerHTML = `<td colspan="4">${detail(f)}</td>`; tr.after(d); own.rowSpan++; tr.classList.add('open'); track('fund:' + f.id);
      };
      tb.appendChild(tr);
    });
    i = j;
  }
}
// 人數與用量回報：只送隨機編號、是否手機、各項目的點擊次數；兩個網站各有一份相同的，要改請一起改
const usage=(url,site,show)=>{let id='',ev={},t0=0;if(!url)return()=>{};
 try{id=localStorage.getItem('brfund-id');if(!/^[0-9a-f]{32}$/.test(id||'')){id=[...crypto.getRandomValues(new Uint8Array(16))].map(b=>b.toString(16).padStart(2,'0')).join('');localStorage.setItem('brfund-id',id)}}catch(e){id=''}
 if(!id)return()=>{};
 const body=()=>{const b=JSON.stringify({id,site,m:+matchMedia('(pointer:coarse)').matches,ev});ev={};return b};
 const beat=async()=>{if(document.hidden||Date.now()-t0<55000)return;t0=Date.now();const sent={...ev};try{const r=await fetch(url,{method:'POST',body:body()});if(!r.ok)throw 0;show(await r.json())}catch(e){for(const k in sent)ev[k]=(ev[k]||0)+sent[k];show(null)}};
 beat();setInterval(beat,60000);
 document.addEventListener('visibilitychange',()=>{if(document.hidden){if(Object.keys(ev).length)navigator.sendBeacon(url,body())}else beat()});
 return k=>{ev[k]=(ev[k]||0)+1}};
const useBox = document.querySelector('#use'), useNote = document.querySelector('#usen');
const track = usage(DATA.counter, 'portfolio', j => { if (j) useBox.textContent = `目前線上 ${j.online} 人・累計 ${j.total} 人・${j.visits} 人次`; useBox.hidden = useNote.hidden = !j; });
document.querySelectorAll('.bar a[download]').forEach(a => a.addEventListener('click', () => track(a.href.endsWith('.zip') ? 'act:csv' : 'act:xlsx')));
const menuBox = document.querySelector('#menu');
// 選單：點外面或按 Esc 收起
document.addEventListener('click',e=>{if(!menuBox.contains(e.target))menuBox.open=false});
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&menuBox.open){menuBox.open=false;menuBox.querySelector('summary').focus()}});
document.querySelector('#q').oninput = render;
render();
</script>
</body></html>
"""


def main(data_dir: Path, site_dir: Path) -> int:
    runs_file = data_dir / "runs.json"
    runs = json.loads(runs_file.read_text("utf-8")) if runs_file.exists() else []
    if site_dir.exists():
        shutil.rmtree(site_dir)
    (site_dir / "data").mkdir(parents=True)
    (site_dir / ".nojekyll").write_text("")

    for r in runs:
        for name in (r["xlsx"], r.get("csv_zip")):
            if name and (data_dir / name).exists():
                shutil.copy2(data_dir / name, site_dir / "data" / name)

    e = html.escape
    if runs:
        latest = runs[0]
        data = load_latest(data_dir, latest)
        filled = fill_from_older(data, data_dir, runs)
        if filled:
            print(f"{filled} 檔用較早的版本補上")
        buttons = (f'<a class="b dark" href="data/{e(latest["xlsx"])}" download>下載 Excel</a>'
                   + (f'<a class="b" href="data/{e(latest["csv_zip"])}" download>下載 CSV</a>' if latest.get("csv_zip") else ""))
        failed = f"本次有 {latest['funds_failed']} 檔抓取失敗，詳見 Excel 的 errors 工作表。" if latest.get("funds_failed") else ""
        history = "".join(
            f'<tr><td>{e(r["date"])}</td><td>{r["funds_ok"]}</td><td>{r["funds_failed"]}</td>'
            f'<td><a href="data/{e(r["xlsx"])}" download>{e(r["xlsx"])}</a></td>'
            f'<td>{f"""<a href="data/{e(r["csv_zip"])}" download>zip</a>""" if r.get("csv_zip") else ""}</td></tr>'
            for r in runs)
        try:
            run = datetime.fromisoformat(latest["updated_at"]).astimezone(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M")
        except (KeyError, ValueError):
            run = latest["date"]
        asof = max((b["date"] for f in data["funds"] for b in f["blocks"] if b["date"]), default="-")
    else:
        data, failed, history, run, asof = {"funds": []}, "", "", "-", "-"
        buttons = '<span class="note">尚無資料，請到 Actions 執行一次。</span>'

    health_file = data_dir / "health.json"
    problems = json.loads(health_file.read_text("utf-8"))["problems"] if health_file.exists() else []
    status = "".join(f'<span class="old">最近一次更新未採用：{e(p["why"])}</span><br>' for p in problems)
    scope = runs[0].get("classes", "A2 USD") if runs else "A2 USD"
    data["counter"] = config.COUNTER_URL
    data["status"] = {"run": run if len(run) == 16 else "", "max": config.MAX_AGE_DAYS, "problem": bool(problems)}
    page = (PAGE.replace("__QUERY_URL__", e(config.QUERY_URL))
            .replace("__SCOPE__", e("全部級別" if scope == "all" else f"{scope} 級別")).replace("__STATUS__", status)
            .replace("__RUN__", e(run)).replace("__ASOF__", e(str(asof))).replace("__FAILED__", e(failed))
            .replace("__BUTTONS__", buttons).replace("__HISTORY__", history)
            .replace("__DATA__", json.dumps(data, ensure_ascii=False, default=str).replace("</", "<\\/")))
    (site_dir / "index.html").write_text(page, "utf-8")
    # 給使用統計頁（在 fund-query）把基金 ID 換成名稱
    (site_dir / "funds.json").write_text(json.dumps({f["id"]: f["name"] for f in data["funds"]}, ensure_ascii=False) + "\n", "utf-8")
    # 給另一個網站監看用：太久沒更新時，由對方的「互相監看」開 Issue
    checked = json.loads(health_file.read_text("utf-8"))["checked"] if health_file.exists() else run
    (site_dir / "health.json").write_text(json.dumps({"checked": checked, "max_age_days": config.MAX_AGE_DAYS, "peer": config.QUERY_URL}) + "\n", "utf-8")
    print(f"網站已產生：{site_dir}/index.html（{len(data['funds'])} 檔基金、{len(runs)} 個版本）")
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), Path(sys.argv[2])))
