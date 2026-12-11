from urllib.parse import parse_qs

import httpx
import pytest

from app.models import Deployment
from app.services.jenkins_service import JenkinsServiceError, trigger_build


def test_trigger_build_adds_crumb_auth_and_safe_parameters(monkeypatch):
    monkeypatch.setenv("JENKINS_URL", "https://jenkins.example")
    monkeypatch.setenv("JENKINS_JOB", "bridgeops-deploy")
    monkeypatch.setenv("JENKINS_USER", "bridgeops-api")
    monkeypatch.setenv("JENKINS_API_TOKEN", "test-token")
    monkeypatch.setenv("GIT_REPOSITORY_ALLOWLIST", "https://github.com/example/demo.git")
    requests = []

    def handle(request):
        requests.append(request)
        if request.url.path == "/crumbIssuer/api/json":
            return httpx.Response(200, json={"crumbRequestField": "Jenkins-Crumb", "crumb": "crumb-value"})
        return httpx.Response(201, headers={"Location": "https://jenkins.example/queue/item/42/"})

    deployment = Deployment(
        id="b3504b92-2f19-4d18-823c-a5c725982fc4",
        project_name="demo",
        repository_url="https://github.com/example/demo",
        branch="main",
        deployment_mode="public",
        target="aws_ec2",
    )
    result = trigger_build(deployment, transport=httpx.MockTransport(handle))

    assert result.queue_id == "42"
    assert result.queue_url == "https://jenkins.example/queue/item/42/"
    assert requests[0].headers["authorization"].startswith("Basic ")
    assert requests[1].headers["Jenkins-Crumb"] == "crumb-value"
    parameters = parse_qs(requests[1].content.decode())
    assert parameters["DEPLOYMENT_ID"] == [deployment.id]
    assert parameters["REPOSITORY_URL"] == [deployment.repository_url]
    assert parameters["DEPLOYMENT_TARGET"] == ["aws_ec2"]
    assert parameters["IMAGE_TAG"] == [f"deployment-{deployment.id}"]


def test_trigger_build_rejects_repository_outside_operator_allowlist(monkeypatch):
    monkeypatch.setenv("JENKINS_URL", "https://jenkins.example")
    monkeypatch.setenv("JENKINS_JOB", "bridgeops-deploy")
    monkeypatch.setenv("JENKINS_USER", "bridgeops-api")
    monkeypatch.setenv("JENKINS_API_TOKEN", "test-token")
    monkeypatch.setenv("GIT_REPOSITORY_ALLOWLIST", "https://github.com/example/trusted")
    deployment = Deployment(
        id="b3504b92-2f19-4d18-823c-a5c725982fc4",
        project_name="demo",
        repository_url="https://github.com/example/untrusted",
        branch="main",
        deployment_mode="public",
        target="aws_ec2",
    )

    with pytest.raises(JenkinsServiceError, match="allowlist"):
        trigger_build(deployment, transport=httpx.MockTransport(lambda _: pytest.fail("unexpected network request")))


def test_trigger_build_rejects_local_repository_host(monkeypatch):
    monkeypatch.setenv("JENKINS_URL", "https://jenkins.example")
    monkeypatch.setenv("JENKINS_JOB", "bridgeops-deploy")
    monkeypatch.setenv("JENKINS_USER", "bridgeops-api")
    monkeypatch.setenv("JENKINS_API_TOKEN", "test-token")
    monkeypatch.setenv("GIT_REPOSITORY_ALLOWLIST", "https://localhost/repo")
    deployment = Deployment(
        id="b3504b92-2f19-4d18-823c-a5c725982fc4",
        project_name="demo",
        repository_url="https://localhost/repo",
        branch="main",
        deployment_mode="public",
        target="aws_ec2",
    )

    with pytest.raises(JenkinsServiceError, match="local or metadata"):
        trigger_build(deployment, transport=httpx.MockTransport(lambda _: pytest.fail("unexpected network request")))
