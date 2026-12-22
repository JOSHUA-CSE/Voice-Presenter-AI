import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from audit.models import AuditEvent
from projects.models import Project

User = get_user_model()


@pytest.mark.django_db
def test_project_crud_and_validation():
    user = User.objects.create_user(email="owner@example.com", password="StrongPassword!2026")
    client = APIClient()
    client.force_authenticate(user=user)

    # Reject short/empty topic
    bad_res = client.post(
        "/api/projects",
        {"topic": "AI", "output_format": "PPT"},
        format="json",
    )
    assert bad_res.status_code == 400
    assert bad_res.data["error"]["code"] == "VALIDATION_ERROR"

    # Reject unsupported language
    lang_res = client.post(
        "/api/projects",
        {"topic": "Quantum Computing Fundamentals", "language": "zz", "output_format": "PPT"},
        format="json",
    )
    assert lang_res.status_code == 400

    # Create valid project
    create_res = client.post(
        "/api/projects",
        {
            "topic": "Distributed Consensus Algorithms Explained",
            "audience": "professional",
            "language": "en",
            "target_duration_seconds": 300,
            "output_format": "VIDEO",
            "theme": "modern_teal",
        },
        format="json",
    )
    assert create_res.status_code == 201
    project_id = create_res.data["id"]
    assert create_res.data["status"] == "DRAFT"
    assert create_res.data["output_format"] == "VIDEO"

    # List returns owned project
    list_res = client.get("/api/projects")
    assert list_res.status_code == 200
    assert len(list_res.data) == 1

    # Update project settings
    patch_res = client.patch(
        f"/api/projects/{project_id}",
        {"title": "Consensus Deep Dive", "target_duration_seconds": 600},
        format="json",
    )
    assert patch_res.status_code == 200
    assert patch_res.data["title"] == "Consensus Deep Dive"
    assert patch_res.data["target_duration_seconds"] == 600

    # Delete project and verify audit event persists
    del_res = client.delete(f"/api/projects/{project_id}")
    assert del_res.status_code == 204
    assert not Project.objects.filter(id=project_id).exists()
    assert AuditEvent.objects.filter(project_id=project_id, action="PROJECT_DELETED").exists()


@pytest.mark.django_db
def test_cross_user_project_isolation():
    owner = User.objects.create_user(email="alice@example.com", password="StrongPassword!2026")
    attacker = User.objects.create_user(email="bob@example.com", password="StrongPassword!2026")
    project = Project.objects.create(
        user=owner,
        title="Alice Secret Deck",
        topic="Confidential Architecture Review",
        output_format="PPT",
    )

    client = APIClient()
    client.force_authenticate(user=attacker)

    assert client.get("/api/projects").data == []
    assert client.get(f"/api/projects/{project.id}").status_code == 404
    assert client.patch(f"/api/projects/{project.id}", {"title": "Hacked"}, format="json").status_code == 404
    assert client.delete(f"/api/projects/{project.id}").status_code == 404
    assert Project.objects.filter(id=project.id).exists()
