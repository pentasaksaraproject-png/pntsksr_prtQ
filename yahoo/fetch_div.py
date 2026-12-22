#!/usr/bin/env python3
"""Riwayat dividen dari Yahoo Finance (chart v8) ke div.json: {"d":{KODE:[[ex,dps,bayar,cum]]}}.

Yahoo hanya memberi tanggal ex dan nilai. Entri lama (mis. dari sahamidx) tidak ditimpa.
"""
import datetime as dt, json, os, random, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "div.json")
WIB = dt.timezone(dt.timedelta(hours=7))


def merge(old, events):
    rows = list(old)
    for e in events:
        ex = dt.datetime.fromtimestamp(e["date"], WIB).date()
        if any(abs((dt.date.fromisoformat(r[0]) - ex).days) <= 6 for r in old):
            continue
        rows.append([ex.isoformat(), round(float(e["amount"]), 4), "", ""])
    return sorted(rows)


def main():
    from curl_cffi import requests
    s = requests.Session(impersonate="chrome")
    j = json.load(open(OUT, encoding="utf-8")) if os.path.exists(OUT) else {"asof": "", "d": {}}
    with open(os.path.join(HERE, "tickers.txt"), encoding="utf-8") as fh:
        codes = [l.strip().upper() for l in fh if l.strip() and not l.startswith("#")]
    ok = blocked = 0

    def save():
        j["asof"] = dt.date.today().isoformat()
        with open(OUT, "w", encoding="utf-8") as fh:
            json.dump(j, fh, separators=(",", ":"), sort_keys=True)

    for i, c in enumerate(codes):
        try:
            r = s.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{c}.JK",
                      params={"range": "10y", "interval": "1mo", "events": "div"}, timeout=30)
            if r.status_code in (403, 429):
                blocked += 1
                print(c, "HTTP", r.status_code)
                if blocked >= 5 and ok == 0:
                    break
                time.sleep(10)
                continue
            if r.status_code == 200:
                res = ((r.json().get("chart") or {}).get("result") or [{}])[0]
                ev = ((res.get("events") or {}).get("dividends") or {}).values()
                rows = merge(j["d"].get(c, []), ev)
                if rows:
                    j["d"][c] = rows
                ok += 1
        except Exception as e:
            print(c, "error:", type(e).__name__)
        if ok and i % 50 == 49:
            save()
        time.sleep(random.uniform(0.3, 0.8))
    if ok:
        save()
    print(f"Selesai: {ok}/{len(codes)} emiten dibaca")
    if codes and not ok:
        sys.exit(1)


if __name__ == "__main__":
    main()
