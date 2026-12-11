from collections.abc import Callable
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.adapters.base import TargetError, TargetStatus
from app.config import get_env


class EC2Target:
    def __init__(self, client_factory: Callable[..., Any] | None = None):
        self.client_factory = client_factory or boto3.client

    def check(self) -> TargetStatus:
        settings = {
            "region": get_env("AWS_REGION"),
            "instance_id": get_env("AWS_EC2_INSTANCE_ID"),
            "host": get_env("AWS_EC2_HOST"),
            "user": get_env("AWS_EC2_SSH_USER"),
            "security_group_id": get_env("AWS_SECURITY_GROUP_ID"),
        }
        if not all(settings.values()):
            return TargetStatus("aws_ec2", "AWS EC2", False, False, "not_configured")

        try:
            ec2 = self.client_factory(
                "ec2",
                region_name=settings["region"],
                config=Config(connect_timeout=3, read_timeout=5, retries={"max_attempts": 1}),
            )
            response = ec2.describe_instances(InstanceIds=[settings["instance_id"]])
            instances = [
                instance
                for reservation in response.get("Reservations", [])
                for instance in reservation.get("Instances", [])
            ]
            if not instances:
                return TargetStatus("aws_ec2", "AWS EC2", True, False, "unavailable", "Configured EC2 instance was not found")
            instance = instances[0]
            groups = {group.get("GroupId") for group in instance.get("SecurityGroups", [])}
            if settings["security_group_id"] not in groups:
                return TargetStatus(
                    "aws_ec2",
                    "AWS EC2",
                    True,
                    False,
                    "misconfigured",
                    "Configured Security Group is not attached to the EC2 instance",
                )
            state = instance.get("State", {}).get("Name", "unknown")
            if state != "running":
                return TargetStatus("aws_ec2", "AWS EC2", True, False, state, f"EC2 instance state is {state}")
            ec2.describe_security_groups(GroupIds=[settings["security_group_id"]])
        except (BotoCoreError, ClientError) as exc:
            return TargetStatus(
                "aws_ec2",
                "AWS EC2",
                True,
                False,
                "unavailable",
                f"AWS EC2 query failed ({type(exc).__name__}); check the configured region and IAM permissions",
            )
        return TargetStatus("aws_ec2", "AWS EC2", True, True, "connected")


__all__ = ["EC2Target", "TargetError", "TargetStatus"]
