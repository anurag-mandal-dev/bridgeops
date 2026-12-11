import json
import logging

from app.logging_config import JsonFormatter


def test_health_reports_api_and_database(client):
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"api": "ok", "database": "ok"}


def test_application_logs_are_structured_json():
    record = logging.LogRecord("app.test", logging.INFO, __file__, 1, "ready", (), None)

    event = json.loads(JsonFormatter().format(record))

    assert event["level"] == "INFO"
    assert event["logger"] == "app.test"
    assert event["message"] == "ready"


def test_invalid_deployment_combination_is_rejected(client):
    response = client.post(
        "/api/deployments",
        json={
            "project_name": "demo",
            "repository_url": "https://github.com/example/demo",
            "branch": "main",
            "deployment_mode": "public",
            "target": "virtualbox",
        },
    )

    assert response.status_code == 422


def test_deployment_creation_persists_and_can_be_read(client):
    payload = {
        "project_name": "demo",
        "repository_url": "https://github.com/example/demo",
        "branch": "main",
        "deployment_mode": "public",
        "target": "aws_ec2",
    }

    created = client.post("/api/deployments", json=payload)

    assert created.status_code == 201
    assert created.json()["status"] == "queued"
    deployment_id = created.json()["id"]
    retrieved = client.get(f"/api/deployments/{deployment_id}")
    listed = client.get("/api/deployments")

    assert retrieved.status_code == 200
    assert retrieved.json()["project_name"] == "demo"
    assert any(item["id"] == deployment_id for item in listed.json())


def test_security_rule_rejects_invalid_cidr(client):
    response = client.post(
        "/api/security/rules",
        json={
            "target": "aws_ec2",
            "name": "invalid",
            "protocol": "tcp",
            "port": 443,
            "source_cidr": "not-a-cidr",
        },
    )

    assert response.status_code == 422


def test_security_rule_allows_empty_optional_description(client):
    response = client.post(
        "/api/security/rules",
        json={
            "target": "virtualbox",
            "name": "local-web",
            "protocol": "tcp",
            "port": 8000,
            "source_cidr": "127.0.0.1/32",
            "description": "",
        },
    )

    assert response.status_code == 201
    assert response.json()["description"] == ""


def test_security_rule_crud(client):
    payload = {
        "target": "aws_ec2",
        "name": "https",
        "protocol": "tcp",
        "port": 443,
        "source_cidr": "192.0.2.5/24",
        "description": "web access",
    }
    created = client.post("/api/security/rules", json=payload)

    assert created.status_code == 201
    assert created.json()["source_cidr"] == "192.0.2.0/24"

    rule_id = created.json()["id"]
    updated = client.put(
        f"/api/security/rules/{rule_id}",
        json={**payload, "port": 8443},
    )
    assert updated.status_code == 200
    assert updated.json()["port"] == 8443

    deleted = client.delete(f"/api/security/rules/{rule_id}")
    assert deleted.status_code == 204
    remaining = client.get("/api/security/rules")
    assert all(rule["id"] != rule_id for rule in remaining.json())


def test_config_and_targets_do_not_report_unchecked_targets_connected(client, monkeypatch):
    for name in (
        "AWS_REGION",
        "AWS_EC2_INSTANCE_ID",
        "AWS_EC2_HOST",
        "AWS_EC2_SSH_USER",
        "AWS_SECURITY_GROUP_ID",
        "VIRTUALBOX_VM_NAME",
        "PRIVATE_VM_HOST",
        "PRIVATE_VM_SSH_USER",
    ):
        monkeypatch.delenv(name, raising=False)
    config = client.get("/api/config")
    targets = client.get("/api/targets")

    assert config.status_code == 200
    assert "integrations" in config.json()
    assert targets.status_code == 200
    assert all(target["connected"] is False for target in targets.json())


def test_frontend_cors_origin_is_allowed_but_other_origins_are_not(client):
    allowed = client.options(
        "/api/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    denied = client.options(
        "/api/health",
        headers={
            "Origin": "http://evil.example",
            "Access-Control-Request-Method": "GET",
        },
    )

    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:5173"
    assert denied.headers.get("access-control-allow-origin") is None


def test_callback_requires_secret_and_records_terminal_status(client, monkeypatch):
    monkeypatch.setenv("JENKINS_CALLBACK_TOKEN", "test-callback-secret")
    created = client.post(
        "/api/deployments",
        json={
            "project_name": "demo",
            "repository_url": "https://github.com/example/demo",
            "branch": "main",
            "deployment_mode": "public",
            "target": "aws_ec2",
        },
    )
    url = f"/api/internal/deployments/{created.json()['id']}/events"
    payload = {"status": "success", "image_tag": "demo:deployment-1"}

    unauthorized = client.post(url, json=payload, headers={"X-BridgeOps-Callback-Token": "wrong"})
    assert unauthorized.status_code == 401

    accepted = client.post(
        url,
        json=payload,
        headers={"X-BridgeOps-Callback-Token": "test-callback-secret"},
    )

    assert accepted.status_code == 200
    deployment = client.get(f"/api/deployments/{created.json()['id']}").json()
    assert deployment["status"] == "success"
    assert deployment["image_tag"] == "demo:deployment-1"
    assert deployment["completed_at"] is not None


def test_callback_rejects_oversized_request_body(client):
    response = client.post(
        "/api/internal/deployments/unknown/events",
        content=b"x" * (64 * 1024 + 1),
        headers={"Content-Type": "application/json"},
    )

    assert response.status_code == 413


def test_deployment_trigger_is_idempotent_after_jenkins_accepts_it(client, monkeypatch):
    from app.services.jenkins_service import JenkinsQueueResult

    calls = []

    def fake_trigger(_deployment):
        calls.append(True)
        return JenkinsQueueResult(queue_id=None, queue_url=None)

    monkeypatch.setattr("app.routers.deployments.trigger_build", fake_trigger)
    created = client.post(
        "/api/deployments",
        json={
            "project_name": "demo",
            "repository_url": "https://github.com/example/demo",
            "branch": "main",
            "deployment_mode": "public",
            "target": "aws_ec2",
        },
    )
    deployment_id = created.json()["id"]

    first = client.post(f"/api/deployments/{deployment_id}/trigger")
    second = client.post(f"/api/deployments/{deployment_id}/trigger")

    assert first.status_code == 200
    assert second.status_code == 409
    assert len(calls) == 1


def test_deployment_trigger_fails_clearly_without_jenkins(client, monkeypatch):
    for name in (
        "JENKINS_URL",
        "JENKINS_JOB",
        "JENKINS_USER",
        "JENKINS_API_TOKEN",
        "GIT_REPOSITORY_ALLOWLIST",
    ):
        monkeypatch.delenv(name, raising=False)
    created = client.post(
        "/api/deployments",
        json={
            "project_name": "demo",
            "repository_url": "https://github.com/example/demo",
            "branch": "main",
            "deployment_mode": "public",
            "target": "aws_ec2",
        },
    )

    triggered = client.post(f"/api/deployments/{created.json()['id']}/trigger")

    assert triggered.status_code == 503
    assert "must be configured" in triggered.json()["detail"]
    updated = client.get(f"/api/deployments/{created.json()['id']}").json()
    assert updated["status"] == "failed"
    assert updated["error_message"] == triggered.json()["detail"]
