import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from audit.models import AuditEvent

User = get_user_model()


@pytest.mark.django_db
def test_register_login_profile_and_logout():
    client = APIClient()

    # Registration succeeds with valid credentials and hashes password
    reg_res = client.post(
        "/api/auth/register",
        {
            "email": "Creator@Example.com",
            "password": "StrongPassword!2026",
            "full_name": "Creator One",
        },
        format="json",
    )
    assert reg_res.status_code == 201
    assert reg_res.data["email"] == "creator@example.com"
    assert reg_res.data["full_name"] == "Creator One"

    user = User.objects.get(email="creator@example.com")
    assert user.password != "StrongPassword!2026"
    assert user.check_password("StrongPassword!2026")
    assert AuditEvent.objects.filter(user=user, action="USER_REGISTERED").exists()

    # /me returns authenticated profile
    me_res = client.get("/api/auth/me")
    assert me_res.status_code == 200
    assert me_res.data["email"] == "creator@example.com"

    # Profile PATCH updates allowed fields only
    patch_res = client.patch(
        "/api/auth/me",
        {"full_name": "Updated Name", "retention_hours": 48},
        format="json",
    )
    assert patch_res.status_code == 200
    assert patch_res.data["full_name"] == "Updated Name"
    assert patch_res.data["retention_hours"] == 48

    # Logout ends session
    logout_res = client.post("/api/auth/logout")
    assert logout_res.status_code == 204
    assert client.get("/api/auth/me").status_code == 403

    # Login with valid password restores session
    login_res = client.post(
        "/api/auth/login",
        {"email": "creator@example.com", "password": "StrongPassword!2026"},
        format="json",
    )
    assert login_res.status_code == 200
    assert client.get("/api/auth/me").status_code == 200


@pytest.mark.django_db
def test_register_validation_rejects_weak_password_and_duplicate_email():
    client = APIClient()
    User.objects.create_user(email="dup@example.com", password="StrongPassword!2026")

    weak_res = client.post(
        "/api/auth/register",
        {"email": "new@example.com", "password": "123", "full_name": "Test"},
        format="json",
    )
    assert weak_res.status_code == 400
    assert weak_res.data["error"]["code"] == "VALIDATION_ERROR"

    dup_res = client.post(
        "/api/auth/register",
        {"email": "DUP@example.com", "password": "StrongPassword!2026", "full_name": "Dup"},
        format="json",
    )
    assert dup_res.status_code == 400
    assert dup_res.data["error"]["code"] == "VALIDATION_ERROR"
