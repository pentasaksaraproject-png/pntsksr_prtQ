#!/usr/bin/env python3
"""Libur bursa BEI otomatis -> libur/libur.json, lalu menyegarkan yahoo/holidays.txt dan carisaham/holidays.txt.

Tanpa edit manual:
- SEED di bawah = daftar resmi BEI 2026 dan 2027 (dikunci, tidak ditimpa hasil unduhan).
- Tahun berjalan dan tahun depan yang tidak ada di SEED diisi otomatis di setiap run dari kalender publik
  (libur nasional + cuti bersama): Google Calendar Indonesia, cadangan dayoffapi, ditambah 31 Desember
  (BEI selalu tutup di akhir tahun). Diperbarui terus, jadi perubahan SKB cuti bersama ikut tertangkap.
- Tahun otomatis yang sudah lewat dikunci apa adanya (tidak diunduh ulang).
- Bila semua sumber gagal, data lama dipertahankan, skrip tetap sukses (exit 0) dan memberi peringatan.
- Sebagai pemeriksaan, hasil unduhan untuk tahun SEED dibandingkan dengan SEED dan selisihnya dicatat di log.
Hanya pustaka standar Python.
"""
import datetime as dt, json, os, re, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(HERE, "libur.json")
HTXT = [os.path.join(ROOT, "yahoo", "holidays.txt"), os.path.join(ROOT, "carisaham", "holidays.txt")]
ICS = "https://calendar.google.com/calendar/ical/id.indonesian%23holiday%40group.v.calendar.google.com/public/basic.ics"
API = "https://dayoffapi.vercel.app/api?year=%d"
UA = {"User-Agent": "Mozilla/5.0 (compatible; PortoQ-libur/1.0)"}

# Resmi BEI. Sumber 2026: Kalender Libur Bursa 2026 (Peng-00171/BEI.POP/09-2025).
# Sumber 2027: KSEI PENG-0004/DIR/KSEI/0926 (merujuk BEI Peng-00169/BEI.POP/09-2026).
SEED = {
    2026: {
        "2026-01-01": "Tahun Baru",
        "2026-01-16": "Isra Mikraj",
        "2026-02-16": "Cuti bersama Imlek",
        "2026-02-17": "Tahun Baru Imlek",
        "2026-03-18": "Cuti bersama Nyepi",
        "2026-03-19": "Nyepi",
        "2026-03-20": "Cuti bersama Idul Fitri",
        "2026-03-23": "Cuti bersama Idul Fitri",
        "2026-03-24": "Cuti bersama Idul Fitri",
        "2026-04-03": "Wafat Yesus Kristus",
        "2026-05-01": "Hari Buruh",
        "2026-05-14": "Kenaikan Yesus Kristus",
        "2026-05-15": "Cuti bersama Kenaikan Yesus Kristus",
        "2026-05-27": "Idul Adha",
        "2026-05-28": "Cuti bersama Idul Adha",
        "2026-06-01": "Hari Lahir Pancasila",
        "2026-06-16": "Tahun Baru Islam",
        "2026-08-17": "Kemerdekaan RI",
        "2026-08-25": "Maulid Nabi",
        "2026-12-24": "Cuti bersama Natal",
        "2026-12-25": "Natal",
        "2026-12-31": "Libur bursa",
    },
    2027: {
        "2027-01-01": "Tahun Baru",
        "2027-01-05": "Isra Mikraj",
        "2027-02-05": "Cuti bersama Imlek",
        "2027-03-08": "Nyepi",
        "2027-03-09": "Cuti bersama Idul Fitri",
        "2027-03-10": "Idul Fitri",
        "2027-03-11": "Idul Fitri",
        "2027-03-12": "Cuti bersama Idul Fitri",
        "2027-03-15": "Cuti bersama Idul Fitri",
        "2027-03-25": "Cuti bersama Wafat Yesus Kristus",
        "2027-03-26": "Wafat Yesus Kristus",
        "2027-05-06": "Kenaikan Yesus Kristus",
        "2027-05-17": "Idul Adha",
        "2027-05-18": "Cuti bersama Idul Adha",
        "2027-05-19": "Cuti bersama Waisak",
        "2027-05-20": "Waisak",
        "2027-06-01": "Hari Lahir Pancasila",
        "2027-08-17": "Kemerdekaan RI",
        "2027-12-24": "Cuti bersama Natal",
        "2027-12-31": "Libur bursa",
    },
}


def get(url, timeout=30):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def parse_ics(text):
    """{tanggal: nama} dari ICS (acara sehari penuh)."""
    text = re.sub(r"\r?\n[ \t]", "", text)
    out = {}
    for blk in re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", text, re.S):
        d = re.search(r"DTSTART[^:\n]*:(\d{4})(\d{2})(\d{2})", blk)
        n = re.search(r"SUMMARY[^:\n]*:(.*)", blk)
        if d and n:
            out["%s-%s-%s" % d.groups()] = n.group(1).strip().replace("\\,", ",")
    return out


