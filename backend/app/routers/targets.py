from fastapi import APIRouter

from app.adapters.aws_ec2 import EC2Target
from app.adapters.virtualbox import VirtualBoxTarget
from app.config import get_database_url, get_env

router = APIRouter(tags=["configuration", "targets"])


def configuration_status() -> dict[str, bool]:
    jenkins = all(
        get_env(name)
        for name in (
            "JENKINS_URL",
            "JENKINS_JOB",
            "JENKINS_USER",
            "JENKINS_API_TOKEN",
            "JENKINS_CALLBACK_TOKEN",
            "BACKEND_CALLBACK_URL",
            "GIT_REPOSITORY_ALLOWLIST",
        )
    )
    aws_ec2 = all(
        get_env(name)
        for name in ("AWS_REGION", "AWS_EC2_INSTANCE_ID", "AWS_EC2_HOST", "AWS_EC2_SSH_USER", "AWS_SECURITY_GROUP_ID")
    )
    aws_lambda = all(get_env(name) for name in ("AWS_REGION", "AWS_LAMBDA_FUNCTION_NAME"))
    virtualbox = all(get_env(name) for name in ("VIRTUALBOX_VM_NAME", "PRIVATE_VM_HOST", "PRIVATE_VM_SSH_USER"))
    return {
        "jenkins": jenkins,
        "aws_ec2": aws_ec2,
        "aws_lambda": aws_lambda,
        "virtualbox": virtualbox,
    }


@router.get("/api/config")
def get_config() -> dict[str, dict[str, bool]]:
    configured = configuration_status()
    configured["database"] = bool(get_database_url())
    return {
        "integrations": {
            **configured,
            "aws": configured["aws_ec2"] or configured["aws_lambda"],
        }
    }


@router.get("/api/targets")
def get_targets() -> list[dict[str, str | bool | None]]:
    configured = configuration_status()
    ec2_status = EC2Target().check()
    virtualbox_status = VirtualBoxTarget().check()
    return [
        {
            "id": ec2_status.id,
            "name": ec2_status.name,
            "configured": ec2_status.configured,
            "connected": ec2_status.connected,
            "status": ec2_status.status,
            "detail": ec2_status.detail,
        },
        {
            "id": virtualbox_status.id,
            "name": virtualbox_status.name,
            "configured": virtualbox_status.configured,
            "connected": virtualbox_status.connected,
            "status": virtualbox_status.status,
            "detail": virtualbox_status.detail,
        },
        {
            "id": "aws_lambda",
            "name": "AWS Lambda",
            "configured": configured["aws_lambda"],
            "connected": False,
            "status": "not_checked",
            "detail": None,
        },
    ]
