import csv
import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout

import clean_leads as cl

HERE = os.path.dirname(os.path.abspath(__file__))
FOUND = {"name": "name", "phone": "phone", "website": "website", "email": "email", "city": "city"}


def row(name, city="Austin", phone="", website="", email=""):
    return {"name": name, "city": city, "phone": phone, "website": website, "email": email}


class Phones(unittest.TestCase):
    def test_us_formats(self):
        for text in ("(512) 555-0134", "512.555.0134", "+1 512-555-0134", "1-512-555-0134", "512 555 0134 ext. 4"):
            self.assertEqual(cl.phone(text), "+15125550134", text)

    def test_too_short_or_blank(self):
        self.assertEqual(cl.phone("555-01"), "")
        self.assertEqual(cl.phone(""), "")

    def test_other_country(self):
        self.assertEqual(cl.phone("020 7946 0958", country="44"), "+442079460958")
        self.assertEqual(cl.phone("0044 20 7946 0958"), "+442079460958")


class Urls(unittest.TestCase):
    def test_tracking_removed(self):
        self.assertEqual(cl.url("https://www.Shop.example/?utm_source=gmb&utm_medium=organic"), "https://www.shop.example")
        self.assertEqual(cl.url("shop.example/menu?id=4&gclid=abc#top"), "https://shop.example/menu?id=4")

    def test_not_a_url(self):
        self.assertEqual(cl.url(""), "")
        self.assertEqual(cl.url("no website"), "")

    def test_domain_key(self):
        self.assertEqual(cl.domain("https://www.shop.example/contact"), "shop.example")
        a = cl.domain("https://www.facebook.com/one")
        b = cl.domain("https://www.facebook.com/two")
        self.assertNotEqual(a, b)


class Emails(unittest.TestCase):
    def test_split_and_lowercase(self):
        good, bad = cl.emails("Info@Shop.example; sales@shop.example, info@shop.example")
        self.assertEqual(good, ["info@shop.example", "sales@shop.example"])
        self.assertEqual(bad, [])

    def test_rejects_junk(self):
        good, bad = cl.emails("logo@2x.png user@domain.com hello@nodot mailto:ok@shop.example")
        self.assertEqual(good, ["ok@shop.example"])
        self.assertEqual(bad, ["logo@2x.png", "user@domain.com", "hello@nodot"])


class Dedup(unittest.TestCase):
    def test_same_domain_different_phone_format(self):
        rows = [row("Joe's Plumbing", phone="(512) 555-0100", website="joesplumbing.example"),
                row("Joes Plumbing LLC", phone="512.555.0100", website="https://www.joesplumbing.example/?utm_source=x", email="joe@joesplumbing.example")]
        kept, merged = cl.clean(rows, FOUND)
        self.assertEqual((len(kept), merged), (1, 1))
        self.assertEqual(kept[0]["emails"], ["joe@joesplumbing.example"])

    def test_name_and_city(self):
        rows = [row("Joe's Plumbing, LLC"), row("joes plumbing"), row("Joe's Plumbing", city="Dallas")]
        kept, merged = cl.clean(rows, FOUND)
        self.assertEqual((len(kept), merged), (2, 1))

    def test_shared_host_is_not_a_duplicate(self):
        rows = [row("A", website="https://facebook.com/a"), row("B", website="https://facebook.com/b")]
        kept, merged = cl.clean(rows, FOUND)
        self.assertEqual(merged, 0)

    def test_chain_merge(self):
        # A and B share a phone, B and C share a domain: all three are one business.
        rows = [row("A", phone="5125550100"), row("B", phone="5125550100", website="b.example"), row("C", city="X", website="b.example")]
        kept, merged = cl.clean(rows, FOUND)
        self.assertEqual((len(kept), merged), (1, 2))

    def test_flags(self):
        kept, _ = cl.clean([row("Nothing")], FOUND)
        self.assertEqual(kept[0]["flags"], ["no_website", "no_phone", "no_email"])
        self.assertEqual(cl.segment(kept[0]), "no_contact")


class Sample(unittest.TestCase):
    def test_sample_file(self):
        with tempfile.TemporaryDirectory() as out:
            with redirect_stdout(io.StringIO()) as text:
                self.assertEqual(cl.main([os.path.join(HERE, "sample.csv"), "--out", out]), 0)
            self.assertIn("12 rows in, 10 after merging 2 duplicate(s)", text.getvalue())
            with open(os.path.join(out, "email.csv"), newline="", encoding="utf-8") as fh:
                names = [r["name"] for r in csv.DictReader(fh)]
            self.assertEqual(len(names), 5)
            self.assertIn("Round Rock Plumbing Co", names)
            for name in ("all.csv", "phone_only.csv", "no_contact.csv"):
                self.assertTrue(os.path.exists(os.path.join(out, name)))


if __name__ == "__main__":
    unittest.main()