def parse_api(text):
    out = {}
    j = json.loads(text)
    if isinstance(j, dict):
        j = j.get("data") or j.get("holidays") or []
    for it in j:
        raw = str(it.get("tanggal") or it.get("date") or it.get("holiday_date") or "")
        m = re.search(r"(\d{4})\D(\d{1,2})\D(\d{1,2})", raw)
        if m:
            out["%s-%02d-%02d" % (m.group(1), int(m.group(2)), int(m.group(3)))] = str(
                it.get("keterangan") or it.get("name") or it.get("holiday_name") or "Libur nasional").strip()
    return out


def fetch_years(years, log=print):
    """{tahun: {tanggal: nama}}; tahun yang gagal tidak muncul."""
    res = {}
    try:
        ics = parse_ics(get(ICS))
        for y in years:
            sub = {d: n for d, n in ics.items() if d.startswith(str(y))}
            if sub:
                res[y] = sub
    except Exception as e:
        log("kalender ICS gagal: %s" % e)
    for y in years:
        if y in res:
            continue
        try:
            sub = parse_api(get(API % y))
            if sub:
                res[y] = sub
        except Exception as e:
            log("dayoffapi %d gagal: %s" % (y, e))
    return res


def weekday(d):
    return dt.date.fromisoformat(d).weekday() < 5


def auto_year(y, raw):
    cur = {d: n for d, n in raw.items() if d.startswith(str(y)) and weekday(d)}
    cur.setdefault("%d-12-31" % y, "Libur bursa akhir tahun")
    return {d: n for d, n in cur.items() if weekday(d)}


def build(old, fetched, years, today=None):
    """Gabungkan: SEED (dikunci) + tahun lama (dikunci bila sudah lewat) + hasil unduhan tahun otomatis."""
    today = today or dt.date.today()
    hari = dict(old.get("hari", {}))
    covered = set(old.get("tahun", []))
    for y, days in SEED.items():
        hari = {d: n for d, n in hari.items() if not d.startswith(str(y))}
        hari.update({d: n for d, n in days.items() if weekday(d)})
        covered.add(y)
    for y in years:
        if y in SEED or not fetched.get(y):
            continue
        hari = {d: n for d, n in hari.items() if not d.startswith(str(y))}
        hari.update(auto_year(y, fetched[y]))
        covered.add(y)
    return {"asof": today.isoformat(), "resmi": sorted(SEED), "tahun": sorted(covered), "hari": dict(sorted(hari.items()))}


def banding(fetched, log=print):
    """Pemeriksaan mutu: bandingkan unduhan dengan SEED untuk tahun yang sama (hanya log)."""
    for y, days in SEED.items():
        if y in fetched:
            got = {d for d in fetched[y] if weekday(d)} | {"%d-12-31" % y}
            ref = {d for d in days if weekday(d)}
            if got != ref:
                log("catatan: unduhan %d beda dari daftar resmi: kurang %s, lebih %s" % (y, sorted(ref - got), sorted(got - ref)))


def write_txt(j):
    yrs = j["tahun"]
    if not yrs:
        return
    body = [
        "# Libur bursa BEI (hari kerja saja; Sabtu/Minggu otomatis dilewati oleh skrip).",
        "# BERKAS INI DIBUAT OTOMATIS oleh libur/fetch_libur.py dari libur/libur.json. Jangan diubah manual.",
        "# cakupan: %d-01-01 s/d %d-12-31" % (min(yrs), max(yrs)),
    ] + ["%s %s" % (d, n) for d, n in j["hari"].items()]
    for p in HTXT:
        if os.path.isdir(os.path.dirname(p)):
            open(p, "w", encoding="utf-8").write("\n".join(body) + "\n")


def main():
    today = dt.date.today()
    years = [today.year, today.year + 1]
    old = json.load(open(OUT, encoding="utf-8")) if os.path.exists(OUT) else {}
    need = [y for y in years if y not in SEED]
    fetched = fetch_years(sorted(set(need) | set(SEED))) if need else {}
    banding(fetched)
    for y in need:
        if y not in fetched:
            print("::warning::Libur %d tidak bisa diunduh dari sumber mana pun; data lama dipertahankan." % y)
    j = build(old, fetched, need, today)
    if any(j.get(k) != old.get(k) for k in ("hari", "tahun", "resmi")):
        json.dump(j, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("libur.json diperbarui: %d tanggal, tahun %s" % (len(j["hari"]), j["tahun"]))
    else:
        print("libur.json tidak berubah")
    write_txt(j)


if __name__ == "__main__":
    main()
