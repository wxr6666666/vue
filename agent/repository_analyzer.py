from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Optional

from .models import AnalysisResult


class RepositoryAnalyzer:
    def __init__(self, logger) -> None:
        self.logger = logger

    def analyze(self, repo_path: Path, host_port: int) -> AnalysisResult:
        readme_path = repo_path / "README.md"
        package_json_path = repo_path / "package.json"
        package_lock_path = repo_path / "package-lock.json"
        yarn_lock_path = repo_path / "yarn.lock"
        vue_config_path = repo_path / "vue.config.js"
        jest_config_path = repo_path / "jest.config.js"
        nvmrc_path = repo_path / ".nvmrc"

        warnings: list[str] = []
        detected_files = {
            "README.md": readme_path.exists(),
            "package.json": package_json_path.exists(),
            "package-lock.json": package_lock_path.exists(),
            "yarn.lock": yarn_lock_path.exists(),
            "vue.config.js": vue_config_path.exists(),
            "jest.config.js": jest_config_path.exists(),
            ".nvmrc": nvmrc_path.exists(),
        }

        readme_content = self._read_text(readme_path)
        package_json = self._load_json(package_json_path)
        scripts = package_json.get("scripts", {}) if package_json else {}

        lockfiles = []
        if package_lock_path.exists():
            lockfiles.append("package-lock.json")
        if yarn_lock_path.exists():
            lockfiles.append("yarn.lock")

        package_manager = self._detect_package_manager(lockfiles)
        if len(lockfiles) > 1:
            warnings.append("Detected both package-lock.json and yarn.lock, defaulting to npm.")

        install_command = self._detect_install_command(package_manager, lockfiles)
        start_script_name = self._detect_start_script(scripts, readme_content)
        start_command = self._build_start_command(
            package_manager=package_manager,
            start_script_name=start_script_name,
            scripts=scripts,
            port=host_port,
        )

        node_version_hint = self._detect_node_version_hint(package_json, nvmrc_path, readme_content)
        node_version_candidates = self._derive_node_candidates(node_version_hint)

        container_port = self._detect_port(
            scripts=scripts,
            vue_config_content=self._read_text(vue_config_path),
            readme_content=readme_content,
            default_port=host_port,
        )
        if container_port != host_port:
            warnings.append(
                f"Detected internal port {container_port}, host port requested is {host_port}."
            )

        test_framework = self._detect_test_framework(package_json, jest_config_path.exists())
        test_command = "npx jest tests/unit/utils/validate.spec.js"

        if not package_json_path.exists():
            warnings.append("package.json not found. Fallback commands may be inaccurate.")

        result = AnalysisResult(
            repo_path=str(repo_path),
            readme_present=readme_path.exists(),
            package_json_present=package_json_path.exists(),
            package_manager=package_manager,
            lockfiles=lockfiles,
            install_command=install_command,
            start_command=start_command,
            start_script_name=start_script_name,
            test_framework=test_framework,
            test_command=test_command,
            container_port=container_port,
            host_port=host_port,
            node_version_hint=node_version_hint,
            node_version_candidates=node_version_candidates,
            scripts=scripts,
            warnings=warnings,
            detected_files=detected_files,
        )
        self.logger.info("Repository analysis complete: package_manager=%s", package_manager)
        return result

    @staticmethod
    def _read_text(path: Path) -> str:
        if not path.exists():
            return ""
        try:
            return path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            return path.read_text(encoding="utf-8", errors="ignore")

    @staticmethod
    def _load_json(path: Path) -> dict:
        if not path.exists():
            return {}
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return {}

    @staticmethod
    def _detect_package_manager(lockfiles: list[str]) -> str:
        if "yarn.lock" in lockfiles and "package-lock.json" not in lockfiles:
            return "yarn"
        return "npm"

    @staticmethod
    def _detect_install_command(package_manager: str, lockfiles: list[str]) -> str:
        if package_manager == "yarn":
            return "yarn install --frozen-lockfile"
        if "package-lock.json" in lockfiles:
            return "npm ci"
        return "npm install"

    @staticmethod
    def _detect_start_script(scripts: dict[str, str], readme_content: str) -> str:
        priorities = ["dev", "start", "serve"]
        for name in priorities:
            if name in scripts:
                return name

        readme_patterns = [
            (r"npm\s+run\s+(\w+)", 1),
            (r"yarn\s+(\w+)", 1),
        ]
        for pattern, group_idx in readme_patterns:
            match = re.search(pattern, readme_content, flags=re.IGNORECASE)
            if match:
                return match.group(group_idx)

        return "dev"

    @staticmethod
    def _build_start_command(
        package_manager: str,
        start_script_name: str,
        scripts: dict[str, str],
        port: int,
    ) -> str:
        script_content = scripts.get(start_script_name, "")
        has_port_flag = "--port" in script_content
        has_host_flag = "--host" in script_content

        if package_manager == "yarn":
            cmd = f"yarn {start_script_name}"
            extra = []
            if not has_host_flag:
                extra.extend(["--host", "0.0.0.0"])
            if not has_port_flag:
                extra.extend(["--port", str(port)])
            return f"{cmd} {' '.join(extra)}".strip()

        cmd = f"npm run {start_script_name}"
        extra = []
        if not has_host_flag:
            extra.extend(["--host", "0.0.0.0"])
        if not has_port_flag:
            extra.extend(["--port", str(port)])
        if extra:
            return f"{cmd} -- {' '.join(extra)}"
        return cmd

    @staticmethod
    def _detect_node_version_hint(
        package_json: dict,
        nvmrc_path: Path,
        readme_content: str,
    ) -> Optional[str]:
        engines = package_json.get("engines", {}) if package_json else {}
        node_hint = engines.get("node")
        if node_hint:
            return str(node_hint)

        if nvmrc_path.exists():
            content = nvmrc_path.read_text(encoding="utf-8", errors="ignore").strip()
            if content:
                return content

        readme_match = re.search(
            r"(node(\.js)?\s*(version|>=|>|:)\s*[^\s,;]+)",
            readme_content,
            flags=re.IGNORECASE,
        )
        if readme_match:
            return readme_match.group(1)

        return None

    @staticmethod
    def _derive_node_candidates(hint: Optional[str]) -> list[str]:
        if not hint:
            return ["16", "14", "18"]

        normalized = hint.lower()
        majors = re.findall(r"\d{1,2}", normalized)
        if majors:
            preferred = majors[0]
            if preferred in {"14", "16", "18", "20"}:
                backup = ["14", "16", "18", "20"]
                ordered = [preferred] + [x for x in backup if x != preferred]
                return ordered

        if "lts" in normalized:
            return ["18", "16", "20", "14"]

        return ["16", "14", "18"]

    @staticmethod
    def _detect_port(
        scripts: dict[str, str],
        vue_config_content: str,
        readme_content: str,
        default_port: int,
    ) -> int:
        for script in scripts.values():
            match = re.search(r"--port(?:=|\s+)(\d+)", script)
            if match:
                return int(match.group(1))

        vue_match = re.search(r"port\s*:\s*(\d+)", vue_config_content)
        if vue_match:
            return int(vue_match.group(1))

        readme_match = re.search(r"localhost:(\d+)", readme_content)
        if readme_match:
            return int(readme_match.group(1))

        return default_port

    @staticmethod
    def _detect_test_framework(package_json: dict, has_jest_config: bool) -> str:
        if has_jest_config:
            return "jest"

        deps = {}
        deps.update(package_json.get("dependencies", {}) if package_json else {})
        deps.update(package_json.get("devDependencies", {}) if package_json else {})
        if "jest" in deps:
            return "jest"
        return "unknown"
