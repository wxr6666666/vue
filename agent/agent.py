from __future__ import annotations

from datetime import datetime
from pathlib import Path

from .auto_fixer import AutoFixer
from .docker_executor import DockerExecutor
from .dockerfile_generator import DockerfileGenerator
from .error_analyzer import ErrorAnalyzer
from .health_checker import HealthChecker
from .logger_config import setup_logger
from .models import (
    AttemptResult,
    ErrorAnalysis,
    ErrorType,
    FinalReport,
    HealthCheckResult,
    RuntimeConfig,
    TestRunResult,
)
from .reporter import Reporter
from .repository_analyzer import RepositoryAnalyzer
from .test_runner import TestRunner


def run_agent(
    repo_path: Path,
    max_retries: int = 3,
    port: int = 9528,
    image_name: str = "my-vue",
    keep_container: bool = False,
    verbose: bool = False,
) -> FinalReport:
    run_id = datetime.now().strftime("%Y%m%d_%H%M%S")
    run_dir = Path.cwd() / "runs" / run_id
    logger, log_path = setup_logger(run_dir, verbose=verbose)
    reporter = Reporter(logger)

    logger.info("Run started. repo=%s", repo_path)
    logger.info("Logs: %s", log_path)

    container_name = f"{image_name}-container"
    attempts: list[AttemptResult] = []
    all_fixes = []

    if not repo_path.exists():
        report = FinalReport(
            repo_path=str(repo_path),
            image_name=image_name,
            container_name=container_name,
            dockerfile_generated=False,
            image_built=False,
            container_running=False,
            url_accessible=False,
            tests_passed=False,
            fix_rounds_used=0,
            fixes_applied=[],
            attempts=[],
            final_error_types=[ErrorType.UNKNOWN],
            failure_reason=f"Repository path does not exist: {repo_path}",
        )
        _emit_report(reporter, report, run_dir)
        return report

    analyzer = RepositoryAnalyzer(logger)
    dockerfile_generator = DockerfileGenerator(logger)
    docker = DockerExecutor(logger)
    health_checker = HealthChecker(logger)
    test_runner = TestRunner(docker, logger)
    error_analyzer = ErrorAnalyzer(logger)
    fixer = AutoFixer(logger)

    docker_check = docker.check_docker_available()
    if not docker_check.success:
        report = FinalReport(
            repo_path=str(repo_path),
            image_name=image_name,
            container_name=container_name,
            dockerfile_generated=False,
            image_built=False,
            container_running=False,
            url_accessible=False,
            tests_passed=False,
            fix_rounds_used=0,
            fixes_applied=[],
            attempts=[],
            final_error_types=[ErrorType.UNKNOWN],
            failure_reason="Docker CLI is unavailable. Please install/start Docker.",
        )
        _emit_report(reporter, report, run_dir)
        return report

    analysis = analyzer.analyze(repo_path=repo_path, host_port=port)
    runtime = RuntimeConfig(
        image_name=image_name,
        container_name=container_name,
        host_port=port,
        container_port=analysis.container_port,
        package_manager=analysis.package_manager,
        install_command=analysis.install_command,
        start_command=analysis.start_command,
        start_script_name=analysis.start_script_name,
        test_command=analysis.test_command,
        node_version=analysis.node_version_candidates[0] if analysis.node_version_candidates else "16",
        node_version_candidates=analysis.node_version_candidates,
        use_frozen_lockfile=True,
    )

    success = False
    total_rounds = max_retries + 1
    for attempt_idx in range(1, total_rounds + 1):
        logger.info("Attempt %s/%s", attempt_idx, total_rounds)
        attempt = AttemptResult(attempt_no=attempt_idx)

        dockerfile = dockerfile_generator.generate(repo_path=repo_path, config=runtime)
        attempt.dockerfile = dockerfile
        if not dockerfile.success:
            attempt.error_analysis = ErrorAnalysis(
                stage="dockerfile",
                detected_types=[ErrorType.UNKNOWN],
                primary_type=ErrorType.UNKNOWN,
                evidence=[dockerfile.error or "Dockerfile generation failed"],
                summary="Dockerfile generation failed.",
            )
            attempts.append(attempt)
            break

        build = docker.build_image(
            repo_path=repo_path,
            dockerfile_path=Path(dockerfile.dockerfile_path),
            image_name=runtime.image_name,
        )
        attempt.build_result = build

        build_log = _combine_logs(build.stdout, build.stderr, build.error)
        run_log = ""
        test_log = ""
        container_log = ""

        if build.success:
            run = docker.run_container(
                image_name=runtime.image_name,
                container_name=runtime.container_name,
                host_port=runtime.host_port,
                container_port=runtime.container_port,
            )
            attempt.run_result = run
            run_log = _combine_logs(run.stdout, run.stderr, run.error)

            attempt.container_running = docker.is_container_running(runtime.container_name)

            logs_result = docker.get_logs(runtime.container_name)
            container_log = _combine_logs(logs_result.stdout, logs_result.stderr, logs_result.error)
            attempt.container_logs = container_log

            if attempt.container_running:
                attempt.health_result = health_checker.check(
                    url=f"http://localhost:{runtime.host_port}",
                    timeout_sec=120,
                    interval_sec=3,
                )
            else:
                attempt.health_result = HealthCheckResult(
                    success=False,
                    url=f"http://localhost:{runtime.host_port}",
                    status_code=None,
                    attempts=0,
                    elapsed_sec=0.0,
                    error="Container is not running.",
                )

            if attempt.container_running:
                attempt.test_result = test_runner.run_in_container(
                    container_name=runtime.container_name,
                    test_command=runtime.test_command,
                    timeout_sec=900,
                )
            else:
                attempt.test_result = TestRunResult(
                    success=False,
                    command=runtime.test_command,
                    stdout="",
                    stderr="",
                    exit_code=1,
                    duration_sec=0.0,
                    error="Skipped tests because container is not running.",
                )
            test_log = _combine_logs(
                attempt.test_result.stdout,
                attempt.test_result.stderr,
                attempt.test_result.error,
            )
        else:
            attempt.run_result = None
            attempt.health_result = HealthCheckResult(
                success=False,
                url=f"http://localhost:{runtime.host_port}",
                status_code=None,
                attempts=0,
                elapsed_sec=0.0,
                error="Skipped health check because docker build failed.",
            )
            attempt.test_result = TestRunResult(
                success=False,
                command=runtime.test_command,
                stdout="",
                stderr="",
                exit_code=1,
                duration_sec=0.0,
                error="Skipped tests because docker build failed.",
            )

        _write_attempt_logs(
            run_dir=run_dir,
            attempt_idx=attempt_idx,
            build_log=build_log,
            run_log=run_log,
            container_log=container_log,
            test_log=test_log,
        )

        build_success = attempt.build_result.success if attempt.build_result else False
        run_success = attempt.run_result.success if attempt.run_result else False
        health_success = attempt.health_result.success if attempt.health_result else False
        test_success = attempt.test_result.success if attempt.test_result else False

        success = all([build_success, run_success, attempt.container_running, health_success, test_success])
        if success:
            attempts.append(attempt)
            logger.info("Attempt %s succeeded.", attempt_idx)
            if not keep_container:
                docker.remove_container(runtime.container_name)
            break

        attempt.error_analysis = error_analyzer.analyze(
            build_success=build_success,
            run_success=run_success,
            container_running=attempt.container_running,
            health_success=health_success,
            test_success=test_success,
            build_log=build_log,
            run_log=run_log,
            container_log=container_log,
            test_log=test_log,
            expected_port=runtime.host_port,
        )

        if attempt_idx <= max_retries:
            fixes = fixer.apply_fixes(
                runtime=runtime,
                analysis=analysis,
                error_analysis=attempt.error_analysis,
                host_port=port,
            )
            attempt.fixes = fixes
            all_fixes.extend(fixes)
        attempts.append(attempt)

        if not keep_container:
            docker.remove_container(runtime.container_name)

        if attempt_idx > max_retries or not attempt.fixes:
            logger.info("Stopping retries. fixes=%s", len(attempt.fixes))
            break

    report = _build_final_report(
        repo_path=repo_path,
        runtime=runtime,
        attempts=attempts,
        fixes=all_fixes,
    )
    _emit_report(reporter, report, run_dir)
    return report


