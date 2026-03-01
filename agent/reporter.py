from __future__ import annotations

import json
from pathlib import Path

from .models import FinalReport


class Reporter:
    def __init__(self, logger) -> None:
        self.logger = logger

    def write_json(self, report: FinalReport, output_path: Path) -> None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(report.to_dict(), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        self.logger.info("Report written to %s", output_path)

    @staticmethod
    def build_human_summary(report: FinalReport) -> str:
        lines = [
            "Repo Development Agent Result",
            f"- repo: {report.repo_path}",
            f"- dockerfile_generated: {report.dockerfile_generated}",
            f"- image_built: {report.image_built}",
            f"- container_running: {report.container_running}",
            f"- url_accessible: {report.url_accessible}",
            f"- tests_passed: {report.tests_passed}",
            f"- fix_rounds_used: {report.fix_rounds_used}",
        ]
        if report.fixes_applied:
            lines.append("- fixes_applied:")
            for fix in report.fixes_applied:
                lines.append(f"  * [{fix.error_type.value}] {fix.change}")
        if report.failure_reason:
            lines.append(f"- failure_reason: {report.failure_reason}")
        return "\n".join(lines)
