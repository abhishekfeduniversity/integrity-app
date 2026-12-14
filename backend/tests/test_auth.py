from tests.conftest import CASE_BODY, EMAILS


def test_login_logout_and_session(client):
    assert client.get("/api/auth/me").status_code == 401
    client.login("educator")
    me = client.get("/api/auth/me").json()["user"]
    assert me["role"] == "educator"
    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/auth/me").status_code == 401


def test_invalid_password_and_lockout(client):
    for _ in range(5):
        r = client.post("/api/auth/login", json={"email": EMAILS["educator"], "password": "wrong-password"})
        assert r.status_code == 401
    r = client.post("/api/auth/login", json={"email": EMAILS["educator"], "password": "Educator#2026"})
    assert r.status_code == 423


def test_unknown_user_gets_generic_error(client):
    r = client.post("/api/auth/login", json={"email": "nobody@example.com", "password": "whatever"})
    assert r.status_code == 401 and r.json()["detail"] == "Invalid email or password."


def test_state_changing_requests_require_csrf(client):
    client.login("educator")
    del client.headers["X-CSRF-Token"]
    assert client.post("/api/cases", json=CASE_BODY).status_code == 403
    client.headers["X-CSRF-Token"] = client.cookies.get("fu_csrf")
    assert client.post("/api/cases", json=CASE_BODY).status_code == 201


def test_password_change_enforces_strength(client):
    client.login("educator")
    r = client.post("/api/auth/change-password", json={"current_password": "Educator#2026",
                                                        "new_password": "alllowercase"})
    assert r.status_code == 422
    r = client.post("/api/auth/change-password", json={"current_password": "Educator#2026",
                                                        "new_password": "NewSecure#2027"})
    assert r.status_code == 200


def test_security_headers(client):
    r = client.get("/api/health")
    assert r.headers["X-Frame-Options"] == "DENY"
    assert r.headers["X-Content-Type-Options"] == "nosniff"
