#!/usr/bin/env python3
"""Mengambil jadwal dividen (kode, nilai, CUM date, PAY date) dari sahamidx.com dan menggabungkannya ke div.json.

Halaman: https://www.new.sahamidx.com/?/deviden  (tabel HTML: Name | Nilai | CUM Date | PAY Date).
Tanggal di situs berformat "30-Dec-2026"; nama bulan Indonesia ("Des", "Agu", "Mei", "Okt") dan format
numerik (30/12/2026, 2026-12-30) juga dibaca.

Ex date = hari bursa berikutnya setelah CUM, dengan melewati Sabtu/Minggu dan libur bursa (holidays.txt).
Format entri div.json: [ex, dps, pay, cum].

Pengaman terhadap salah baca:
- kolom dicari dari baris judul tabel, bukan diasumsikan urutannya;
- angka format Indonesia (1.250,5) dan Inggris (1,250.5) dibaca benar; angka ambigu (1.250) dicocokkan dengan DPS terakhir;
- baris yang tidak masuk akal (DPS <= 0, bayar sebelum cum, tanggal jauh) dilewati dan DILAPORKAN, bukan ditelan diam-diam;
- hanya emiten di tickers.txt yang disimpan (pakai --all untuk semua);
- div.json ditulis atomik dan data lama tidak dihapus.

Pemakaian:  python fetch_sahamidx.py [--all] [--file halaman.html] [--dry-run]
"""
import argparse, html as htmllib, json, math, os, re, sys, time, datetime as dt

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "div.json")
URL = "https://www.new.sahamidx.com/?/deviden"
MON = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "mei": 5, "jun": 6, "jul": 7, "aug": 8, "agu": 8,
       "ags": 8, "agt": 8, "sep": 9, "oct": 10, "okt": 10, "nov": 11, "nop": 11, "dec": 12, "des": 12}
HEAD = {"code": ("name", "kode", "emiten", "saham"), "dps": ("nilai", "dividen", "deviden", "value"),
        "cum": ("cum",), "pay": ("pay", "bayar")}


