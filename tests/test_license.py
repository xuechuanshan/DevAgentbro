"""付费闸门与许可证的单测：不联网、不碰真 key。"""
import datetime as dt
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from bro import ed25519, license as lic  # noqa: E402


class TestLicense(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sk, cls.pk = ed25519.generate()

    def test_issue_and_verify(self):
        token = lic.issue(self.sk, "Buyer@Example.com", "team", 30)
        info = lic.verify(token, self.pk)
        self.assertEqual(info["email"], "buyer@example.com")
        self.assertEqual(info["plan"], "team")
        self.assertEqual(info["days_left"], 30)

    def test_tampered_payload_rejected(self):
        token = lic.issue(self.sk, "a@b.c", "personal", 30)
        head, payload, sig = token.split(".")
        bad = "%s.%s.%s" % (head, payload[:-2] + "AA", sig)
        with self.assertRaises(lic.LicenseError):
            lic.verify(bad, self.pk)

    def test_other_key_cannot_sign(self):
        sk2, _ = ed25519.generate()
        token = lic.issue(sk2, "x@y.z", "personal", 30)
        with self.assertRaises(lic.LicenseError):
            lic.verify(token, self.pk)

    def test_expired_rejected(self):
        token = lic.issue(self.sk, "a@b.c", "personal", 365)
        payload = token.split(".")[1]
        import base64
        import json
        raw = base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4))
        data = json.loads(raw)
        data["exp"] = (dt.date.today() - dt.timedelta(days=1)).isoformat()
        body = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        forged = "%s.%s.%s" % (lic.PREFIX, lic._b64e(body), lic._b64e(ed25519.sign(self.sk, body)))
        with self.assertRaises(lic.LicenseError) as ctx:
            lic.verify(forged, self.pk)
        self.assertIn("到期", str(ctx.exception))

    def test_bad_format(self):
        for token in ("", "xxx", "DBRO1.abc", "DBRO1.a.b.c"):
            with self.assertRaises(lic.LicenseError):
                lic.verify(token, self.pk)

    def test_public_key_file_exists(self):
        self.assertTrue(os.path.exists(lic.PUB_PATH))
        self.assertEqual(len(lic.load_pub()), 32)


if __name__ == "__main__":
    unittest.main()
