"""Tests for api_security: rate limit + optional API-key auth.

Run: ~/.venv-qr/bin/python -m pytest test_api_security.py -q
  or ~/.venv-qr/bin/python -m unittest test_api_security
"""
import unittest

from flask import Flask, jsonify

from api_security import RateLimiter, install_security, is_authorized


def make_app(env):
    app = Flask(__name__)
    install_security(app, env=env)

    @app.post("/api/sign")
    def sign():
        return jsonify({"ok": True})

    @app.post("/api/verify")
    def verify():
        return jsonify({"ok": True})

    @app.post("/sign")
    def sign_html():
        return "ok"

    @app.post("/verify")
    def verify_html():
        return "ok"

    @app.get("/api/health")
    def health():
        return jsonify({"status": "ok"})

    return app.test_client()


class RateLimiterUnit(unittest.TestCase):
    def test_window_blocks_and_recovers(self):
        lim = RateLimiter({"sign": [(2, 60)]})
        self.assertTrue(lim.check("sign", "1.2.3.4", now=100.0)[0])
        self.assertTrue(lim.check("sign", "1.2.3.4", now=101.0)[0])
        allowed, retry, limit, remaining = lim.check(
            "sign", "1.2.3.4", now=102.0)
        self.assertFalse(allowed)
        self.assertGreater(retry, 0)
        self.assertEqual((limit, remaining), (2, 0))
        # Rejected hits are not recorded: still blocked at 159,
        # free again once the oldest hit leaves the window.
        self.assertFalse(lim.check("sign", "1.2.3.4", now=159.0)[0])
        self.assertTrue(lim.check("sign", "1.2.3.4", now=161.0)[0])

    def test_ips_and_buckets_are_separate(self):
        lim = RateLimiter({"sign": [(1, 60)], "verify": [(1, 60)]})
        self.assertTrue(lim.check("sign", "1.1.1.1", now=0.0)[0])
        self.assertTrue(lim.check("sign", "2.2.2.2", now=0.0)[0])
        self.assertTrue(lim.check("verify", "1.1.1.1", now=0.0)[0])
        self.assertFalse(lim.check("sign", "1.1.1.1", now=0.0)[0])


class FlaskGuard(unittest.TestCase):
    def test_no_key_env_means_open_but_rate_limited(self):
        client = make_app({"QR_RATE_SIGN_PER_MIN": "2"})
        self.assertEqual(client.post("/api/sign").status_code, 200)
        self.assertEqual(client.post("/api/sign").status_code, 200)
        resp = client.post("/api/sign")
        self.assertEqual(resp.status_code, 429)
        self.assertIn("Retry-After", resp.headers)
        self.assertIn("error", resp.get_json())
        # Verify has its own bucket, health is never limited.
        self.assertEqual(client.post("/api/verify").status_code, 200)
        for _ in range(5):
            self.assertEqual(client.get("/api/health").status_code, 200)

    def test_html_demo_routes_share_api_buckets(self):
        # The public HTML demo (/sign, /verify) runs the same
        # expensive detector, so it must not bypass the limit.
        client = make_app({"QR_RATE_SIGN_PER_MIN": "2",
                           "QR_RATE_VERIFY_PER_MIN": "1"})
        self.assertEqual(client.post("/sign").status_code, 200)
        self.assertEqual(client.post("/api/sign").status_code, 200)
        self.assertEqual(client.post("/sign").status_code, 429)
        self.assertEqual(client.post("/api/sign").status_code, 429)
        self.assertEqual(client.post("/verify").status_code, 200)
        self.assertEqual(client.post("/api/verify").status_code, 429)

    def test_key_required_for_non_browser(self):
        client = make_app({"QR_API_KEY": "test-key-123"})
        self.assertEqual(client.post("/api/sign").status_code, 401)
        self.assertEqual(client.post(
            "/api/sign", headers={"X-API-Key": "wrong"}).status_code, 401)
        self.assertEqual(client.post(
            "/api/sign",
            headers={"X-API-Key": "test-key-123"}).status_code, 200)
        self.assertEqual(client.post(
            "/api/verify",
            headers={"Authorization": "Bearer test-key-123"},
        ).status_code, 200)

    def test_same_origin_pwa_passes_without_key(self):
        client = make_app({"QR_API_KEY": "test-key-123"})
        resp = client.post("/api/sign", headers={
            "Origin": "http://localhost",
            "Sec-Fetch-Site": "same-origin",
        })
        self.assertEqual(resp.status_code, 200)
        # Cross-site browser request does not pass.
        resp = client.post("/api/sign", headers={
            "Origin": "https://evil.example",
            "Sec-Fetch-Site": "cross-site",
        })
        self.assertEqual(resp.status_code, 401)

    def test_strict_mode_breaks_same_origin_by_design(self):
        client = make_app({"QR_API_KEY": "k", "QR_ALLOW_SAME_ORIGIN": "0"})
        resp = client.post("/api/sign", headers={
            "Origin": "http://localhost",
            "Sec-Fetch-Site": "same-origin",
        })
        self.assertEqual(resp.status_code, 401)
        resp = client.post("/api/sign", headers={"X-API-Key": "k"})
        self.assertEqual(resp.status_code, 200)

    def test_trust_proxy_uses_last_forwarded_ip(self):
        client = make_app({"QR_RATE_SIGN_PER_MIN": "1",
                           "QR_TRUST_PROXY": "1"})
        h1 = {"X-Forwarded-For": "9.9.9.9, 1.1.1.1"}
        h2 = {"X-Forwarded-For": "8.8.8.8, 2.2.2.2"}
        self.assertEqual(client.post("/api/sign", headers=h1).status_code, 200)
        self.assertEqual(client.post("/api/sign", headers=h1).status_code, 429)
        self.assertEqual(client.post("/api/sign", headers=h2).status_code, 200)


class AuthorizedUnit(unittest.TestCase):
    def test_unset_key_is_open(self):
        app = Flask(__name__)
        with app.test_request_context("/api/sign", method="POST"):
            from flask import request
            self.assertTrue(is_authorized(request, env={}))
            self.assertTrue(is_authorized(request, env={"QR_API_KEY": "  "}))


if __name__ == "__main__":
    unittest.main()
