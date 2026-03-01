from __future__ import annotations

import time
import urllib.error
import urllib.request

from .models import HealthCheckResult


class HealthChecker:
    def __init__(self, logger) -> None:
        self.logger = logger

    def check(
        self,
        url: str,
        timeout_sec: int = 120,
        interval_sec: int = 3,
    ) -> HealthCheckResult:
        start = time.time()
        attempts = 0
        last_error = None

        while time.time() - start < timeout_sec:
            attempts += 1
            try:
                with urllib.request.urlopen(url, timeout=5) as resp:
                    status = getattr(resp, "status", None)
                    body = resp.read(512).decode("utf-8", errors="ignore")
                    if status is not None and 200 <= status < 400:
                        elapsed = time.time() - start
                        return HealthCheckResult(
                            success=True,
                            url=url,
                            status_code=status,
                            attempts=attempts,
                            elapsed_sec=elapsed,
                            response_snippet=body[:200],
                        )
                    last_error = f"Unexpected status code: {status}"
            except urllib.error.URLError as exc:
                last_error = str(exc)
            except TimeoutError:
                last_error = "HTTP request timeout"
            except Exception as exc:  # pragma: no cover - defensive
                last_error = str(exc)

            time.sleep(interval_sec)

        elapsed = time.time() - start
        self.logger.warning("Health check failed for %s after %s attempts", url, attempts)
        return HealthCheckResult(
            success=False,
            url=url,
            status_code=None,
            attempts=attempts,
            elapsed_sec=elapsed,
            error=last_error or "Health check timeout",
        )
