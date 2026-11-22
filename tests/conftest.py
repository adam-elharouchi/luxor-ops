from __future__ import annotations

import pytest

from app import create_app


@pytest.fixture
def app():
    application = create_app()
    application.config.update(TESTING=True)
    return application


@pytest.fixture
def client(app):
    return app.test_client()


TEST_PASSWORD = "test-password-123"


def sign_in(client, app, emp_id):
    """Give a test employee a password and sign in with it. Returns the CSRF token."""
    from app import db
    from app.auth import accounts
    client.get("/login")
    with client.session_transaction() as s:
        csrf = s["_csrf_token"]
    with app.app_context():
        accounts.set_password(emp_id, TEST_PASSWORD)
        email = db.query("select email from employees where id=%s::uuid", (str(emp_id),))[0]["email"]
    client.post("/login", data={"_csrf": csrf, "email": email, "password": TEST_PASSWORD})
    return csrf
