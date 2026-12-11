import ipaddress
import subprocess

import pytest

from app.services.firewall_service import AwsSecurityGroupFirewall, FirewallOperationError, UfwFirewall


class FakeSecurityGroup:
    def __init__(self):
        self.permissions = []

    def describe_security_groups(self, GroupIds):
        assert GroupIds == ["sg-0123456789abcdef0"]
        return {"SecurityGroups": [{"GroupId": GroupIds[0], "IpPermissions": self.permissions}]}

    def authorize_security_group_ingress(self, GroupId, IpPermissions):
        assert GroupId == "sg-0123456789abcdef0"
        self.permissions.extend(IpPermissions)

    def revoke_security_group_ingress(self, GroupId, IpPermissions):
        assert GroupId == "sg-0123456789abcdef0"
        permission = IpPermissions[0]
        self.permissions = [
            current
            for current in self.permissions
            if not (
                current.get("IpProtocol") == permission["IpProtocol"]
                and current.get("FromPort") == permission["FromPort"]
                and current.get("ToPort") == permission["ToPort"]
                and current.get("IpRanges", []) == permission.get("IpRanges", [])
                and current.get("Ipv6Ranges", []) == permission.get("Ipv6Ranges", [])
            )
        ]


def test_aws_firewall_is_idempotent_and_removes_only_the_exact_permission(monkeypatch):
    monkeypatch.setenv("AWS_REGION", "ap-south-1")
    monkeypatch.setenv("AWS_SECURITY_GROUP_ID", "sg-0123456789abcdef0")
    client = FakeSecurityGroup()
    firewall = AwsSecurityGroupFirewall(client_factory=lambda *_args, **_kwargs: client)
    first = {"target": "aws_ec2", "protocol": "tcp", "port": 443, "source_cidr": "192.0.2.0/24"}
    second = {"target": "aws_ec2", "protocol": "tcp", "port": 8443, "source_cidr": "198.51.100.8/32"}

    firewall.apply(first)
    firewall.apply(first)
    firewall.apply(second)
    firewall.remove(first)

    assert len(client.permissions) == 1
    assert client.permissions[0]["FromPort"] == 8443


def test_aws_firewall_uses_ipv6_ranges(monkeypatch):
    monkeypatch.setenv("AWS_REGION", "ap-south-1")
    monkeypatch.setenv("AWS_SECURITY_GROUP_ID", "sg-0123456789abcdef0")
    client = FakeSecurityGroup()
    firewall = AwsSecurityGroupFirewall(client_factory=lambda *_args, **_kwargs: client)

    firewall.apply(
        {"target": "aws_ec2", "protocol": "udp", "port": 5353, "source_cidr": "2001:db8::1/128"}
    )

    assert client.permissions[0]["Ipv6Ranges"] == [{"CidrIpv6": "2001:db8::1/128"}]
    assert ipaddress.ip_network(client.permissions[0]["Ipv6Ranges"][0]["CidrIpv6"]).version == 6


def test_aws_firewall_enforces_and_preserves_configured_admin_ssh(monkeypatch):
    monkeypatch.setenv("ADMIN_SSH_CIDR", "192.0.2.25/32")
    firewall = AwsSecurityGroupFirewall(
        client_factory=lambda *_args, **_kwargs: pytest.fail("SSH policy must be checked before AWS access")
    )
    trusted_ssh = {
        "target": "aws_ec2",
        "protocol": "tcp",
        "port": 22,
        "source_cidr": "192.0.2.25/32",
    }

    with pytest.raises(FirewallOperationError, match="Refusing to remove"):
        firewall.remove(trusted_ssh)
    with pytest.raises(FirewallOperationError, match="configured administrator CIDR"):
        firewall.apply({**trusted_ssh, "source_cidr": "198.51.100.10/32"})


def test_ufw_uses_strict_host_key_and_argument_list(monkeypatch, tmp_path):
    key_path = tmp_path / "vm-key"
    key_path.write_text("test-only")
    monkeypatch.setenv("PRIVATE_VM_HOST", "192.0.2.10")
    monkeypatch.setenv("PRIVATE_VM_SSH_USER", "bridgeops")
    monkeypatch.setenv("PRIVATE_VM_FIREWALL_SSH_KEY_PATH", str(key_path))
    monkeypatch.setenv("ADMIN_SSH_CIDR", "192.0.2.25/32")
    monkeypatch.setattr("app.services.firewall_service.shutil.which", lambda _: "ssh")
    calls = []

    def runner(arguments, **kwargs):
        calls.append((arguments, kwargs))
        output = "Status: active\n" if arguments[-1] == "status" else ""
        return subprocess.CompletedProcess(arguments, 0, output, "")

    firewall = UfwFirewall(command_runner=runner)
    firewall.apply(
        {"target": "virtualbox", "protocol": "tcp", "port": 443, "source_cidr": "198.51.100.10/32"}
    )

    assert calls[0][0][-4:] == ["sudo", "-n", "ufw", "status"]
    assert "BatchMode=yes" in calls[0][0]
    assert "StrictHostKeyChecking=yes" in calls[0][0]
    assert calls[1][0][-10:] == [
        "ufw", "allow", "from", "198.51.100.10/32", "to", "any", "port", "443", "proto", "tcp"
    ]
    assert calls[1][1]["timeout"] == 20
    firewall.remove(
        {"target": "virtualbox", "protocol": "tcp", "port": 443, "source_cidr": "198.51.100.10/32"}
    )
    assert calls[3][0][-14:] == [
        "sudo", "-n", "ufw", "--force", "delete", "allow", "from", "198.51.100.10/32",
        "to", "any", "port", "443", "proto", "tcp",
    ]


