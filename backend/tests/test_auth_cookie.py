import unittest

from starlette.requests import Request

from app import config
from app.routers.auth import _secure_cookie


def make_request(scheme: str) -> Request:
    return Request({
        "type": "http",
        "http_version": "1.1",
        "method": "POST",
        "scheme": scheme,
        "path": "/api/login",
        "raw_path": b"/api/login",
        "query_string": b"",
        "headers": [],
        "client": ("127.0.0.1", 12345),
        "server": ("testserver", 443 if scheme == "https" else 80),
    })


class SecureCookieSchemeTests(unittest.TestCase):
    def setUp(self):
        self.previous_cookie_setting = config.COOKIE_SECURE
        config.COOKIE_SECURE = True

    def tearDown(self):
        config.COOKIE_SECURE = self.previous_cookie_setting

    def test_cookie_is_secure_for_https(self):
        self.assertTrue(_secure_cookie(make_request("https")))

    def test_cookie_is_not_secure_for_http(self):
        # Required for the supported plain-HTTP alternate-port installation.
        self.assertFalse(_secure_cookie(make_request("http")))


if __name__ == "__main__":
    unittest.main()