def readf(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


# ---------- pembacaan nilai ----------
def pdate(s):
    s = re.sub(r"\s+", " ", (s or "").replace("\xa0", " ")).strip()
    m = re.fullmatch(r"(\d{1,2})[-/ .]([A-Za-z]{3,})\.?[-/ .,]+(\d{4})", s)
    try:
        if m:
            mon = MON.get(m.group(2)[:3].lower())
            return dt.date(int(m.group(3)), mon, int(m.group(1))) if mon else None
        m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", s)
        if m:
            return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        m = re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", s)  # hari dulu (format Indonesia)
        if m:
            return dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    except ValueError:
        return None
    return None


def pnum(s, ref=None):
    """Angka -> float. Mengembalikan None bila tidak terbaca. ref = DPS terakhir yang diketahui (untuk angka ambigu)."""
    s = re.sub(r"[^\d.,]", "", s or "")
    if not re.search(r"\d", s):
        return None
    try:
        if "." in s and "," in s:
            dec = "," if s.rfind(",") > s.rfind(".") else "."
            ths = "." if dec == "," else ","
            return float(s.replace(ths, "").replace(dec, "."))
        sep = "," if "," in s else "." if "." in s else None
        if sep is None:
            return float(s)
        parts = s.split(sep)
        if len(parts) > 2:  # 1.250.000 -> pemisah ribuan
            return float("".join(parts))
        a, b = parts
        if len(b) == 3 and a not in ("", "0"):  # "1.250": ribuan atau desimal?
            thou, dec = float(a + b), float(a + "." + b)
            if ref and ref > 0:
                return min((thou, dec), key=lambda v: abs(math.log(v / ref)))
            return dec if sep == "." else thou  # situs memakai titik sebagai desimal; koma = ribuan
        return float((a or "0") + "." + b)
    except ValueError:
        return None


def clean(x):
    return re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", " ", x)).replace("\xa0", " ")).strip()


def parse(html, ref=None):
    """-> (rows, warnings). rows = [(kode, dps, cum, pay)]. ref(kode) -> DPS terakhir atau None."""
    cols, rows, warn, seen = None, [], [], set()
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.S | re.I):
        c = [clean(x) for x in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, re.S | re.I)]
        low = [x.lower() for x in c]
        if any("cum" in x for x in low) and any(("pay" in x or "bayar" in x) for x in low):
            cols = {}
            for i, x in enumerate(low):
                for f, keys in HEAD.items():
                    if f not in cols and any(k in x for k in keys):
                        cols[f] = i
                        break
            if len(cols) < 4:
                warn.append(f"judul tabel tidak lengkap ({cols}); memakai urutan standar")
                cols = None
            continue
        if len(c) < 4:
            continue
        idx = cols or {"code": 0, "dps": 1, "cum": 2, "pay": 3}
        if max(idx.values()) >= len(c):
            continue
        m = re.match(r"([A-Za-z]{4})\b", c[idx["code"]])
        if not m or not m.group(1).isupper():
            continue
        code = m.group(1)
        dps = pnum(c[idx["dps"]], ref(code) if ref else None)
        cum, pay = pdate(c[idx["cum"]]), pdate(c[idx["pay"]])
        why = None
        if dps is None or not (0 < dps < 100000):
            why = f"nilai tidak terbaca/tidak wajar: {c[idx['dps']]!r}"
        elif cum is None:
            why = f"CUM date tidak terbaca: {c[idx['cum']]!r}"
        elif pay is None:
            why = f"PAY date tidak terbaca: {c[idx['pay']]!r}"
        elif pay < cum or (pay - cum).days > 120:
            why = f"PAY ({pay}) tidak masuk akal terhadap CUM ({cum})"
        elif abs((cum - dt.date.today()).days) > 800:
            why = f"CUM date {cum} terlalu jauh dari hari ini"
        if why:
            warn.append(f"{code}: baris dilewati, {why}")
            continue
        if (code, cum) in seen:
            warn.append(f"{code}: baris ganda untuk CUM {cum} dilewati")
            continue
        seen.add((code, cum))
        rows.append((code, round(dps, 4), cum, pay))
    return rows, warn


# ---------- kalender bursa ----------
def load_holidays(path=os.path.join(HERE, "holidays.txt")):
    hol, cover = set(), None
    if os.path.exists(path):
        for line in readf(path).splitlines():
            m = re.match(r"\s*#\s*cakupan:\s*(\S+)\s+s/d\s+(\S+)", line)
            if m:
                cover = (dt.date.fromisoformat(m.group(1)), dt.date.fromisoformat(m.group(2)))
            m = re.match(r"\s*(\d{4}-\d{2}-\d{2})\b", line)
            if m:
                hol.add(dt.date.fromisoformat(m.group(1)))
    return hol, cover


def nextbiz(d, hol=()):
    d += dt.timedelta(days=1)
    while d.weekday() >= 5 or d in hol:
        d += dt.timedelta(days=1)
    return d


# ---------- penggabungan ----------
def last_dps(j, code):
    rows = j["d"].get(code) or []
    return rows[-1][1] if rows else None


