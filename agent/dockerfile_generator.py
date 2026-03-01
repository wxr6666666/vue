from __future__ import annotations

from pathlib import Path

from .models import DockerfileGenerationResult, RuntimeConfig


class DockerfileGenerator:
    def __init__(self, logger) -> None:
        self.logger = logger

    def generate(self, repo_path: Path, config: RuntimeConfig) -> DockerfileGenerationResult:
        dockerfile_path = repo_path / "Dockerfile.agent"
        decisions: list[str] = []
        warnings: list[str] = []

        node_version = config.node_version
        if not node_version:
            node_version = "16"
            decisions.append("Node version missing, fallback to 16.")

        install_command = config.install_command
        if config.package_manager == "yarn" and not config.use_frozen_lockfile:
            install_command = "yarn install"
            decisions.append("Disabled frozen lockfile for yarn due to previous install issues.")

        cmd = config.start_command.replace('"', '\\"')

        content = self._build_template(
            node_version=node_version,
            install_command=install_command,
            start_command=cmd,
            port=config.container_port,
        )

        try:
            dockerfile_path.write_text(content, encoding="utf-8")
            self.logger.info("Dockerfile generated at %s", dockerfile_path)
            return DockerfileGenerationResult(
                success=True,
                dockerfile_path=str(dockerfile_path),
                node_version=node_version,
                content=content,
                decisions=decisions,
                warnings=warnings,
            )
        except OSError as exc:
            self.logger.error("Failed to write Dockerfile: %s", exc)
            return DockerfileGenerationResult(
                success=False,
                dockerfile_path=str(dockerfile_path),
                node_version=node_version,
                content=content,
                decisions=decisions,
                warnings=warnings,
                error=str(exc),
            )

    @staticmethod
    def _build_template(
        node_version: str,
        install_command: str,
        start_command: str,
        port: int,
    ) -> str:
        return f"""FROM node:{node_version}-bullseye
WORKDIR /app

ENV HOST=0.0.0.0
ENV PORT={port}

COPY package.json ./
COPY package-lock.json* yarn.lock* ./

RUN {install_command}

COPY . .

EXPOSE {port}

CMD ["sh", "-lc", "{start_command}"]
"""
