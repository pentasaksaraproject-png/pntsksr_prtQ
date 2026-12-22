import os, sys, unittest
from datetime import date as D
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "libur"))
import fetch_libur as f

ICS = """BEGIN:VCALENDAR
BEGIN:VEVENT
DTSTART;VALUE=DATE:20280101
SUMMARY:Tahun Baru Masehi
END:VEVENT
BEGIN:VEVENT
DTSTART;VALUE=DATE:20280415
SUMMARY:Wafat Yesus
 Kristus
END:VEVENT
BEGIN:VEVENT
DTSTART;VALUE=DATE:20280415
SUMMARY:Sabtu bukan hari kerja
END:VEVENT
BEGIN:VEVENT
DTSTART;VALUE=DATE:20280102
SUMMARY:Hari Minggu
END:VEVENT
END:VCALENDAR"""


class T(unittest.TestCase):
    def test_ics(self):
        r = f.parse_ics(ICS)
        self.assertEqual(r["2028-01-01"], "Tahun Baru Masehi")
        self.assertIn("2028-04-15", r)

    def test_api(self):
        r = f.parse_api('[{"tanggal":"2028-5-1","keterangan":"Hari Buruh","is_cuti":false}]')
        self.assertEqual(r["2028-05-01"], "Hari Buruh")

    def test_build_seed_dikunci_dan_tahun_otomatis(self):
        # unduhan 2027 (tahun SEED) yang berbeda tidak boleh menimpa daftar resmi
        fetched = {2027: {"2027-02-02": "Tidak resmi"}, 2029: {"2029-01-01": "Tahun Baru", "2029-01-06": "Sabtu"}}
        j = f.build({}, fetched, [2027, 2029], D(2028, 6, 1))
        self.assertIn("2027-01-01", j["hari"])
        self.assertNotIn("2027-02-02", j["hari"])
        self.assertIn("2029-01-01", j["hari"])
        self.assertIn("2029-12-31", j["hari"])      # aturan akhir tahun (Senin)
        self.assertNotIn("2029-01-06", j["hari"])   # Sabtu dibuang
        self.assertEqual(j["tahun"], [2026, 2027, 2029])
        self.assertEqual(j["resmi"], [2026, 2027])

    def test_tahun_lalu_dikunci_bila_unduhan_gagal(self):
        old = {"tahun": [2029], "hari": {"2029-01-01": "Tahun Baru"}}
        j = f.build(old, {}, [2029], D(2029, 6, 1))
        self.assertEqual(j["hari"]["2029-01-01"], "Tahun Baru")
        self.assertIn("2029", "".join(d[:4] for d in j["hari"]))

    def test_akhir_tahun_selalu_ada_dan_hari_kerja_saja(self):
        j = f.build({}, {2030: {}}, [2030], D(2030, 1, 1))
        self.assertNotIn(2030, j["tahun"])          # unduhan kosong dianggap gagal
        for d in j["hari"]:
            self.assertLess(D.fromisoformat(d).weekday(), 5)

    def test_seed_lengkap(self):
        self.assertIn("2026-12-25", f.SEED[2026])
        self.assertIn("2027-03-10", f.SEED[2027])
        for y, days in f.SEED.items():
            for d in days:
                self.assertTrue(d.startswith(str(y)))


if __name__ == "__main__":
    unittest.main()
