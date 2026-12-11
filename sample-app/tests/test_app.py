from app import app


def test_health_returns_ok():
    response = app.test_client().get("/health")

    assert response.status_code == 200
    assert response.get_json() == {"status": "ok"}


def test_index_uses_environment_configuration(monkeypatch):
    monkeypatch.setenv("APP_VERSION", "test-release")
    monkeypatch.setenv("DEPLOYMENT_ENV", "test")

    response = app.test_client().get("/")

    assert response.status_code == 200
    assert response.get_json() == {
        "app": "BridgeOps sample application",
        "version": "test-release",
        "environment": "test",
    }
