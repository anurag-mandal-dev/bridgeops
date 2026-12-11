import shutil
import socket
import subprocess
import time
from collections.abc import Callable

from app.adapters.base import TargetStatus
from app.config import get_env

CommandRunner = Callable[..., subprocess.CompletedProcess[str]]


class VirtualBoxTarget:
    def __init__(
        self,
        command_runner: CommandRunner | None = None,
        ssh_probe: Callable[[str, int, float], bool] | None = None,
        sleeper: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.command_runner = command_runner or subprocess.run
        self.ssh_probe = ssh_probe or self._probe_ssh
        self.sleeper = sleeper
        self.clock = clock

    @staticmethod
    def _probe_ssh(host: str, port: int, timeout: float) -> bool:
        try:
            with socket.create_connection((host, port), timeout=timeout):
                return True
        except OSError:
            return False

    @staticmethod
    def _vm_state(output: str) -> str:
        for line in output.splitlines():
            if line.startswith("VMState="):
                return line.partition("=")[2].strip().strip('"').lower()
        return "unknown"

    def _run(self, executable: str, *arguments: str, timeout: int = 10) -> str:
        result = self.command_runner(
            [executable, *arguments],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        if result.returncode != 0:
            raise OSError("VBoxManage command failed")
        return result.stdout

    def check(self) -> TargetStatus:
        vm_name = get_env("VIRTUALBOX_VM_NAME")
        host = get_env("PRIVATE_VM_HOST")
        user = get_env("PRIVATE_VM_SSH_USER")
        if not all((vm_name, host, user)):
            return TargetStatus("virtualbox", "VirtualBox Ubuntu", False, False, "not_configured")

        executable = get_env("VBOXMANAGE_PATH") or shutil.which("VBoxManage") or "VBoxManage"
        try:
            state = self._vm_state(self._run(executable, "showvminfo", vm_name, "--machinereadable"))
            if state in {"poweroff", "aborted"} and (get_env("VIRTUALBOX_AUTO_START") or "").lower() == "true":
                self._run(executable, "startvm", vm_name, "--type", "headless", timeout=30)
                state = self._wait_for_running(executable, vm_name, timeout=60)
            if state != "running":
                return TargetStatus("virtualbox", "VirtualBox Ubuntu", True, False, state, f"VM state is {state}")
        except (OSError, subprocess.TimeoutExpired) as exc:
            return TargetStatus(
                "virtualbox",
                "VirtualBox Ubuntu",
                True,
                False,
                "unavailable",
                f"VBoxManage check failed ({type(exc).__name__}); verify the configured path and VM name",
            )

        deadline = self.clock() + 30
        while self.clock() < deadline:
            if self.ssh_probe(host, 22, 2):
                return TargetStatus("virtualbox", "VirtualBox Ubuntu", True, True, "connected")
            self.sleeper(2)
        return TargetStatus(
            "virtualbox",
            "VirtualBox Ubuntu",
            True,
            False,
            "ssh_unreachable",
            "The guest is running but its configured SSH endpoint is not reachable",
        )

    def _wait_for_running(self, executable: str, vm_name: str, timeout: int) -> str:
        deadline = self.clock() + timeout
        while self.clock() < deadline:
            state = self._vm_state(self._run(executable, "showvminfo", vm_name, "--machinereadable"))
            if state == "running":
                return state
            self.sleeper(2)
        return "start_timeout"
