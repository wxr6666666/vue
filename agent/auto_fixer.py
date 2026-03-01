from __future__ import annotations

import re

from .models import AnalysisResult, ErrorAnalysis, ErrorType, FixAction, RuntimeConfig


class AutoFixer:
    def __init__(self, logger) -> None:
        self.logger = logger

    def apply_fixes(
        self,
        runtime: RuntimeConfig,
        analysis: AnalysisResult,
        error_analysis: ErrorAnalysis,
        host_port: int,
    ) -> list[FixAction]:
        actions: list[FixAction] = []

        for err in error_analysis.detected_types:
            if err == ErrorType.NODE_VERSION_INCOMPATIBLE:
                action = self._fix_node_version(runtime)
                if action:
                    actions.append(action)
            elif err == ErrorType.NPM_INSTALL_FAILED:
                action = self._fix_install_command(runtime)
                if action:
                    actions.append(action)
            elif err == ErrorType.LOCKFILE_CONFLICT:
                action = self._fix_lockfile_conflict(runtime)
                if action:
                    actions.append(action)
            elif err == ErrorType.STARTUP_COMMAND_ERROR:
                action = self._fix_start_command(runtime, analysis, host_port)
                if action:
                    actions.append(action)
            elif err == ErrorType.PORT_MISMATCH:
                action = self._fix_port(runtime, host_port)
                if action:
                    actions.append(action)
            elif err == ErrorType.MISSING_DEPENDENCY:
                action = self._fix_missing_dependency(runtime)
                if action:
                    actions.append(action)
            elif err == ErrorType.JEST_CONFIG_ISSUE:
                action = self._fix_jest(runtime)
                if action:
                    actions.append(action)
            elif err == ErrorType.CONTAINER_EXITED:
                action = self._fix_start_command(runtime, analysis, host_port)
                if action:
                    actions.append(action)
            elif err == ErrorType.HEALTH_CHECK_FAILED:
                action = self._fix_port(runtime, host_port)
                if action:
                    actions.append(action)

        if actions:
            self.logger.info("Auto-fixer applied %s changes", len(actions))
        else:
            self.logger.info("Auto-fixer found no applicable changes")
        return actions

    @staticmethod
    def _fix_node_version(runtime: RuntimeConfig) -> FixAction | None:
        candidates = runtime.node_version_candidates or ["16", "14", "18", "20"]
        if runtime.node_version not in candidates:
            runtime.node_version = candidates[0]
            return FixAction(
                error_type=ErrorType.NODE_VERSION_INCOMPATIBLE,
                change=f"Set Node version to {runtime.node_version}",
                reason="Current Node version not in candidate list.",
            )

        idx = candidates.index(runtime.node_version)
        if idx < len(candidates) - 1:
            old = runtime.node_version
            runtime.node_version = candidates[idx + 1]
            return FixAction(
                error_type=ErrorType.NODE_VERSION_INCOMPATIBLE,
                change=f"Switched Node version from {old} to {runtime.node_version}",
                reason="Detected Node compatibility error in logs.",
            )
        return None

    @staticmethod
    def _fix_install_command(runtime: RuntimeConfig) -> FixAction | None:
        old = runtime.install_command
        if runtime.package_manager == "npm":
            if old.strip() == "npm ci":
                runtime.install_command = "npm install --legacy-peer-deps"
            elif "--legacy-peer-deps" not in old:
                runtime.install_command = f"{old} --legacy-peer-deps".strip()
            else:
                return None
        else:
            if "--frozen-lockfile" in old:
                runtime.install_command = "yarn install"
            elif "--ignore-engines" not in old:
                runtime.install_command = "yarn install --ignore-engines"
            else:
                return None
        return FixAction(
            error_type=ErrorType.NPM_INSTALL_FAILED,
            change=f"Install command changed: `{old}` -> `{runtime.install_command}`",
            reason="Install phase failed; fallback to more tolerant dependency install mode.",
        )

    @staticmethod
    def _fix_lockfile_conflict(runtime: RuntimeConfig) -> FixAction | None:
        old = runtime.install_command
        if runtime.package_manager == "yarn":
            runtime.use_frozen_lockfile = False
            runtime.install_command = "yarn install"
        else:
            runtime.install_command = "npm install --legacy-peer-deps"
        if runtime.install_command == old:
            return None
        return FixAction(
            error_type=ErrorType.LOCKFILE_CONFLICT,
            change=f"Adjusted install command: `{old}` -> `{runtime.install_command}`",
            reason="Lockfile strict mode likely caused install conflict.",
        )

    def _fix_start_command(
        self,
        runtime: RuntimeConfig,
        analysis: AnalysisResult,
        host_port: int,
    ) -> FixAction | None:
        priorities = ["dev", "start", "serve"]
        alternatives = [p for p in priorities if p in analysis.scripts and p != runtime.start_script_name]
        if alternatives:
            old_script = runtime.start_script_name
            runtime.start_script_name = alternatives[0]
            runtime.start_command = self._compose_start_command(
                runtime.package_manager, runtime.start_script_name, host_port
            )
            return FixAction(
                error_type=ErrorType.STARTUP_COMMAND_ERROR,
                change=f"Start script changed: `{old_script}` -> `{runtime.start_script_name}`",
                reason="Primary start script failed; switched to next available script.",
            )

        old_cmd = runtime.start_command
        runtime.start_command = self._ensure_host_port(runtime.start_command, host_port, runtime.package_manager)
        if runtime.start_command != old_cmd:
            return FixAction(
                error_type=ErrorType.STARTUP_COMMAND_ERROR,
                change=f"Updated start command: `{old_cmd}` -> `{runtime.start_command}`",
                reason="Ensured app binds to 0.0.0.0 and expected port.",
            )
        return None

    @staticmethod
    def _fix_port(runtime: RuntimeConfig, host_port: int) -> FixAction | None:
        old_port = runtime.container_port
        old_cmd = runtime.start_command
        runtime.container_port = host_port
        runtime.start_command = AutoFixer._ensure_host_port(
            runtime.start_command, host_port, runtime.package_manager
        )
        if old_port == runtime.container_port and old_cmd == runtime.start_command:
            return None
        return FixAction(
            error_type=ErrorType.PORT_MISMATCH,
            change=f"Container port {old_port} -> {runtime.container_port}; adjusted start command.",
            reason="Health check or runtime logs suggest port mismatch.",
        )

    @staticmethod
    def _fix_missing_dependency(runtime: RuntimeConfig) -> FixAction | None:
        old = runtime.install_command
        if runtime.package_manager == "npm":
            if "--legacy-peer-deps" not in runtime.install_command:
                runtime.install_command = "npm install --legacy-peer-deps"
            else:
                return None
        else:
            if "--ignore-engines" not in runtime.install_command:
                runtime.install_command = "yarn install --ignore-engines"
            else:
                return None
        return FixAction(
            error_type=ErrorType.MISSING_DEPENDENCY,
            change=f"Install command changed: `{old}` -> `{runtime.install_command}`",
            reason="Dependency resolution failed at runtime/test time.",
        )

    @staticmethod
    def _fix_jest(runtime: RuntimeConfig) -> FixAction | None:
        old = runtime.test_command
        extra = " --runInBand --env=jsdom"
        if extra.strip() in runtime.test_command:
            return None
        runtime.test_command = f"{runtime.test_command}{extra}"
        return FixAction(
            error_type=ErrorType.JEST_CONFIG_ISSUE,
            change=f"Test command changed: `{old}` -> `{runtime.test_command}`",
            reason="Applied conservative Jest runtime flags for container environment.",
        )

    @staticmethod
    def _compose_start_command(package_manager: str, script_name: str, port: int) -> str:
        if package_manager == "yarn":
            return f"yarn {script_name} --host 0.0.0.0 --port {port}"
        return f"npm run {script_name} -- --host 0.0.0.0 --port {port}"

    @staticmethod
    def _ensure_host_port(command: str, port: int, package_manager: str) -> str:
        updated = command

        if "--host" in updated:
            updated = re.sub(r"--host(?:=|\s+)\S+", "--host 0.0.0.0", updated)
        else:
            if package_manager == "npm" and " -- " not in updated:
                updated = f"{updated} -- --host 0.0.0.0"
            else:
                updated = f"{updated} --host 0.0.0.0"

        if "--port" in updated:
            updated = re.sub(r"--port(?:=|\s+)\d+", f"--port {port}", updated)
        else:
            updated = f"{updated} --port {port}"

        return updated.strip()