def merge(j, rows, hol, cover, codes=None):
    warn, n = [], 0
    for code, dps, cum, pay in rows:
        if codes is not None and code not in codes:
            continue
        ex = nextbiz(cum, hol)
        if cover and not (cover[0] <= ex <= cover[1]):
            warn.append(f"{code}: ex {ex} di luar cakupan holidays.txt {cover[0]}..{cover[1]}; tanggal ex mungkin meleset")
        cur = []
        for r in j["d"].get(code, []):
            same_event = len(r) >= 4 and r[3] == cum.isoformat()  # entri sahamidx lama untuk acara yang sama
            near_dup = abs((dt.date.fromisoformat(r[0]) - ex).days) <= 6 and math.isclose(r[1], dps, rel_tol=0.2)
            if not (same_event or near_dup):
                cur.append(r)
        if pay <= ex:  # cair paling cepat setelah recording date; tanggal ini salah di sumber
            warn.append(f"{code}: tanggal bayar {pay} tidak mungkin (ex {ex}); dikosongkan")
        cur.append([ex.isoformat(), dps, pay.isoformat() if pay > ex else "", cum.isoformat()])
        j["d"][code] = sorted(cur)
        n += 1
        print(f"  {code} dps={dps:g} cum={cum} ex={ex} bayar={pay}")
    return n, warn


def read_codes():
    p = os.path.join(HERE, "tickers.txt")
    if not os.path.exists(p):
        return None
    return {l.strip().upper() for l in readf(p).splitlines() if l.strip() and not l.startswith("#")} or None


URLS = [URL, "https://www.sahamidx.com/?/deviden", "https://new.sahamidx.com/?/deviden"]


def diag(r):
    """Ringkasan respons untuk log: status, ukuran, judul, dan tanda penghalang bot."""
    t = r.text or ""
    title = re.search(r"<title[^>]*>(.*?)</title>", t, re.S | re.I)
    flags = [k for k in ("cloudflare", "just a moment", "captcha", "access denied", "enable javascript", "<noscript")
             if k in t.lower()]
    return (f"HTTP {r.status_code}, {len(t)} byte, judul={clean(title.group(1))[:80]!r}, "
            f"tabel={len(re.findall(r'<table', t, re.I))}, tanda={flags or '-'}")


def download():
    from curl_cffi import requests  # impor di sini agar uji coba tidak butuh curl_cffi
    err = None
    for url in URLS:
        for imp in ("chrome", "safari", "firefox"):
            try:
                r = requests.get(url, impersonate=imp, timeout=45, headers={"Accept-Language": "id,en;q=0.8"})
                print(f"  {url} [{imp}]: {diag(r)}")
                if r.status_code == 200 and re.search(r"<table", r.text, re.I):
                    return r.text
                err = f"HTTP {r.status_code}" if r.status_code != 200 else "halaman tidak memuat tabel"
            except Exception as e:
                err = type(e).__name__
                print(f"  {url} [{imp}]: gagal {err}")
            time.sleep(2)
    raise SystemExit(f"Gagal mengunduh jadwal dividen dari semua alamat: {err}")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true", help="simpan semua emiten, bukan hanya yang ada di tickers.txt")
    ap.add_argument("--file", help="baca HTML dari file (untuk uji coba)")
    ap.add_argument("--dry-run", action="store_true", help="tampilkan saja, jangan tulis div.json")
    a = ap.parse_args(argv)
    html = readf(a.file) if a.file else download()
    j = json.loads(readf(OUT)) if os.path.exists(OUT) else {"asof": "", "d": {}}
    j.setdefault("d", {})
    rows, warn = parse(html, lambda c: last_dps(j, c))
    print(f"{len(rows)} baris dibaca")
    hol, cover = load_holidays()
    if not cover:
        warn.append("holidays.txt tidak ditemukan atau tanpa baris cakupan; tanggal ex hanya melewati akhir pekan")
    codes = None if a.all else read_codes()
    n, w2 = merge(j, [r for r in rows], hol, cover, codes)
    warn += w2
    for w in warn:
        print("PERINGATAN:", w)
    if not rows:
        print("Tidak ada baris valid: struktur halaman mungkin berubah.")
        sys.exit(1)
    print(f"{n} entri digabung" + ("" if codes is None else f" (disaring {len(rows) - n} di luar tickers.txt)"))
    if a.dry_run:
        return
    j["asof"] = dt.date.today().isoformat()
    tmp = OUT + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(j, fh, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    os.replace(tmp, OUT)


if __name__ == "__main__":
    main()
