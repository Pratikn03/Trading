import unittest

import pyotp
from fastapi.testclient import TestClient

from backend.production.app import create_app
from backend.production.config import Settings
from backend.production.db import create_sqlite_memory_session_factory, init_schema
from backend.production.security import hash_password


class ProductionAuthApiTests(unittest.TestCase):
    def setUp(self):
        self.SessionLocal = create_sqlite_memory_session_factory()
        init_schema(self.SessionLocal)
        app = create_app(
            settings=Settings(secure_cookies=False, allowed_origins=("http://testserver",)),
            session_factory=self.SessionLocal,
        )
        self.client = TestClient(app)

        with self.SessionLocal() as session:
            from backend.production.models import User

            session.add(
                User(
                    username="operator",
                    password_hash=hash_password("correct horse battery staple", salt="testsalt"),
                    totp_secret="JBSWY3DPEHPK3PXP",
                    is_active=True,
                )
            )
            session.commit()

    def login_without_totp(self):
        response = self.client.post(
            "/api/auth/login",
            json={"username": "operator", "password": "correct horse battery staple"},
        )
        self.assertEqual(response.status_code, 200, response.text)
        return response

    def test_mutating_control_requires_authenticated_session(self):
        response = self.client.post("/api/controls/pause")

        self.assertEqual(response.status_code, 401)

    def test_mutating_control_requires_totp_verified_session_and_csrf(self):
        login = self.login_without_totp()

        no_totp = self.client.post(
            "/api/controls/pause",
            headers={"X-CSRF-Token": login.headers["X-CSRF-Token"]},
        )
        self.assertEqual(no_totp.status_code, 403)

    def test_totp_verified_session_can_pause_with_csrf(self):
        login = self.login_without_totp()
        verify = self.client.post(
            "/api/auth/totp/verify",
            json={"code": pyotp.TOTP("JBSWY3DPEHPK3PXP").now()},
            headers={"X-CSRF-Token": login.headers["X-CSRF-Token"]},
        )
        self.assertEqual(verify.status_code, 200, verify.text)

        response = self.client.post(
            "/api/controls/pause",
            headers={"X-CSRF-Token": verify.headers["X-CSRF-Token"]},
        )

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["status"], "paused")

    def test_live_arm_requires_server_flag_and_confirmation_phrase(self):
        login = self.login_without_totp()
        verify = self.client.post(
            "/api/auth/totp/verify",
            json={"code": pyotp.TOTP("JBSWY3DPEHPK3PXP").now()},
            headers={"X-CSRF-Token": login.headers["X-CSRF-Token"]},
        )

        response = self.client.post(
            "/api/live/arm",
            json={"confirmation": "ARM LIVE TRADING"},
            headers={"X-CSRF-Token": verify.headers["X-CSRF-Token"]},
        )

        self.assertEqual(response.status_code, 403)
        self.assertIn("LIVE_TRADING_ENABLED", response.text)


if __name__ == "__main__":
    unittest.main()
