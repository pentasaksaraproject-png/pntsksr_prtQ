#!/usr/bin/env python3
"""Cadangan bila IDX gagal: ambil ringkasan keuangan tahunan dari carisaham.com (halaman /emiten/profile/KODE).

Versi folder carisaham: sumber utama. Bawaan folder ini: menimpa; pakai --fill-only untuk hanya mengisi yang kosong.
Satuan: miliar rupiah. Tabel di halaman: Pendapatan, Laba bersih, EPS, Modal, Utang, Arus kas operasi, ROE, DPS (2021..2026 Anlz).
Struktur HTML halaman belum terverifikasi dari sisi pembuat; parser membaca teks per baris dan bisa perlu disesuaikan.
"""
import json, os, random, re, sys, time, datetime as dt
from curl_cffi import requests

HERE = os.path.dirname(os.path.abspath(__file__))
FIN = os.path.join(HERE, "fin.json")
S = requests.Session(impersonate="chrome")
YEARS = [2021, 2022, 2023, 2024, 2025, 2026]
LABELS = {"rev": r"pendapatan", "ni": r"laba bersih", "eps": r"eps", "eq": r"modal(?: \(equity\))?", "debt": r"utang",
          "cfo": r"arus kas operasi", "roe": r"roe", "dps": r"dps"}
UNIT = {"T": 1000.0, "M": 1.0, "B": 1.0, "JT": 0.001, "RB": 1e-6}


def val(tok):
    """'80,1 T' / '31,4T' / '15,5%' / '255,04' -> angka (miliar untuk berunit)."""
    t = tok.strip().replace("Rp", "").replace("\u00a0", " ").strip()
    m = re.fullmatch(r"(-?)\(?([\d.]*\d(?:,\d+)?)\)?\s*(T|M|B|Jt|jt|Rb|rb|%)?", t)
    if not m:
        return "x"
    n = m.group(2)
    n = n.replace(".", "").replace(",", ".") if "," in n else (n.replace(".", "") if re.fullmatch(r"\d{1,3}(\.\d{3})+", n) else n)
    x = float(n) * (-1 if m.group(1) else 1)
    u = (m.group(3) or "").upper()
    return x * UNIT[u] if u in UNIT else x


def cells(html):
    rows = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.S | re.I):
        c = [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", x)).strip() for x in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, re.S | re.I)]
        if c:
            rows.append(c)
    return rows


def parse(html):
    out = {}
    for c in cells(html):
        for k, pat in LABELS.items():
            if k not in out and re.fullmatch(pat, c[0].strip().lower()) and len(c) >= 7:
                v = [val(x) for x in c[1:]]
                v = [None if x == "x" else x for x in v]
                if sum(x is not None for x in v) >= 3:
                    out[k] = v[-6:] if len(v) >= 6 else None
    txt = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))
    for k, pat in (("per", r"PER[: ]+([\d.,]+)\s*x"), ("pbv", r"PBV[: ]+([\d.,]+)\s*x"), ("price", r"Harga[: ]+Rp\s*([\d.]+)")):
        m = re.search(pat, txt)
        if m:
            x = val(m.group(1))
            if x != "x":
                out[k] = x
    return out


def fetch(code):
    for k in range(3):
        try:
            r = S.get(f"https://carisaham.com/emiten/profile/{code}", timeout=45)
            if r.status_code == 200:
                return parse(r.text)
            print(f"  HTTP {r.status_code} {code}")
        except Exception as e:
            print(f"  error {code}: {type(e).__name__}")
        time.sleep(3 * (k + 1))
    return None


def merge(d, p, force):
    n = 0
    d = d or {k: [None] * 6 for k in ("rev", "ni", "cfo", "roe", "npm")}
    def put(key, arr, scale=1.0):
        nonlocal n
        d.setdefault(key, [None] * 6)
        for i in range(6):
            if arr and arr[i] is not None and (force or d[key][i] is None):
                d[key][i] = round(arr[i] * scale, 2); n += 1
    put("rev", p.get("rev")); put("ni", p.get("ni")); put("cfo", p.get("cfo")); put("roe", p.get("roe")); put("dps", p.get("dps"))
    for i in range(6):
        if d["npm"][i] is None and d["rev"][i] and d["ni"][i] is not None:
            d["npm"][i] = round(d["ni"][i] / d["rev"][i] * 100, 2)
    if p.get("eq") and p.get("debt") and p["eq"][5] and p["debt"][5] is not None and (force or "der" not in d):
        d["der"] = round(p["debt"][5] / p["eq"][5], 2)
    if p.get("eps") and p["eps"][5] is not None and p["eps"][5] > 0 and (force or "eps" not in d):
        d["eps"] = round(p["eps"][5], 2)
    if p.get("price") and p.get("pbv") and p["pbv"] > 0 and (force or "bvps" not in d):
        d["bvps"] = round(p["price"] / p["pbv"], 2)
    for k in ("price", "per", "pbv"):  # harga dan rasio terbaru dari halaman profil, dipakai app untuk emiten yang belum ada di daftar Pasar
        v = p.get(k)
        if isinstance(v, (int, float)) and v > 0:
            d[k] = round(v, 2)
    if d.get("roe") and d["roe"][5] is not None and d["roe"][5] > 0 and (force or "roeNow" not in d):
        d["roeNow"] = d["roe"][5]
    return d, n


def main():
    force = "--fill-only" not in sys.argv  # bawaan: timpa dengan data sumber ini
    args = [a.upper() for a in sys.argv[1:] if not a.startswith("--")]
    fin = json.load(open(FIN, encoding="utf-8")) if os.path.exists(FIN) else {"asof": "", "d": {}}
    codes = [l.strip().upper() for l in open(os.path.join(HERE, "tickers.txt"), encoding="utf-8") if l.strip() and not l.startswith("#")]
    if args:
        codes = [c for c in codes if c in args]
    ok = tot = 0
    for i, c in enumerate(codes):
        if ok and i % 20 == 0:  # simpan berkala supaya kerja tidak hilang bila proses dihentikan
            json.dump(fin, open(FIN, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"), sort_keys=True)
        p = fetch(c)
        if p and p.get("ni"):
            try:
                d, n = merge(fin["d"].get(c), p, force)
            except Exception as e:  # satu emiten rusak tidak boleh menggagalkan semuanya
                print(c, "gagal digabung:", type(e).__name__, e)
                continue
            fin["d"][c] = d; tot += n; ok += 1
            print(c, "terisi", n)
        else:
            print(c, "tidak terbaca")
        time.sleep(random.uniform(1.0, 2.2))
    if ok:  # tanggal hanya maju bila ada data yang benar-benar berhasil diambil
        fin["asof"] = dt.date.today().isoformat()
    json.dump(fin, open(FIN, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    print(f"Selesai: {ok}/{len(codes)} emiten terbaca, {tot} angka terisi")
    if codes and ok == 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
