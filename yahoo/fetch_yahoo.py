#!/usr/bin/env python3
"""Laporan keuangan tahunan DAN kuartalan dari Yahoo Finance (fundamentals-timeseries) ke fin.json.

Dipakai karena IDX (Cloudflare) menolak server GitHub dengan HTTP 403. Yahoo biasanya bisa dijangkau.
Satu permintaan per emiten mengambil: pendapatan, laba bersih, arus kas operasi, laba usaha, kas, total utang,
total aset, total liabilitas, ekuitas, jumlah saham. Satuan hasil: miliar rupiah (USD dikonversi dengan kurs FX).
Angka lama di fin.json tidak dihapus; hanya yang berhasil dibaca yang diganti.
"""
import json, os, random, sys, time, datetime as dt
from curl_cffi import requests

HERE = os.path.dirname(os.path.abspath(__file__))
FIN = os.path.join(HERE, "fin.json")
S = requests.Session(impersonate="chrome")
YEARS = [2021, 2022, 2023, 2024, 2025, 2026]
FX = {2021: 14300, 2022: 14850, 2023: 15250, 2024: 15900, 2025: 16400, 2026: 17000}
ITEMS = {"rev": "TotalRevenue", "ni": "NetIncomeCommonStockholders", "ni2": "NetIncome", "cfo": "OperatingCashFlow",
         "ebit": "OperatingIncome", "cash": "CashAndCashEquivalents", "debt": "TotalDebt", "assets": "TotalAssets",
         "liab": "TotalLiabilitiesNetMinorityInterest", "eq": "StockholdersEquity", "sh": "OrdinarySharesNumber", "ebitda": "EBITDA"}
FLOW = ("rev", "ni", "ni2", "cfo", "ebit", "ebitda")


def fetch(code):
    types = ",".join(p + v for p in ("annual", "quarterly") for v in ITEMS.values())
    url = f"https://query1.finance.yahoo.com/ws/fundamentals-timeseries/v1/finance/timeseries/{code}.JK"
    now = int(time.time())
    for k in range(3):
        try:
            r = S.get(url, params={"symbol": code + ".JK", "type": types, "merge": "false", "period1": now - 6 * 365 * 86400, "period2": now + 86400}, timeout=40)
            if r.status_code == 200:
                return r.json()
            print(f"  HTTP {r.status_code} {code}")
            if r.status_code in (403, 429):
                return None
        except Exception as e:
            print(f"  error {code}: {type(e).__name__}")
        time.sleep(3 * (k + 1))
    return None


def price(code):
    """Harga terakhir (meta chart v8). Dipakai app untuk emiten yang belum ada di daftar Pasar-nya."""
    try:
        r = S.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{code}.JK", params={"range": "5d", "interval": "1d"}, timeout=30)
        if r.status_code == 200:
            m = ((r.json().get("chart") or {}).get("result") or [{}])[0].get("meta") or {}
            p = m.get("regularMarketPrice")
            if isinstance(p, (int, float)) and p > 0:
                return round(float(p), 2)
    except Exception as e:
        print(f"  harga {code}: {type(e).__name__}")
    return None


def series(j):
    """-> {('annual'|'quarterly', kunci): {tanggal: (nilai, periodType, mata uang)}}"""
    out = {}
    for res in ((j or {}).get("timeseries", {}).get("result") or []):
        for name, arr in res.items():
            if name in ("meta", "timestamp") or not isinstance(arr, list):
                continue
            kind = "annual" if name.startswith("annual") else "quarterly" if name.startswith("quarterly") else None
            if not kind:
                continue
            base = name[len(kind):]
            key = next((k for k, v in ITEMS.items() if v == base), None)
            if not key:
                continue
            d = out.setdefault((kind, key), {})
            for e in arr:
                if not e or not isinstance(e.get("reportedValue"), dict):
                    continue
                raw = e["reportedValue"].get("raw")
                if isinstance(raw, (int, float)):
                    d[e.get("asOfDate")] = (float(raw), e.get("periodType"), e.get("currencyCode") or "IDR")
    return out


def bn(v, cur, year):
    return round(v * (FX.get(year, 17000) if cur == "USD" else 1) / 1e9, 2)


def pick(s, kind, key, alt=None):
    d = dict(s.get((kind, key), {}))
    if alt:
        for k, v in s.get((kind, alt), {}).items():
            d.setdefault(k, v)
    return d