def test_ufw_refuses_ssh_rule_outside_configured_admin_cidr(monkeypatch, tmp_path):
    key_path = tmp_path / "vm-key"
    key_path.write_text("test-only")
    monkeypatch.setenv("PRIVATE_VM_HOST", "192.0.2.10")
    monkeypatch.setenv("PRIVATE_VM_SSH_USER", "bridgeops")
    monkeypatch.setenv("PRIVATE_VM_FIREWALL_SSH_KEY_PATH", str(key_path))
    monkeypatch.setenv("ADMIN_SSH_CIDR", "192.0.2.25/32")

    with pytest.raises(FirewallOperationError, match="configured administrator CIDR"):
        UfwFirewall(command_runner=lambda *_args, **_kwargs: pytest.fail("SSH must not be attempted")).apply(
            {"target": "virtualbox", "protocol": "tcp", "port": 22, "source_cidr": "203.0.113.8/32"}
        )


def test_security_rule_api_requires_explicit_confirmation_for_world_access(client, monkeypatch):
    created = client.post(
        "/api/security/rules",
        json={
            "target": "aws_ec2",
            "name": "public-web",
            "protocol": "tcp",
            "port": 443,
            "source_cidr": "0.0.0.0/0",
        },
    )
    assert created.status_code == 201
    monkeypatch.setattr(
        "app.routers.security.apply_firewall_rule",
        lambda *_args, **_kwargs: pytest.fail("Unconfirmed public rules must not reach the adapter"),
    )

    response = client.post(f"/api/security/rules/{created.json()['id']}/apply", json={})

    assert response.status_code == 400
    assert "explicit confirmation" in response.json()["detail"]


def test_security_rule_api_applies_world_access_only_after_confirmation(client, monkeypatch):
    monkeypatch.setattr(
        "app.routers.security.apply_firewall_rule",
        lambda rule, _previous: {
            "target": rule.target,
            "protocol": rule.protocol,
            "port": rule.port,
            "source_cidr": rule.source_cidr,
        },
    )
    created = client.post(
        "/api/security/rules",
        json={
            "target": "aws_ec2",
            "name": "public-web",
            "protocol": "tcp",
            "port": 443,
            "source_cidr": "0.0.0.0/0",
        },
    )

    response = client.post(
        f"/api/security/rules/{created.json()['id']}/apply",
        json={"confirm_public_access": True},
    )

    assert response.status_code == 200
    assert response.json()["application_status"] == "applied"


def test_security_rule_apply_update_and_delete_preserve_exact_applied_state(client, monkeypatch):
    removed = []

    def apply_fake(rule, previous):
        current = {
            "target": rule.target,
            "protocol": rule.protocol,
            "port": rule.port,
            "source_cidr": rule.source_cidr,
        }
        if previous and previous != current:
            removed.append(previous)
        return current

    class FakeFirewall:
        def remove(self, configuration):
            removed.append(configuration)

    monkeypatch.setattr("app.routers.security.apply_firewall_rule", apply_fake)
    monkeypatch.setattr("app.routers.security.firewall_for", lambda _target: FakeFirewall())
    payload = {
        "target": "aws_ec2",
        "name": "web",
        "protocol": "tcp",
        "port": 443,
        "source_cidr": "192.0.2.10/32",
    }
    created = client.post("/api/security/rules", json=payload)
    rule_id = created.json()["id"]

    applied = client.post(f"/api/security/rules/{rule_id}/apply", json={})
    assert applied.status_code == 200
    assert applied.json()["application_status"] == "applied"
    assert applied.json()["last_applied_at"] is not None

    updated = client.put(f"/api/security/rules/{rule_id}", json={**payload, "port": 8443})
    assert updated.json()["application_status"] == "out_of_sync"
    assert client.delete(f"/api/security/rules/{rule_id}").status_code == 409

    reapplied = client.post(f"/api/security/rules/{rule_id}/apply", json={})
    assert reapplied.status_code == 200
    assert reapplied.json()["applied_configuration"]["port"] == 8443
    assert client.delete(f"/api/security/rules/{rule_id}").status_code == 204
    assert removed == [
        {"target": "aws_ec2", "protocol": "tcp", "port": 443, "source_cidr": "192.0.2.10/32"},
        {"target": "aws_ec2", "protocol": "tcp", "port": 8443, "source_cidr": "192.0.2.10/32"},
    ]
    events = client.get("/api/security/rules/events")
    assert events.status_code == 200
    assert sorted(event["action"] for event in events.json()) == ["apply", "apply", "revoke"]
    assert all(event["status"] == "success" and event["created_at"] for event in events.json())


def test_security_rule_api_rejects_world_ssh_rule(client):
    response = client.post(
        "/api/security/rules",
        json={
            "target": "virtualbox",
            "name": "unsafe-ssh",
            "protocol": "tcp",
            "port": 22,
            "source_cidr": "::/0",
        },
    )

    assert response.status_code == 422


def test_unconfigured_firewall_failure_is_saved_and_visible(client, monkeypatch):
    monkeypatch.setenv("AWS_REGION", "")
    monkeypatch.setenv("AWS_SECURITY_GROUP_ID", "")
    created = client.post(
        "/api/security/rules",
        json={
            "target": "aws_ec2",
            "name": "web",
            "protocol": "tcp",
            "port": 443,
            "source_cidr": "192.0.2.10/32",
        },
    )
    rule_id = created.json()["id"]

    result = client.post(f"/api/security/rules/{rule_id}/apply", json={})
    saved = client.get("/api/security/rules").json()[0]
    audit = client.get("/api/security/rules/events").json()[0]

    assert result.status_code == 503
    assert saved["application_status"] == "failed"
    assert "Security Group" in saved["application_error"]
    assert audit["status"] == "failed"
    assert audit["target"] == "aws_ec2"
