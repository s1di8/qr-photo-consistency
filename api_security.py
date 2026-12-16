"""Rate limiting + optional API-key auth for sign/verify routes.

Free-tier abuse protection for the public demo API. No external
service, no new dependency: an in-memory sliding-window limiter
(fine for the single-container Modal deployment; counters reset on
cold start, which only ever *loosens* the limit briefly).

Rate limits (per client IP, both windows must pass):
    POST /api/sign and POST /sign      10/minute and 120/hour
                      (signing runs the detector ensemble, so
                      it is the strict one; the HTML demo route
                      shares the same bucket so it cannot be
                      used to bypass the API limit)
    POST /api/verify and POST /verify  30/minute and 300/hour
Over the limit: HTTP 429 JSON + Retry-After header.
GET /api/health and GET /api are never limited (liveness probes).

Optional API key:
    QR_API_KEY unset/empty  -> auth off, demo/PWA work as before.
    QR_API_KEY set          -> a request passes if it carries the
        key (header ``X-API-Key: <key>`` or
        ``Authorization: Bearer <key>``), OR it is a same-origin
        browser request (Origin/Referer host matches Host, and
        Sec-Fetch-Site is not cross-site), so the PWA and the APK
        WebView keep working without embedding a secret in the page.
    QR_ALLOW_SAME_ORIGIN=0  -> strict mode: key required for every
        API call. This BREAKS the PWA/APK, use only for API-only
        deployments.

Honesty note: same-origin headers can be spoofed by a non-browser
client, so with same-origin allowed this is abuse friction (stops
casual scraping and runaway scripts), not strong authentication.
The rate limit is the real protection for the free tier. A key
embedded in the PWA would be public anyway, so this is the correct
trade-off for a public demo; strict mode exists for later.

Client IP: request.remote_addr, unless QR_TRUST_PROXY=1, in which
case the LAST X-Forwarded-For entry is used (the entry appended by
the outermost trusted proxy; earlier entries are client-spoofable).
Set QR_TRUST_PROXY=1 on Modal, where every request arrives through
Modal's proxy and remote_addr alone would bucket all users together.

Env overrides (0 disables that window):
    QR_RATE_SIGN_PER_MIN, QR_RATE_SIGN_PER_HOUR,
    QR_RATE_VERIFY_PER_MIN, QR_RATE_VERIFY_PER_HOUR
"""
from __future__ import annotations

import hmac
import os
import threading
import time
from collections import defaultdict, deque
from urllib.parse import urlparse

from flask import jsonify, request

PROTECTED = {
    "/api/sign": "sign",
    "/sign": "sign",
    "/api/verify": "verify",
    "/verify": "verify",
}

DEFAULT_LIMITS = {
    # bucket -> [(max_requests, window_seconds), ...]
    "sign": [(10, 60), (120, 3600)],
    "verify": [(30, 60), (300, 3600)],
}

_ENV_LIMITS = {
    "sign": [("QR_RATE_SIGN_PER_MIN", 60), ("QR_RATE_SIGN_PER_HOUR", 3600)],
    "verify": [("QR_RATE_VERIFY_PER_MIN", 60),
               ("QR_RATE_VERIFY_PER_HOUR", 3600)],
}


def _env_int(env, name, default):
    try:
        return int(env.get(name, "") or default)
    except (TypeError, ValueError):
        return default


def limits_from_env(env=None):
    env = os.environ if env is None else env
    limits = {}
    for bucket, specs in _ENV_LIMITS.items():
        windows = []
        for i, (name, seconds) in enumerate(specs):
            count = _env_int(env, name, DEFAULT_LIMITS[bucket][i][0])
            if count > 0:
                windows.append((count, seconds))
        limits[bucket] = windows
    return limits


class RateLimiter:
    """Sliding-window limiter keyed by (bucket, client_ip)."""

    def __init__(self, limits=None):
        self.limits = limits or DEFAULT_LIMITS
        self._hits = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, bucket, client_ip, now=None):
        """Record a hit if allowed.

        Returns (allowed, retry_after_seconds, limit, remaining).
        A rejected hit is NOT recorded, so hammering does not extend
        the penalty window.
        """
        windows = self.limits.get(bucket) or []
        if not windows:
            return True, 0, 0, 0
        now = time.monotonic() if now is None else now
        widest = max(seconds for _, seconds in windows)
        with self._lock:
            hits = self._hits[(bucket, client_ip)]
            while hits and hits[0] <= now - widest:
                hits.popleft()
            for count, seconds in windows:
                in_window = sum(1 for t in hits if t > now - seconds)
                if in_window >= count:
                    oldest = min(t for t in hits if t > now - seconds)
                    retry = max(1, int(oldest + seconds - now) + 1)
                    return False, retry, count, 0
            hits.append(now)
            tightest_count, tightest_seconds = windows[0]
            used = sum(1 for t in hits if t > now - tightest_seconds)
            return True, 0, tightest_count, max(0, tightest_count - used)


def client_ip(req=None, env=None):
    req = request if req is None else req
    env = os.environ if env is None else env
    if env.get("QR_TRUST_PROXY") == "1":
        forwarded = req.headers.get("X-Forwarded-For", "")
        parts = [p.strip() for p in forwarded.split(",") if p.strip()]
        if parts:
            return parts[-1]
    return req.remote_addr or "unknown"


def _same_origin(req):
    if req.headers.get("Sec-Fetch-Site") == "cross-site":
        return False
    host = req.host
    for header in ("Origin", "Referer"):
        value = req.headers.get(header)
        if value and urlparse(value).netloc == host:
            return True
    return False


def is_authorized(req=None, env=None):
    """True when auth is off, the key matches, or same-origin allowed."""
    req = request if req is None else req
    env = os.environ if env is None else env
    api_key = (env.get("QR_API_KEY") or "").strip()
    if not api_key:
        return True
    presented = req.headers.get("X-API-Key", "")
    auth = req.headers.get("Authorization", "")
    if auth.lower().startswith("bearer "):
        presented = presented or auth[7:].strip()
    if presented and hmac.compare_digest(presented, api_key):
        return True
    if env.get("QR_ALLOW_SAME_ORIGIN", "1") != "0" and _same_origin(req):
        return True
    return False


def install_security(app, env=None, limiter=None):
    """Guard POST sign/verify routes (API + HTML demo) on a Flask app.

    Reads configuration from env (default os.environ) once, at
    install time. Returns the limiter (handy for tests).
    """
    env = dict(os.environ if env is None else env)
    limiter = limiter or RateLimiter(limits_from_env(env))

    @app.before_request
    def _guard_api():
        bucket = PROTECTED.get(request.path)
        if bucket is None or request.method != "POST":
            return None
        if not is_authorized(request, env):
            return jsonify({
                "error": "API key required (X-API-Key header).",
            }), 401
        allowed, retry, limit, remaining = limiter.check(
            bucket, client_ip(request, env))
        if not allowed:
            resp = jsonify({
                "error": "Too many requests, please slow down.",
                "retry_after_seconds": retry,
            })
            resp.status_code = 429
            resp.headers["Retry-After"] = str(retry)
            resp.headers["X-RateLimit-Limit"] = str(limit)
            resp.headers["X-RateLimit-Remaining"] = "0"
            return resp
        return None

    return limiter
