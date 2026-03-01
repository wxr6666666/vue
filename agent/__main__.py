from __future__ import annotations

import argparse
from pathlib import Path

from .agent import run_agent


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Local Repo Development Agent")
    parser.add_argument("--repo", required=True, help="Path to local GitHub repository")
    parser.add_argument("--max-retries", type=int, default=3, help="Maximum auto-fix retries")
    parser.add_argument("--port", type=int, default=9528, help="Host port mapping")
    parser.add_argument("--image-name", default="my-vue", help="Docker image name")
    parser.add_argument(
        "--keep-container",
        action="store_true",
        help="Keep container after run for debugging",
    )
    parser.add_argument("--verbose", action="store_true", help="Enable verbose logs")
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    run_agent(
        repo_path=Path(args.repo).resolve(),
        max_retries=args.max_retries,
        port=args.port,
        image_name=args.image_name,
        keep_container=args.keep_container,
        verbose=args.verbose,
    )


if __name__ == "__main__":
    main()
