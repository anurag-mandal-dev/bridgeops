import ipaddress
import re
from dataclasses import dataclass
from urllib.parse import quote, urlsplit, urlunsplit

import httpx

from app.config import get_env
from app.models import Deployment


class JenkinsNotConfiguredError(Exception):
    pass


class JenkinsServiceError(Exception):
    pass


@dataclass(frozen=True)
class JenkinsQueueResult:
    queue_id: str | None
    queue_url: str | None


def _canonical_repository_url(value: str) -> str:
    parsed = urlsplit(value)
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        raise JenkinsServiceError("Repository URLs must use HTTPS")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise JenkinsServiceError("Repository URLs must not contain credentials, query strings, or fragments")
    hostname = parsed.hostname.lower()
    if hostname in {"localhost", "metadata.google.internal", "host.docker.internal"} or hostname.endswith((".localhost", ".local", ".internal")):
        raise JenkinsServiceError("Repository host must not be a local or metadata endpoint")
    try:
        address = ipaddress.ip_address(hostname)
    except ValueError:
        address = None
    if address is not None and not address.is_global:
        raise JenkinsServiceError("Repository host must not be a local or private IP address")
    path = parsed.path.rstrip("/")
    if path.endswith(".git"):
        path = path[:-4]
    return urlunsplit(("https", hostname, path, "", ""))


def _validate_repository(repository_url: str) -> None:
    allowed_values = [value.strip() for value in (get_env("GIT_REPOSITORY_ALLOWLIST") or "").split(",") if value.strip()]
    if not allowed_values:
        raise JenkinsNotConfiguredError("GIT_REPOSITORY_ALLOWLIST is not configured")
    repository = _canonical_repository_url(repository_url)
    allowed = {_canonical_repository_url(value) for value in allowed_values}
    if repository not in allowed:
        raise JenkinsServiceError("Repository URL is not in the configured allowlist")


def _job_url(base_url: str, job_name: str) -> str:
    job_segments = [segment for segment in job_name.split("/") if segment]
    if not job_segments:
        raise JenkinsNotConfiguredError("JENKINS_JOB is not configured")
    return f"{base_url}/" + "/".join(f"job/{quote(segment, safe='')}" for segment in job_segments)


def trigger_build(deployment: Deployment, transport: httpx.BaseTransport | None = None) -> JenkinsQueueResult:
    base_url = (get_env("JENKINS_URL") or "").rstrip("/")
    username = get_env("JENKINS_USER")
    api_token = get_env("JENKINS_API_TOKEN")
    job_name = get_env("JENKINS_JOB")
    if not all((base_url, username, api_token, job_name)):
        raise JenkinsNotConfiguredError("Jenkins URL, job, user, and API token must be configured")

    parsed_base = urlsplit(base_url)
    if parsed_base.scheme not in {"http", "https"} or not parsed_base.hostname or parsed_base.username or parsed_base.password:
        raise JenkinsNotConfiguredError("JENKINS_URL must be an HTTP(S) URL without embedded credentials")
    _validate_repository(deployment.repository_url)

    if (
        not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,254}", deployment.branch)
        or ".." in deployment.branch
        or "//" in deployment.branch
        or deployment.branch.endswith(("/", "."))
        or "@{" in deployment.branch
    ):
        raise JenkinsServiceError("Branch name contains unsupported characters")

    job_url = _job_url(base_url, job_name)
    image_tag = f"deployment-{deployment.id}"
    parameters = {
        "DEPLOYMENT_ID": deployment.id,
        "REPOSITORY_URL": deployment.repository_url,
        "BRANCH": deployment.branch,
        "DEPLOYMENT_MODE": deployment.deployment_mode,
        "DEPLOYMENT_TARGET": deployment.target,
        "IMAGE_TAG": image_tag,
    }

    try:
        with httpx.Client(
            auth=(username, api_token),
            timeout=httpx.Timeout(10.0, connect=5.0),
            follow_redirects=False,
            transport=transport,
        ) as client:
            crumb_response = client.get(f"{base_url}/crumbIssuer/api/json")
            headers: dict[str, str] = {}
            if crumb_response.status_code == httpx.codes.OK:
                crumb = crumb_response.json()
                crumb_field = crumb.get("crumbRequestField")
                crumb_value = crumb.get("crumb")
                if not isinstance(crumb_field, str) or not crumb_field or not isinstance(crumb_value, str):
                    raise JenkinsServiceError("Jenkins returned an invalid CSRF crumb")
                headers[crumb_field] = crumb_value
            elif crumb_response.status_code != httpx.codes.NOT_FOUND:
                raise JenkinsServiceError(f"Jenkins crumb endpoint returned HTTP {crumb_response.status_code}")

            response = client.post(f"{job_url}/buildWithParameters", data=parameters, headers=headers)
            if response.status_code not in {200, 201, 202, 302}:
                raise JenkinsServiceError(f"Jenkins rejected the build request with HTTP {response.status_code}")
            location = response.headers.get("Location", "")
    except httpx.TimeoutException as exc:
        raise JenkinsServiceError("Jenkins request timed out") from exc
    except httpx.RequestError as exc:
        raise JenkinsServiceError("Jenkins could not be reached") from exc

    queue_id = None
    queue_url = None
    if location:
        location_parts = urlsplit(location)
        if location_parts.netloc and location_parts.netloc.lower() != parsed_base.netloc.lower():
            raise JenkinsServiceError("Jenkins returned an unsafe queue URL")
        match = re.search(r"/queue/item/(\d+)/?", location_parts.path)
        if match:
            queue_id = match.group(1)
            queue_url = f"{base_url}/queue/item/{queue_id}/"
    return JenkinsQueueResult(queue_id=queue_id, queue_url=queue_url)