def build(old, s):
    d = json.loads(json.dumps(old)) if old else {}
    for k in ("rev", "ni", "cfo", "roe", "npm"):
        d.setdefault(k, [None] * 6)
    n = 0
    A = {k: pick(s, "annual", k, "ni2" if k == "ni" else None) for k in ("rev", "ni", "cfo", "eq", "liab", "sh")}
    for kk in ("rev", "ni", "cfo"):
        for date, (v, pt, cur) in A[kk].items():
            y = int(date[:4]) if date else 0
            if y in YEARS and pt in ("12M", None):
                d[kk][YEARS.index(y)] = bn(v, cur, y); n += 1
    for i, y in enumerate(YEARS):
        eq = next((bn(v, c, y) for dte, (v, pt, c) in A["eq"].items() if dte and int(dte[:4]) == y), None)
        if d["ni"][i] is not None and eq and eq > 0:
            d["roe"][i] = round(d["ni"][i] / eq * 100, 2)
        if d["ni"][i] is not None and d["rev"][i]:
            d["npm"][i] = round(d["ni"][i] / d["rev"][i] * 100, 2)
    # kuartal murni (3M) -> daftar q
    Q = {k: pick(s, "quarterly", k, "ni2" if k == "ni" else None) for k in ITEMS if k != "ni2"}
    dates = sorted({x for k in Q for x in Q[k] if x})[-10:]
    qs = []
    for date in dates:
        y, m = int(date[:4]), int(date[5:7])
        if m not in (3, 6, 9, 12):
            continue
        row = {"p": f"{y}Q{m // 3}"}
        for k in ITEMS:
            if k == "ni2":
                continue
            e = Q[k].get(date)
            if not e:
                continue
            if k in FLOW and e[1] not in ("3M", None):
                continue
            row[{"debt": "debt", "eq": "eq", "sh": "sh"}.get(k, k)] = bn(e[0], e[2], y) if k != "sh" else e[0]
        if len(row) > 1:
            qs.append(row)
    if qs:
        old_q = {x["p"]: x for x in d.get("q", [])}
        old_q.update({x["p"]: x for x in qs})
        d["q"] = [old_q[k] for k in sorted(old_q)][-10:]
        n += len(qs)
        last = d["q"][-1]
        for k in ("cash", "debt", "assets"):
            if last.get(k) is not None:
                d[k] = last[k]
        # 2026: setahunkan dari kuartal 2026 yang ada
        q26 = [x for x in d["q"] if x["p"].startswith("2026")]
        if q26:
            f = 4.0 / len(q26)
            for kk in ("rev", "ni", "cfo"):
                vals = [x.get(kk) for x in q26]
                if all(v is not None for v in vals):
                    d[kk][5] = round(sum(vals) * f, 2)
            if d["ni"][5] is not None and last.get("eq") and last["eq"] > 0:
                d["roe"][5] = round(d["ni"][5] / last["eq"] * 100, 2); d["roeNow"] = d["roe"][5]
            if d["ni"][5] is not None and d["rev"][5]:
                d["npm"][5] = round(d["ni"][5] / d["rev"][5] * 100, 2)
        if last.get("liab") is not None and last.get("eq") and last["eq"] > 0:
            d["der"] = round(last["liab"] / last["eq"], 2)
        if last.get("sh") and last["sh"] > 1e7:
            sh = last["sh"]
            if last.get("eq"):
                d["bvps"] = round(last["eq"] * 1e9 / sh, 2)
            ttm = [x.get("ni") for x in d["q"][-4:]]
            if len(ttm) == 4 and all(v is not None for v in ttm) and sum(ttm) > 0:
                d["eps"] = round(sum(ttm) * 1e9 / sh, 2)
        for x in d["q"]:
            x.pop("sh", None)
    # EBITDA 12 bulan: 4 kuartal terakhir, bila belum lengkap pakai tahunan terbaru
    q4 = [x.get("ebitda") for x in d.get("q", [])[-4:]]
    ann = pick(s, "annual", "ebitda")
    if len(q4) == 4 and all(v is not None for v in q4):
        d["ebitda"] = round(sum(q4), 2)
    elif ann:
        date = max(k for k in ann if k)
        v, _, cur = ann[date]
        d["ebitda"] = bn(v, cur, int(date[:4]))
    return d, n


def main():
    fin = json.load(open(FIN, encoding="utf-8")) if os.path.exists(FIN) else {"asof": "", "d": {}}
    codes = [l.strip().upper() for l in open(os.path.join(HERE, "tickers.txt"), encoding="utf-8") if l.strip() and not l.startswith("#")]
    only = [a.upper() for a in sys.argv[1:]]
    if only:
        codes = [c for c in codes if c in only]
    ok = blocked = 0
    for i, c in enumerate(codes):
        if ok and i % 20 == 0:  # simpan berkala supaya kerja tidak hilang bila proses dihentikan
            json.dump(fin, open(FIN, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"), sort_keys=True)
        j = fetch(c)
        if j is None:
            blocked += 1
            if blocked >= 5 and ok == 0:
                print("Yahoo menolak berulang kali (403/429). Berhenti supaya tidak membuang waktu.")
                break
            continue
        try:
            d, n = build(fin["d"].get(c), series(j))
        except Exception as e:
            print(c, "gagal diproses:", type(e).__name__, e); continue
        if n:
            px = price(c)
            if px:
                d["price"] = px
            fin["d"][c] = d; ok += 1; print(c, "terisi", n, "harga", px)
        else:
            print(c, "tidak ada data")
        time.sleep(random.uniform(0.7, 1.6))
    if ok:
        fin["asof"] = dt.date.today().isoformat()
        fin["src"] = "Yahoo Finance fundamentals-timeseries"
        json.dump(fin, open(FIN, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    print(f"Selesai: {ok}/{len(codes)} emiten terisi")
    if codes and ok == 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
