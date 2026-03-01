from __future__ import annotations

from .docker_executor import DockerExecutor
from .models import TestRunResult


class TestRunner:
    def __init__(self, docker_executor: DockerExecutor, logger) -> None:
        self.docker_executor = docker_executor
        self.logger = logger

    def run_in_container(
        self,
        container_name: str,
        test_command: str,
        timeout_sec: int = 900,
    ) -> TestRunResult:
        result = self.docker_executor.exec_in_container(
            container_name=container_name,
            shell_command=test_command,
            timeout_sec=timeout_sec,
        )
        success = result.success
        self.logger.info("Test command finished: success=%s exit_code=%s", success, result.exit_code)
        return TestRunResult(
            success=success,
            command=test_command,
            stdout=result.stdout,
            stderr=result.stderr,
            exit_code=result.exit_code,
            duration_sec=result.duration_sec,
            error=result.error,
        )
