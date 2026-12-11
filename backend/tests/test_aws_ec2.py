from app.adapters.aws_ec2 import EC2Target


def configure_ec2(monkeypatch):
    monkeypatch.setenv("AWS_REGION", "ap-south-1")
    monkeypatch.setenv("AWS_EC2_INSTANCE_ID", "i-0123456789abcdef0")
    monkeypatch.setenv("AWS_EC2_HOST", "ec2.example.net")
    monkeypatch.setenv("AWS_EC2_SSH_USER", "ubuntu")
    monkeypatch.setenv("AWS_SECURITY_GROUP_ID", "sg-0123456789abcdef0")


class FakeEC2:
    def describe_instances(self, InstanceIds):
        return {
            "Reservations": [
                {
                    "Instances": [
                        {
                            "InstanceId": InstanceIds[0],
                            "State": {"Name": "running"},
                            "SecurityGroups": [{"GroupId": "sg-0123456789abcdef0"}],
                        }
                    ]
                }
            ]
        }

    def describe_security_groups(self, GroupIds):
        return {"SecurityGroups": [{"GroupId": GroupIds[0]}]}


def test_ec2_target_requires_complete_target_configuration(monkeypatch):
    for name in (
        "AWS_REGION",
        "AWS_EC2_INSTANCE_ID",
        "AWS_EC2_HOST",
        "AWS_EC2_SSH_USER",
        "AWS_SECURITY_GROUP_ID",
    ):
        monkeypatch.delenv(name, raising=False)
    status = EC2Target().check()

    assert status.configured is False
    assert status.connected is False
    assert status.status == "not_configured"


def test_ec2_target_reports_running_instance_and_attached_security_group(monkeypatch):
    configure_ec2(monkeypatch)
    target = EC2Target(client_factory=lambda *_args, **_kwargs: FakeEC2())

    status = target.check()

    assert status.configured is True
    assert status.connected is True
    assert status.status == "connected"


def test_ec2_target_never_reports_stopped_instance_connected(monkeypatch):
    configure_ec2(monkeypatch)

    class StoppedEC2(FakeEC2):
        def describe_instances(self, InstanceIds):
            return {
                "Reservations": [
                    {
                        "Instances": [
                            {
                                "State": {"Name": "stopped"},
                                "SecurityGroups": [{"GroupId": "sg-0123456789abcdef0"}],
                            }
                        ]
                    }
                ]
            }

    status = EC2Target(client_factory=lambda *_args, **_kwargs: StoppedEC2()).check()

    assert status.connected is False
    assert status.status == "stopped"


def test_ec2_target_detects_security_group_mismatch(monkeypatch):
    configure_ec2(monkeypatch)

    class MismatchedEC2(FakeEC2):
        def describe_instances(self, InstanceIds):
            response = super().describe_instances(InstanceIds)
            response["Reservations"][0]["Instances"][0]["SecurityGroups"] = [{"GroupId": "sg-other"}]
            return response

    status = EC2Target(client_factory=lambda *_args, **_kwargs: MismatchedEC2()).check()

    assert status.connected is False
    assert status.status == "misconfigured"
