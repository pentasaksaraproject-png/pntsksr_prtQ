import json, os, sys, tempfile, unittest, datetime as dt

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "yahoo"))
import fetch_sahamidx as f  # noqa: E402

D = dt.date


def w(p, x):
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(x)

# Tabel asli dari https://www.new.sahamidx.com/?/deviden (21 Des 2026)
REAL = """<h4>List Deviden</h4><table><thead><tr><th>Name</th><th>Nilai</th><th>CUM Date</th><th>PAY Date</th></tr></thead><tbody>
<tr><td>BBRI</td><td>140</td><td>30-Dec-2026</td><td>15-Jan-2027</td></tr>
<tr><td>BMRI</td><td>129</td><td>30-Dec-2026</td><td>15-Jan-2027</td></tr>
<tr><td>IMPC</td><td>4.4</td><td>30-Dec-2026</td><td>15-Jan-2027</td></tr>
<tr><td>AMAR</td><td>2.28</td><td>28-Dec-2026</td><td>15-Jan-2027</td></tr>
<tr><td>GDST</td><td>5.2</td><td>28-Dec-2026</td><td>15-Jan-2027</td></tr>
<tr><td>LPIN</td><td>68</td><td>28-Dec-2026</td><td>13-Jan-2027</td></tr>
<tr><td>RDTX</td><td>11.5</td><td>22-Dec-2026</td><td>13-Jan-2027</td></tr></tbody></table>"""
HOL, COVER = f.load_holidays(os.path.join(HERE, "..", "yahoo", "holidays.txt"))


class Tanggal(unittest.TestCase):
    def test_format(self):
        for s, e in [("30-Dec-2026", D(2026, 12, 30)), ("30-Des-2026", D(2026, 12, 30)), ("15 Maret 2027", D(2027, 3, 15)),
                     ("1-Agu-2026", D(2026, 8, 1)), ("17-Agust-2027", D(2027, 8, 17)), ("5-Mei-2026", D(2026, 5, 5)),
                     ("7 Sept 2026", D(2026, 9, 7)), ("20-Okt-2026", D(2026, 10, 20)), ("3-Nop-2026", D(2026, 11, 3)),
                     ("12/03/2026", D(2026, 3, 12)), ("2026-03-12", D(2026, 3, 12)), ("  30-Dec-2026\xa0", D(2026, 12, 30))]:
            self.assertEqual(f.pdate(s), e, s)

    def test_tidak_valid(self):
        for s in ["", "-", "31-Feb-2026", "30-Xyz-2026", "30 Dec", "TBA"]:
            self.assertIsNone(f.pdate(s), s)


class Angka(unittest.TestCase):
    def test_umum(self):
        for s, e in [("140", 140), ("4.4", 4.4), ("2.28", 2.28), ("11.5", 11.5), ("1.250,5", 1250.5), ("1,250.5", 1250.5),
                     ("0,125", 0.125), ("0.125", 0.125), ("Rp 1.250.000", 1250000), ("1,250,000", 1250000), ("12,5", 12.5),
                     ("250", 250)]:
            self.assertAlmostEqual(f.pnum(s), e, msg=s)

    def test_ambigu_pakai_referensi(self):
        self.assertAlmostEqual(f.pnum("1.250", ref=1200), 1250)   # DPS lalu ~1200 -> ribuan
        self.assertAlmostEqual(f.pnum("1.250", ref=1.3), 1.25)    # DPS lalu ~1.3 -> desimal
        self.assertAlmostEqual(f.pnum("1.250"), 1.25)             # tanpa referensi: titik = desimal (gaya situs)
        self.assertAlmostEqual(f.pnum("1,250"), 1250)             # tanpa referensi: koma = ribuan

    def test_tidak_valid(self):
        for s in ["", "-", "n/a", "Rp"]:
            self.assertIsNone(f.pnum(s), s)


