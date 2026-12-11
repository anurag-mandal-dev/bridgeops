import subprocess

from app.adapters.virtualbox import VirtualBoxTarget


def configure_vm(monkeypatch, auto_start="false"):
    monkeypatch.setenv("VIRTUALBOX_VM_NAME", "BridgeOps-Ubuntu")
    monkeypatch.setenv("PRIVATE_VM_HOST", "192.168.56.10")
    monkeypatch.setenv("PRIVATE_VM_SSH_USER", "bridgeops")
    monkeypatch.setenv("VBOXMANAGE_PATH", "C:\\Program Files\\Oracle\\VirtualBox\\VBoxManage.exe")
    monkeypatch.setenv("VIRTUALBOX_AUTO_START", auto_start)


def test_virtualbox_requires_server_side_vm_configuration(monkeypatch):
    for name in ("VIRTUALBOX_VM_NAME", "PRIVATE_VM_HOST", "PRIVATE_VM_SSH_USER"):
        monkeypatch.delenv(name, raising=False)

    status = VirtualBoxTarget().check()

    assert status.configured is False
    assert status.connected is False
    assert status.status == "not_configured"


def test_virtualbox_runs_allowlisted_show_command_and_checks_ssh(monkeypatch):
    configure_vm(monkeypatch)
    calls = []

    def run(arguments, **kwargs):
        calls.append((arguments, kwargs))
        return subprocess.CompletedProcess(arguments, 0, 'VMState="running"\n', "")

    target = VirtualBoxTarget(
        command_runner=run,
        ssh_probe=lambda host, port, timeout: host == "192.168.56.10" and port == 22,
        sleeper=lambda _seconds: None,
    )

    status = target.check()

    assert status.connected is True
    assert status.status == "connected"
    assert calls[0][0] == [
        "C:\\Program Files\\Oracle\\VirtualBox\\VBoxManage.exe",
        "showvminfo",
        "BridgeOps-Ubuntu",
        "--machinereadable",
    ]
    assert calls[0][1]["timeout"] == 10
    assert calls[0][1]["check"] is False


def test_virtualbox_does_not_start_powered_off_vm_without_opt_in(monkeypatch):
    configure_vm(monkeypatch)
    commands = []

    def run(arguments, **kwargs):
        commands.append(arguments)
        return subprocess.CompletedProcess(arguments, 0, 'VMState="poweroff"\n', "")

    status = VirtualBoxTarget(command_runner=run, sleeper=lambda _seconds: None).check()

    assert status.status == "poweroff"
    assert all("startvm" not in arguments for arguments in commands)


def test_virtualbox_auto_start_uses_configured_vm_and_waits_for_ssh(monkeypatch):
    configure_vm(monkeypatch, auto_start="true")
    commands = []

    def run(arguments, **kwargs):
        commands.append(arguments)
        state = "poweroff" if len(commands) == 1 else "running"
        return subprocess.CompletedProcess(arguments, 0, f'VMState="{state}"\n', "")

    status = VirtualBoxTarget(
        command_runner=run,
        ssh_probe=lambda _host, _port, _timeout: True,
        sleeper=lambda _seconds: None,
    ).check()

    assert status.connected is True
    assert commands[1][1:] == ["startvm", "BridgeOps-Ubuntu", "--type", "headless"]
