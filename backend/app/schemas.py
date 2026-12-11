import ipaddress
from datetime import datetime
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator, model_validator


class DeploymentMode(str, Enum):
    public = "public"
    private = "private"
    hybrid = "hybrid"
    lambda_ = "lambda"


class DeploymentTarget(str, Enum):
    aws_ec2 = "aws_ec2"
    virtualbox = "virtualbox"
    both = "both"
    aws_lambda = "aws_lambda"


class DeploymentCreate(BaseModel):
    project_name: str = Field(min_length=1, max_length=100)
    repository_url: HttpUrl
    branch: str = Field(min_length=1, max_length=255, pattern=r"^[A-Za-z0-9][A-Za-z0-9._/-]*$")
    deployment_mode: DeploymentMode
    target: DeploymentTarget

    @field_validator("repository_url")
    @classmethod
    def reject_repository_credentials(cls, value: HttpUrl) -> HttpUrl:
        if value.username or value.password:
            raise ValueError("Repository URLs must not contain credentials")
        return value

    @field_validator("project_name", "branch")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Value must not be blank")
        return value

    @model_validator(mode="after")
    def mode_matches_target(self) -> "DeploymentCreate":
        expected = {
            DeploymentMode.public: DeploymentTarget.aws_ec2,
            DeploymentMode.private: DeploymentTarget.virtualbox,
            DeploymentMode.hybrid: DeploymentTarget.both,
            DeploymentMode.lambda_: DeploymentTarget.aws_lambda,
        }[self.deployment_mode]
        if self.target != expected:
            raise ValueError(f"{self.deployment_mode.value} deployments require target {expected.value}")
        return self


class DeploymentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    project_name: str
    repository_url: str
    branch: str
    deployment_mode: str
    target: str
    status: str
    jenkins_queue_id: str | None
    jenkins_build_number: int | None
    jenkins_build_url: str | None
    image_tag: str | None
    target_result: dict[str, Any]
    error_message: str | None
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None


class SecurityRuleInput(BaseModel):
    target: Literal["aws_ec2", "virtualbox"]
    name: str = Field(min_length=1, max_length=100)
    protocol: Literal["tcp", "udp"]
    port: int = Field(ge=1, le=65535)
    source_cidr: str = Field(min_length=1, max_length=64)
    description: str = Field(default="", max_length=500)
    enabled: bool = True

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Name must not be blank")
        return value

    @field_validator("description")
    @classmethod
    def normalize_description(cls, value: str) -> str:
        return value.strip()

    @field_validator("source_cidr")
    @classmethod
    def validate_source_cidr(cls, value: str) -> str:
        try:
            return str(ipaddress.ip_network(value, strict=False))
        except ValueError as exc:
            raise ValueError("source_cidr must be a valid IPv4 or IPv6 network") from exc

    @model_validator(mode="after")
    def reject_public_ssh(self) -> "SecurityRuleInput":
        if self.protocol == "tcp" and self.port == 22:
            network = ipaddress.ip_network(self.source_cidr)
            if network.prefixlen == 0:
                raise ValueError("SSH access must use a specific trusted source CIDR")
        return self


class SecurityRuleResponse(SecurityRuleInput):
    model_config = ConfigDict(from_attributes=True)

    id: str
    application_status: str
    applied_configuration: dict[str, Any] | None
    application_error: str | None
    last_applied_at: datetime | None
    created_at: datetime
    updated_at: datetime


class SecurityRuleEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    rule_id: str
    target: str
    action: str
    status: str
    message: str | None
    created_at: datetime


class ApplySecurityRuleRequest(BaseModel):
    confirm_public_access: bool = False


class CallbackEvent(BaseModel):
    status: Literal["queued", "running", "success", "failed", "cancelled"]
    jenkins_queue_id: str | None = Field(default=None, max_length=100)
    jenkins_build_number: int | None = Field(default=None, ge=1)
    jenkins_build_url: HttpUrl | None = None
    image_tag: str | None = Field(default=None, max_length=255)
    target_result: dict[str, Any] | None = None
    error_message: str | None = Field(default=None, max_length=2000)
