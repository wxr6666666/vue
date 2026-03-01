from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional


class ErrorType(str, Enum):
    NODE_VERSION_INCOMPATIBLE = "node_version_incompatible"
    NPM_INSTALL_FAILED = "npm_install_failed"
    LOCKFILE_CONFLICT = "lockfile_conflict"
    STARTUP_COMMAND_ERROR = "startup_command_error"
    PORT_MISMATCH = "port_mismatch"
    MISSING_DEPENDENCY = "missing_dependency"
    JEST_CONFIG_ISSUE = "jest_config_issue"
    CONTAINER_EXITED = "container_exited"
    HEALTH_CHECK_FAILED = "health_check_failed"
    UNKNOWN = "unknown"


@dataclass
class CommandResult:
    command: list[str]
    exit_code: int
    stdout: str
    stderr: str
    duration_sec: float
    timed_out: bool = False
    error: Optional[str] = None

    @property
    def success(self) -> bool:
        return self.exit_code == 0 and not self.timed_out and not self.error


@dataclass
class AnalysisResult:
    repo_path: str
    readme_present: bool
    package_json_present: bool
    package_manager: str
    lockfiles: list[str]
    install_command: str
    start_command: str
    start_script_name: str
    test_framework: str
    test_command: str
    container_port: int
    host_port: int
    node_version_hint: Optional[str]
    node_version_candidates: list[str]
    scripts: dict[str, str] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    detected_files: dict[str, bool] = field(default_factory=dict)


@dataclass
class DockerfileGenerationResult:
    success: bool
    dockerfile_path: str
    node_version: str
    content: str
    decisions: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    error: Optional[str] = None


@dataclass
class HealthCheckResult:
    success: bool
    url: str
    status_code: Optional[int]
    attempts: int
    elapsed_sec: float
    error: Optional[str] = None
    response_snippet: Optional[str] = None


@dataclass
class TestRunResult:
    success: bool
    command: str
    stdout: str
    stderr: str
    exit_code: int
    duration_sec: float
    error: Optional[str] = None


@dataclass
class ErrorAnalysis:
    stage: str
    detected_types: list[ErrorType]
    primary_type: ErrorType
    evidence: list[str] = field(default_factory=list)
    summary: str = ""


@dataclass
class FixAction:
    error_type: ErrorType
    change: str
    reason: str


@dataclass
class RuntimeConfig:
    image_name: str
    container_name: str
    host_port: int
    container_port: int
    package_manager: str
    install_command: str
    start_command: str
    start_script_name: str
    test_command: str
    node_version: str
    node_version_candidates: list[str] = field(default_factory=list)
    use_frozen_lockfile: bool = True


@dataclass
class AttemptResult:
    attempt_no: int
    dockerfile: Optional[DockerfileGenerationResult] = None
    build_result: Optional[CommandResult] = None
    run_result: Optional[CommandResult] = None
    health_result: Optional[HealthCheckResult] = None
    test_result: Optional[TestRunResult] = None
    container_running: bool = False
    container_logs: str = ""
    error_analysis: Optional[ErrorAnalysis] = None
    fixes: list[FixAction] = field(default_factory=list)


@dataclass
class FinalReport:
    repo_path: str
    image_name: str
    container_name: str
    dockerfile_generated: bool
    image_built: bool
    container_running: bool
    url_accessible: bool
    tests_passed: bool
    fix_rounds_used: int
    fixes_applied: list[FixAction]
    attempts: list[AttemptResult]
    final_error_types: list[ErrorType] = field(default_factory=list)
    failure_reason: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        def convert(value: Any) -> Any:
            if isinstance(value, Enum):
                return value.value
            if hasattr(value, "__dataclass_fields__"):
                return {k: convert(v) for k, v in value.__dict__.items()}
            if isinstance(value, list):
                return [convert(v) for v in value]
            if isinstance(value, dict):
                return {k: convert(v) for k, v in value.items()}
            return value

        return convert(self)
