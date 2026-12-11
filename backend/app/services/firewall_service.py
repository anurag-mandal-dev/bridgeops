import ipaddress
import re
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.config import get_env

RuleConfiguration = dict[str, Any]
CommandRunner = Callable[..., subprocess.CompletedProcess[str]]


class FirewallOperationError(RuntimeError):
    pass


def validate_admin_ssh_rule(rule: RuleConfiguration, *, removing: bool = False) -> None:
    if rule["protocol"] != "tcp" or rule["port"] != 22:
        return
    configured_cidr = get_env("ADMIN_SSH_CIDR")
    if not configured_cidr:
        raise FirewallOperationError("Configure ADMIN_SSH_CIDR before changing SSH rules")
    try:
        admin_network = ipaddress.ip_network(configured_cidr, strict=False)
        rule_network = ipaddress.ip_network(rule["source_cidr"], strict=False)
    except ValueError as exc:
        raise FirewallOperationError("Configured or requested SSH CIDR is invalid") from exc
    if admin_network.prefixlen == 0:
        raise FirewallOperationError("ADMIN_SSH_CIDR must not allow SSH from all IP addresses")
    if removing:
        if rule_network == admin_network:
            raise FirewallOperationError("Refusing to remove the configured administrator SSH access")
    elif rule_network != admin_network:
        raise FirewallOperationError("SSH rules must use the configured administrator CIDR")


def rule_configuration(rule: Any) -> RuleConfiguration:
    return {
        "target": rule.target,
        "protocol": rule.protocol,
        "port": rule.port,
        "source_cidr": rule.source_cidr,
    }


def same_permission(left: RuleConfiguration, right: RuleConfiguration) -> bool:
    return all(left.get(field) == right.get(field) for field in ("target", "protocol", "port", "source_cidr"))


class AwsSecurityGroupFirewall:
    def __init__(self, client_factory: Callable[..., Any] | None = None):
        self.client_factory = client_factory or boto3.client

    def _configuration(self) -> tuple[str, str]:
        region = get_env("AWS_REGION")
        group_id = get_env("AWS_SECURITY_GROUP_ID")
        if not region or not group_id:
            raise FirewallOperationError("AWS region and the configured Security Group are required")
        return region, group_id

    @staticmethod
    def _permission(rule: RuleConfiguration) -> tuple[dict[str, Any], str, str]:
        network = ipaddress.ip_network(rule["source_cidr"], strict=False)
        permission: dict[str, Any] = {
            "IpProtocol": rule["protocol"],
            "FromPort": rule["port"],
            "ToPort": rule["port"],
        }
        if network.version == 4:
            permission["IpRanges"] = [{"CidrIp": str(network)}]
            return permission, "IpRanges", "CidrIp"
        permission["Ipv6Ranges"] = [{"CidrIpv6": str(network)}]
        return permission, "Ipv6Ranges", "CidrIpv6"

    def _client(self) -> tuple[Any, str]:
        region, group_id = self._configuration()
        try:
            client = self.client_factory(
                "ec2",
                region_name=region,
                config=Config(connect_timeout=3, read_timeout=8, retries={"max_attempts": 1}),
            )
        except (BotoCoreError, ClientError) as exc:
            raise FirewallOperationError(f"AWS firewall client could not be configured ({type(exc).__name__})") from exc
        return client, group_id

    def _permission_exists(self, client: Any, group_id: str, permission: dict[str, Any], range_key: str, cidr_key: str) -> bool:
        response = client.describe_security_groups(GroupIds=[group_id])
        groups = response.get("SecurityGroups", [])
        if not groups:
            raise FirewallOperationError("Configured AWS Security Group was not found")
        expected = permission[range_key][0][cidr_key]
        for existing in groups[0].get("IpPermissions", []):
            if (
                existing.get("IpProtocol") == permission["IpProtocol"]
                and existing.get("FromPort") == permission["FromPort"]
                and existing.get("ToPort") == permission["ToPort"]
                and any(item.get(cidr_key) == expected for item in existing.get(range_key, []))
            ):
                return True
        return False

    def apply(self, rule: RuleConfiguration) -> None:
        validate_admin_ssh_rule(rule)
        client, group_id = self._client()
        permission, range_key, cidr_key = self._permission(rule)
        try:
            if not self._permission_exists(client, group_id, permission, range_key, cidr_key):
                client.authorize_security_group_ingress(GroupId=group_id, IpPermissions=[permission])
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code")
            if code != "InvalidPermission.Duplicate":
                raise FirewallOperationError(f"AWS rejected the ingress rule ({code or 'ClientError'})") from exc
        except BotoCoreError as exc:
            raise FirewallOperationError(f"AWS firewall request failed ({type(exc).__name__})") from exc

    def remove(self, rule: RuleConfiguration) -> None:
        validate_admin_ssh_rule(rule, removing=True)
        client, group_id = self._client()
        permission, range_key, cidr_key = self._permission(rule)
        try:
            if self._permission_exists(client, group_id, permission, range_key, cidr_key):
                client.revoke_security_group_ingress(GroupId=group_id, IpPermissions=[permission])
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code")
            if code != "InvalidPermission.NotFound":
                raise FirewallOperationError(f"AWS rejected the exact rule removal ({code or 'ClientError'})") from exc
        except BotoCoreError as exc:
            raise FirewallOperationError(f"AWS firewall request failed ({type(exc).__name__})") from exc