def _build_final_report(
    repo_path: Path,
    runtime: RuntimeConfig,
    attempts: list[AttemptResult],
    fixes: list,
) -> FinalReport:
    dockerfile_generated = any(a.dockerfile and a.dockerfile.success for a in attempts)
    image_built = any(a.build_result and a.build_result.success for a in attempts)
    container_running = any(a.container_running for a in attempts)
    url_accessible = any(a.health_result and a.health_result.success for a in attempts)
    tests_passed = any(a.test_result and a.test_result.success for a in attempts)
    fix_rounds_used = sum(1 for a in attempts if a.fixes)

    failure_reason = None
    final_error_types = []
    if attempts and attempts[-1].error_analysis:
        failure_reason = attempts[-1].error_analysis.summary
        final_error_types = attempts[-1].error_analysis.detected_types

    if dockerfile_generated and image_built and container_running and url_accessible and tests_passed:
        failure_reason = None
        final_error_types = []

    return FinalReport(
        repo_path=str(repo_path),
        image_name=runtime.image_name,
        container_name=runtime.container_name,
        dockerfile_generated=dockerfile_generated,
        image_built=image_built,
        container_running=container_running,
        url_accessible=url_accessible,
        tests_passed=tests_passed,
        fix_rounds_used=fix_rounds_used,
        fixes_applied=fixes,
        attempts=attempts,
        final_error_types=final_error_types,
        failure_reason=failure_reason,
    )


def _emit_report(reporter: Reporter, report: FinalReport, run_dir: Path) -> None:
    run_report_path = run_dir / "report.json"
    root_report_path = Path.cwd() / "report.json"
    reporter.write_json(report, run_report_path)
    reporter.write_json(report, root_report_path)
    print(reporter.build_human_summary(report))
    print(f"Detailed JSON report: {run_report_path}")


def _combine_logs(*parts: str | None) -> str:
    return "\n".join([p for p in parts if p])


def _write_attempt_logs(
    run_dir: Path,
    attempt_idx: int,
    build_log: str,
    run_log: str,
    container_log: str,
    test_log: str,
) -> None:
    attempt_dir = run_dir / f"attempt_{attempt_idx}"
    attempt_dir.mkdir(parents=True, exist_ok=True)
    (attempt_dir / "build.log").write_text(build_log, encoding="utf-8")
    (attempt_dir / "run.log").write_text(run_log, encoding="utf-8")
    (attempt_dir / "container.log").write_text(container_log, encoding="utf-8")
    (attempt_dir / "test.log").write_text(test_log, encoding="utf-8")