class Tabel(unittest.TestCase):
    def test_tabel_asli(self):
        rows, warn = f.parse(REAL)
        self.assertEqual(warn, [])
        self.assertEqual(len(rows), 7)
        self.assertEqual(rows[0], ("BBRI", 140.0, D(2026, 12, 30), D(2027, 1, 15)))
        self.assertEqual(rows[2], ("IMPC", 4.4, D(2026, 12, 30), D(2027, 1, 15)))
        self.assertEqual(rows[3][1], 2.28)

    def test_kolom_dibalik_dan_html_kotor(self):
        h = """<table><tr><th>PAY Date</th><th>CUM Date</th><th>Nilai</th><th>Name</th></tr>
        <tr><td> 15-Jan-2027 </td><td>30&nbsp;Des 2026</td><td><b>1.250,5</b></td><td><a href="/x">BBCA</a></td></tr></table>"""
        rows, warn = f.parse(h)
        self.assertEqual(rows, [("BBCA", 1250.5, D(2026, 12, 30), D(2027, 1, 15))])

    def test_baris_buruk_dilaporkan(self):
        h = REAL.replace("</tbody>", """<tr><td>ABCD</td><td>0</td><td>30-Dec-2026</td><td>15-Jan-2027</td></tr>
        <tr><td>EFGH</td><td>10</td><td>30-Dec-2026</td><td>01-Dec-2026</td></tr>
        <tr><td>IJKL</td><td>10</td><td>TBA</td><td>15-Jan-2027</td></tr>
        <tr><td>BBRI</td><td>140</td><td>30-Dec-2026</td><td>15-Jan-2027</td></tr></tbody>""")
        rows, warn = f.parse(h)
        self.assertEqual(len(rows), 7)
        self.assertEqual(len(warn), 4)
        self.assertTrue(any("ABCD" in w for w in warn) and any("EFGH" in w for w in warn))

    def test_halaman_tanpa_tabel(self):
        self.assertEqual(f.parse("<html>403 Forbidden</html>"), ([], []))


class Libur(unittest.TestCase):
    def test_cum_30_des_2026_ex_4_jan_2027(self):
        # 31 Des 2026 libur bursa, 1 Jan 2027 libur, 2-3 Jan akhir pekan
        self.assertEqual(f.nextbiz(D(2026, 12, 30), HOL), D(2027, 1, 4))

    def test_biasa(self):
        self.assertEqual(f.nextbiz(D(2026, 12, 28), HOL), D(2026, 12, 29))
        self.assertEqual(f.nextbiz(D(2026, 12, 22), HOL), D(2026, 12, 23))
        self.assertEqual(f.nextbiz(D(2026, 12, 23), HOL), D(2026, 12, 28))  # 24, 25 libur, 26-27 akhir pekan
        self.assertEqual(f.nextbiz(D(2027, 3, 5), HOL), D(2027, 3, 16))     # rangkaian Idul Fitri 2027

    def test_cakupan(self):
        self.assertLessEqual(COVER[0], D(2026, 12, 1))  # holidays.txt kini dibuat otomatis; cakupan boleh lebih luas
        self.assertGreaterEqual(COVER[1], D(2027, 12, 31))


class Gabung(unittest.TestCase):
    def test_ganti_entri_lama_dan_yahoo(self):
        rows, _ = f.parse(REAL)
        j = {"asof": "", "d": {
            "BBRI": [["2025-03-11", 100.0], ["2026-12-31", 140.0, "2027-01-15", "2026-12-30"]],  # sahamidx lama (ex salah)
            "BMRI": [["2027-01-04", 129.0]],                                                     # Yahoo, ex benar
            "AMAR": [["2026-06-01", 1.0]]}}
        n, warn = f.merge(j, rows, HOL, COVER, {"BBRI", "BMRI", "AMAR"})
        self.assertEqual(n, 3)
        self.assertEqual(j["d"]["BBRI"], [["2025-03-11", 100.0], ["2027-01-04", 140.0, "2027-01-15", "2026-12-30"]])
        self.assertEqual(j["d"]["BMRI"], [["2027-01-04", 129.0, "2027-01-15", "2026-12-30"]])
        self.assertEqual(len(j["d"]["AMAR"]), 2)
        self.assertNotIn("IMPC", j["d"])  # di luar tickers
        self.assertEqual(warn, [])

    def test_peringatan_di_luar_cakupan(self):
        j = {"d": {}}
        _, warn = f.merge(j, [("BBCA", 100.0, D(2028, 3, 1), D(2028, 3, 20))], HOL, COVER, None)
        self.assertEqual(len(warn), 1)

    def test_main_dengan_file(self):
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, "h.html"); w(p, REAL)
            f.OUT = os.path.join(t, "div.json")
            f.main(["--all", "--file", p])
            j = json.loads(open(f.OUT).read())
            self.assertEqual(j["d"]["BBRI"], [["2027-01-04", 140.0, "2027-01-15", "2026-12-30"]])
            self.assertEqual(len(j["d"]), 7)
            with self.assertRaises(SystemExit):
                q = os.path.join(t, "k.html"); w(q, "<html>403</html>")
                f.main(["--all", "--file", q])


if __name__ == "__main__":
    unittest.main()