class UfwFirewall:
    def __init__(self, command_runner: CommandRunner | None = None):
        self.command_runner = command_runner or subprocess.run

    def _settings(self) -> tuple[str, str, str, str]:
        host = get_env("PRIVATE_VM_HOST") or ""
        user = get_env("PRIVATE_VM_SSH_USER") or ""
        key_path = get_env("PRIVATE_VM_FIREWALL_SSH_KEY_PATH") or ""
        ssh = shutil.which("ssh")
        if not host or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]{0,252}", host):
            raise FirewallOperationError("A valid configured private VM host is required for UFW")
        if not user or not re.fullmatch(r"[a-z_][a-z0-9_-]{0,31}", user):
            raise FirewallOperationError("A valid configured private VM SSH user is required for UFW")
        if not key_path or not Path(key_path).is_file():
            raise FirewallOperationError("Configure PRIVATE_VM_FIREWALL_SSH_KEY_PATH with a protected SSH key file")
        if not ssh:
            raise FirewallOperationError("OpenSSH client is required for UFW operations")
        return ssh, f"{user}@{host}", key_path, host

    def _run(self, *remote_arguments: str) -> str:
        ssh, destination, key_path, _ = self._settings()
        try:
            result = self.command_runner(
                [
                    ssh,
                    "-i",
                    key_path,
                    "-o",
                    "BatchMode=yes",
                    "-o",
                    "StrictHostKeyChecking=yes",
                    "-o",
                    "ConnectTimeout=5",
                    destination,
                    *remote_arguments,
                ],
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise FirewallOperationError(f"UFW SSH command could not complete ({type(exc).__name__})") from exc
        if result.returncode != 0:
            raise FirewallOperationError("UFW SSH command failed; verify host-key trust, key access, and passwordless sudo")
        return result.stdout

    def _ensure_active(self) -> None:
        status_text = self._run("sudo", "-n", "ufw", "status")
        if not status_text.strip().lower().startswith("status: active"):
            raise FirewallOperationError("UFW is not active on the configured private VM")

    def apply(self, rule: RuleConfiguration) -> None:
        validate_admin_ssh_rule(rule)
        self._ensure_active()
        self._run(
            "sudo", "-n", "ufw", "allow", "from", rule["source_cidr"],
            "to", "any", "port", str(rule["port"]), "proto", rule["protocol"],
        )

    def remove(self, rule: RuleConfiguration) -> None:
        validate_admin_ssh_rule(rule, removing=True)
        self._ensure_active()
        self._run(
            "sudo", "-n", "ufw", "--force", "delete", "allow", "from", rule["source_cidr"],
            "to", "any", "port", str(rule["port"]), "proto", rule["protocol"],
        )


def firewall_for(target: str) -> AwsSecurityGroupFirewall | UfwFirewall:
    if target == "aws_ec2":
        return AwsSecurityGroupFirewall()
    if target == "virtualbox":
        return UfwFirewall()
    raise FirewallOperationError("Unsupported firewall target")


def apply_rule(rule: Any, previous: RuleConfiguration | None) -> RuleConfiguration | None:
    current = rule_configuration(rule) if rule.enabled else None
    if previous and (current is None or not same_permission(previous, current)):
        firewall_for(previous["target"]).remove(previous)
    if current:
        firewall_for(current["target"]).apply(current)
    return current


def is_world_cidr(cidr: str) -> bool:
    network = ipaddress.ip_network(cidr, strict=False)
    return network.prefixlen == 0
