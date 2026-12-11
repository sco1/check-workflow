import argparse
import asyncio
import datetime as dt
import logging
import sys
from pathlib import Path

from check_workflow import WORKFLOW_ROOT
from check_workflow.dep_bumper import bump_workflows
from check_workflow.gh_api import CLIENT, fetch_workflows, parse_cooldown
from check_workflow.sha_swap import _fetch_all_latest, _gather_dependencies, swap_to_sha
from check_workflow.workflow import (
    _resolve_workflow_dir,
    fetch_local,
    format_outdated,
    report_outdated,
)

LOGGER = logging.getLogger(__name__)


def _set_log_level(verbosity: int) -> None:
    LEVEL_MAPPING = {
        0: logging.WARNING,
        1: logging.INFO,
        2: logging.DEBUG,
    }

    log_level = LEVEL_MAPPING.get(verbosity, logging.WARNING)
    logging.basicConfig(
        level=log_level,
        format="%(levelname)s: %(message)s",
        stream=sys.stderr,
    )


async def _remote_report_pipeline(
    org: str, repo: str, root: str, branch: str, cooldown: dt.timedelta | None, markdown: bool
) -> None:
    async with CLIENT as session:
        workflows = await fetch_workflows(
            session=session,
            owner=org,
            repo_name=repo,
            workflow_root=root,
            branch=branch,
        )
        if not workflows:
            LOGGER.warning(f"No workflows found at the provided root: {root}")
            return

        outdated = await report_outdated(session, workflows, cooldown)

    if outdated:
        print(format_outdated(outdated, markdown=markdown))


async def _local_report_pipeline(root: Path, cooldown: dt.timedelta | None, markdown: bool) -> None:
    workflows = fetch_local(root)
    if not workflows:
        LOGGER.warning(f"No workflows found at the provided root: {root}")
        return

    async with CLIENT as session:
        outdated = await report_outdated(session, workflows, cooldown)

    if outdated:
        print(format_outdated(outdated, markdown=markdown))


async def _local_bump_pipeline(
    root: Path,
    cooldown: dt.timedelta | None,
    use_sha: bool,
    dry_run: bool,
) -> None:
    workflows = fetch_local(root)
    if not workflows:
        LOGGER.warning(f"No workflows found at the provided root: {root}")
        return

    # While this approach does hit each workfile twice, it seems more straighforward to just reuse
    # the existing caching logic since our time is pretty likely to be dominated by network calls. I
    # don't think it's worth trying to be clever here.
    async with CLIENT as session:
        outdated = await report_outdated(session, workflows, cooldown)

    if outdated:
        changed = bump_workflows(base_dir=root, outdated=outdated, use_sha=use_sha, dry_run=dry_run)
        if changed and (root / "actions.lock").exists():
            if not dry_run:
                print(
                    "actions.lock is likely now stale. Run `gh actions-lock` to relock before committing"  # noqa: E501
                )


async def _local_swap_sha_pipeline(
    root: Path,
    cooldown: dt.timedelta | None,
    dry_run: bool,
) -> None:
    workflows = fetch_local(root)
    if not workflows:
        LOGGER.warning(f"No workflows found at the provided root: {root}")
        return

    deps = _gather_dependencies(workflows)
    async with CLIENT as session:
        latest = await _fetch_all_latest(session=session, dependencies=deps, cooldown=cooldown)

    changed = swap_to_sha(
        base_dir=root, raw_workflows=workflows, latest_releases=latest, dry_run=dry_run
    )
    if changed and (root / "actions.lock").exists():
        if not dry_run:
            print(
                "actions.lock is likely now stale. Run `gh actions-lock` to relock before committing"  # noqa: E501
            )


def main() -> None:  # noqa: D103
    parser = argparse.ArgumentParser("CheckWorkflow")
    subparsers = parser.add_subparsers(dest="subcommand")

    parser.add_argument("-v", "--verbose", action="count", default=0, help="Increase log verbosity")
    parser.add_argument(
        "-c", "--cooldown", type=str, default=None, help="Dependency cooldown period, as PnD"
    )

    # Query local project
    local_sub = subparsers.add_parser(
        "local", help="Query local project", formatter_class=argparse.ArgumentDefaultsHelpFormatter
    )
    local_sub.add_argument(
        "-r", "--root", type=Path, default=WORKFLOW_ROOT, help="Workflow or project root"
    )
    local_sub.add_argument(
        "-m", "--markdown", action="store_true", help="Format report as markdown"
    )

    # Query remote repo
    remote_sub = subparsers.add_parser(
        "remote",
        help="Query remote repository",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    remote_sub.add_argument("org", type=str, help="Query repository parent")
    remote_sub.add_argument("repo", type=str, help="Query repository")
    remote_sub.add_argument("-b", "--branch", type=str, default="main", help="Query branch")
    remote_sub.add_argument("-r", "--root", type=str, default=WORKFLOW_ROOT, help="Workflow root")
    remote_sub.add_argument(
        "-m", "--markdown", action="store_true", help="Format report as markdown"
    )

    # Dependency bumper
    bump_sub = subparsers.add_parser(
        "bump",
        help="Bump local workflow dependencies",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    bump_sub.add_argument(
        "-r", "--root", type=Path, default=WORKFLOW_ROOT, help="Workflow or project root"
    )
    bump_sub.add_argument("--sha", action="store_true", help="Pin to SHA")
    bump_sub.add_argument("--dry-run", action="store_true", help="Preview the requested diff")

    # SHA swapper-inner
    sha_sub = subparsers.add_parser(
        "add_sha",
        help="Replace version pins with SHA pins",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    sha_sub.add_argument(
        "-r", "--root", type=Path, default=WORKFLOW_ROOT, help="Workflow or project root"
    )
    sha_sub.add_argument("--dry-run", action="store_true", help="Preview the requested diff")

    args = parser.parse_args()
    _set_log_level(args.verbose)

    if args.cooldown is not None:
        cooldown = parse_cooldown(args.cooldown)
    else:
        cooldown = None

    if args.subcommand == "local":
        asyncio.run(
            _local_report_pipeline(
                root=_resolve_workflow_dir(args.root), cooldown=cooldown, markdown=args.markdown
            )
        )
    elif args.subcommand == "remote":
        asyncio.run(
            _remote_report_pipeline(
                org=args.org,
                repo=args.repo,
                root=args.root,
                branch=args.branch,
                cooldown=cooldown,
                markdown=args.markdown,
            )
        )
    elif args.subcommand == "bump":
        asyncio.run(
            _local_bump_pipeline(
                root=_resolve_workflow_dir(args.root),
                cooldown=cooldown,
                use_sha=args.sha,
                dry_run=args.dry_run,
            )
        )
    elif args.subcommand == "add_sha":
        asyncio.run(
            _local_swap_sha_pipeline(
                root=_resolve_workflow_dir(args.root),
                cooldown=cooldown,
                dry_run=args.dry_run,
            )
        )
    else:
        raise RuntimeError(f"Unknown subcommand: '{args.subcommand}'")


if __name__ == "__main__":
    main()
