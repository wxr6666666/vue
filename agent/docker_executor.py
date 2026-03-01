from __future__ import annotations

import subprocess
import time
from pathlib import Path
from typing import Optional

from .models import CommandResult


class DockerExecutor:
    def __init__(self, logger, default_timeout_sec: int = 1200) -> None:
        self.logger = logger
        self.default_timeout_sec = default_timeout_sec

    def check_docker_available(self) -> CommandResult:
        return self.run(["docker", "--version"], timeout_sec=20)

    def run(
        self,
        command: list[str],
        cwd: Optional[Path] = None,
        timeout_sec: Optional[int] = None,
    ) -> CommandResult:
        start = time.time()
        timeout = timeout_sec or self.default_timeout_sec
        self.logger.debug("Executing command: %s", " ".join(command))

        try:
            proc = subprocess.run(
                command,
                cwd=str(cwd) if cwd else None,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            elapsed = time.time() - start
            return CommandResult(
                command=command,
                exit_code=proc.returncode,
                stdout=proc.stdout,
                stderr=proc.stderr,
                duration_sec=elapsed,
            )
        except subprocess.TimeoutExpired as exc:
            elapsed = time.time() - start
            return CommandResult(
                command=command,
                exit_code=124,
                stdout=exc.stdout or "",
                stderr=exc.stderr or "",
                duration_sec=elapsed,
                timed_out=True,
                error=f"Command timed out after {timeout}s",
            )
        except FileNotFoundError as exc:
            elapsed = time.time() - start
            return CommandResult(
                command=command,
                exit_code=127,
                stdout="",
                stderr="",
                duration_sec=elapsed,
                error=str(exc),
            )
        except OSError as exc:
            elapsed = time.time() - start
            return CommandResult(
                command=command,
                exit_code=1,
                stdout="",
                stderr="",
                duration_sec=elapsed,
                error=str(exc),
            )

    def build_image(self, repo_path: Path, dockerfile_path: Path, image_name: str) -> CommandResult:
        cmd = [
            "docker",
            "build",
            "-t",
            image_name,
            "-f",
            str(dockerfile_path),
            ".",
        ]
        return self.run(cmd, cwd=repo_path, timeout_sec=1800)

    def run_container(
        self,
        image_name: str,
        container_name: str,
        host_port: int,
        container_port: int,
    ) -> CommandResult:
        self.remove_container(container_name)
        cmd = [
            "docker",
            "run",
            "-d",
            "--name",
            container_name,
            "-p",
            f"{host_port}:{container_port}",
            image_name,
        ]
        return self.run(cmd, timeout_sec=120)

    def exec_in_container(
        self,
        container_name: str,
        shell_command: str,
        timeout_sec: int = 900,
    ) -> CommandResult:
        cmd = ["docker", "exec", container_name, "sh", "-lc", shell_command]
        return self.run(cmd, timeout_sec=timeout_sec)

    def get_logs(self, container_name: str, tail: int = 300) -> CommandResult:
        cmd = ["docker", "logs", "--tail", str(tail), container_name]
        return self.run(cmd, timeout_sec=60)

    def is_container_running(self, container_name: str) -> bool:
        cmd = ["docker", "inspect", "-f", "{{.State.Running}}", container_name]
        result = self.run(cmd, timeout_sec=20)
        return result.success and result.stdout.strip().lower() == "true"

    def remove_container(self, container_name: str) -> CommandResult:
        cmd = ["docker", "rm", "-f", container_name]
        return self.run(cmd, timeout_sec=60)
