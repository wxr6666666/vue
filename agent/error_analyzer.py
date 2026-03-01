from __future__ import annotations

import re
from typing import Optional

from .models import ErrorAnalysis, ErrorType


class ErrorAnalyzer:
    def __init__(self, logger) -> None:
        self.logger = logger

    def analyze(
        self,
        build_success: bool,
        run_success: bool,
        container_running: bool,
        health_success: bool,
        test_success: bool,
        build_log: str,
        run_log: str,
        container_log: str,
        test_log: str,
        expected_port: int,
    ) -> ErrorAnalysis:
        stage, text = self._pick_primary_stage_text(
            build_success=build_success,
            run_success=run_success,
            container_running=container_running,
            health_success=health_success,
            test_success=test_success,
            build_log=build_log,
            run_log=run_log,
            container_log=container_log,
            test_log=test_log,
        )

        detected: list[ErrorType] = []
        evidence: list[str] = []

        self._detect_node_version(text, detected, evidence)
        self._detect_install_failure(text, detected, evidence)
        self._detect_lockfile_conflict(text, detected, evidence)
        self._detect_startup_command(text, detected, evidence)
        self._detect_missing_dependency(text, detected, evidence)
        self._detect_jest_issue(text, detected, evidence)
        self._detect_port_mismatch(text, expected_port, detected, evidence)

        if not container_running and ErrorType.CONTAINER_EXITED not in detected:
            detected.append(ErrorType.CONTAINER_EXITED)
            evidence.append("Container is not running after docker run.")

        if not health_success and ErrorType.HEALTH_CHECK_FAILED not in detected:
            detected.append(ErrorType.HEALTH_CHECK_FAILED)
            evidence.append("HTTP health check did not pass.")

        if not detected:
            detected = [ErrorType.UNKNOWN]
            evidence.append("No known pattern matched.")

        primary = detected[0]
        summary = f"Stage={stage}, primary_error={primary.value}"
        self.logger.info("Error analysis complete: %s", summary)
        return ErrorAnalysis(
            stage=stage,
            detected_types=detected,
            primary_type=primary,
            evidence=evidence[:8],
            summary=summary,
        )

    @staticmethod
    def _pick_primary_stage_text(
        build_success: bool,
        run_success: bool,
        container_running: bool,
        health_success: bool,
        test_success: bool,
        build_log: str,
        run_log: str,
        container_log: str,
        test_log: str,
    ) -> tuple[str, str]:
        if not build_success:
            return "build", build_log
        if not run_success or not container_running:
            return "run", f"{run_log}\n{container_log}"
        if not health_success:
            return "health", container_log
        if not test_success:
            return "test", test_log
        return "unknown", f"{build_log}\n{run_log}\n{container_log}\n{test_log}"

    @staticmethod
    def _append_if_match(
        text: str,
        patterns: list[str],
        err_type: ErrorType,
        detected: list[ErrorType],
        evidence: list[str],
    ) -> None:
        for pattern in patterns:
            match = re.search(pattern, text, flags=re.IGNORECASE)
            if match:
                if err_type not in detected:
                    detected.append(err_type)
                snippet = match.group(0)
                evidence.append(snippet[:200])
                return

    def _detect_node_version(
        self,
        text: str,
        detected: list[ErrorType],
        evidence: list[str],
    ) -> None:
        self._append_if_match(
            text,
            [
                r"unsupported engine",
                r"not compatible with your version of node",
                r"node-sass.+(unsupported|not yet support)",
                r"ERR_OSSL_EVP_UNSUPPORTED",
            ],
            ErrorType.NODE_VERSION_INCOMPATIBLE,
            detected,
            evidence,
        )

    def _detect_install_failure(
        self,
        text: str,
        detected: list[ErrorType],
        evidence: list[str],
    ) -> None:
        self._append_if_match(
            text,
            [r"npm ERR!", r"yarn install v", r"failed to solve", r"error Command failed"],
            ErrorType.NPM_INSTALL_FAILED,
            detected,
            evidence,
        )

    def _detect_lockfile_conflict(
        self,
        text: str,
        detected: list[ErrorType],
        evidence: list[str],
    ) -> None:
        self._append_if_match(
            text,
            [
                r"npm ci can only install",
                r"Your lockfile needs to be updated",
                r"package-lock\.json.*yarn\.lock",
                r"frozen-lockfile",
            ],
            ErrorType.LOCKFILE_CONFLICT,
            detected,
            evidence,
        )

    def _detect_startup_command(
        self,
        text: str,
        detected: list[ErrorType],
        evidence: list[str],
    ) -> None:
        self._append_if_match(
            text,
            [
                r"missing script",
                r"sh: .* not found",
                r"command not found",
                r"npm ERR! Missing script",
            ],
            ErrorType.STARTUP_COMMAND_ERROR,
            detected,
            evidence,
        )

    def _detect_missing_dependency(
        self,
        text: str,
        detected: list[ErrorType],
        evidence: list[str],
    ) -> None:
        self._append_if_match(
            text,
            [
                r"Cannot find module",
                r"Module not found",
                r"Cannot resolve",
            ],
            ErrorType.MISSING_DEPENDENCY,
            detected,
            evidence,
        )

    def _detect_jest_issue(
        self,
        text: str,
        detected: list[ErrorType],
        evidence: list[str],
    ) -> None:
        self._append_if_match(
            text,
            [
                r"Jest encountered an unexpected token",
                r"jest-environment-jsdom",
                r"SyntaxError: Unexpected token",
                r"ReferenceError: document is not defined",
            ],
            ErrorType.JEST_CONFIG_ISSUE,
            detected,
            evidence,
        )

    def _detect_port_mismatch(
        self,
        text: str,
        expected_port: int,
        detected: list[ErrorType],
        evidence: list[str],
    ) -> None:
        match = re.search(r"localhost:(\d+)", text, flags=re.IGNORECASE)
        if not match:
            return
        found_port = int(match.group(1))
        if found_port != expected_port:
            if ErrorType.PORT_MISMATCH not in detected:
                detected.append(ErrorType.PORT_MISMATCH)
            evidence.append(f"Detected app listening at localhost:{found_port}, expected {expected_port}.")
