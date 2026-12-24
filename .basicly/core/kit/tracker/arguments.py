from __future__ import annotations

import argparse
import importlib.util
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

DEFAULT_STATUS = "open"

DIRECTORY_HELP = "the ledger directory"
SESSION_HELP = (
    "the tracker session for a vault claim "
    "(default: BASICLY_TRACKER_SESSION, "
    "else the session id of orch, Codex, Copilot or Claude Code)"
)


def _kit(name: str) -> Any:
    module_name = f"basicly_tracker_kit_{name}"
    cached = sys.modules.get(module_name)
    if cached is not None:
        return cached
    path = Path(__file__).with_name(f"{name}.py")
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"the tracker kit's {name}.py is missing")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


search = _kit("search")


class _JoinLines(argparse.Action):
    def __call__(
        self,
        _parser: argparse.ArgumentParser,
        namespace: argparse.Namespace,
        values: Any,
        _option_string: str | None = None,
    ) -> None:
        earlier = getattr(namespace, self.dest, "") or ""
        setattr(namespace, self.dest, f"{earlier}\n{values}" if earlier else str(values))


def _add_shape_arguments(parser: Any) -> None:
    parser.add_argument(
        "--acceptance",
        action=_JoinLines,
        default="",
        metavar="TEXT",
        help="the acceptance criteria a check is derived from; one criterion per line",
    )
    parser.add_argument(
        "--requirements",
        action=_JoinLines,
        default="",
        metavar="TEXT",
        help="optional distinct constraints; validation checks the whole task",
    )
    parser.add_argument(
        "--description",
        default="",
        metavar="TEXT",
        help="the record's body, which may carry the sections as headings instead",
    )


def _listing_filters(parser: Any) -> None:
    parser.add_argument(
        "--status", action="append", default=None, help="only records at this status; repeat it"
    )
    parser.add_argument("--limit", type=int, default=None, help="at most this many records")
    parser.add_argument(
        "--query", default="", help="find records that hold every word, in any order"
    )
    parser.add_argument(
        "--summary", action="store_true", help="omit prose and history; fetch detail with show"
    )
    parser.add_argument(
        "--ready-for-delivery",
        action="store_true",
        help="only records marked ready for delivery, oldest mark first, with the wait in minutes",
    )


def _add_list_parser(sub: Any) -> None:
    listing = sub.add_parser("list", help="query the records the ledger holds")
    listing.add_argument("directory", help=DIRECTORY_HELP)
    _listing_filters(listing)
    all_projects_argument(listing)


def record_view_arguments(parser: Any) -> None:
    parser.add_argument("--view", choices=("full", "current", "history"), default="full")
    parser.add_argument("--snapshot", help="refuse retrieval from a changed record snapshot")
    parser.add_argument(
        "--json", action="store_true", help="print the id, status, holder and links the vault holds"
    )


def all_projects_argument(parser: Any) -> None:
    parser.add_argument(
        "--all-projects", action="store_true", help="every project the vault holds, not one"
    )


def parser(extend: Callable[[Any], None] | None = None) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Create, read, query and advance work items in a tracker kit ledger."
    )
    sub = parser.add_subparsers(dest="command", required=True)
    if extend is not None:
        extend(sub)

    create = sub.add_parser("create", help="mint a record id and append its first events")
    create.add_argument("directory", help=DIRECTORY_HELP)
    create.add_argument(
        "--prefix",
        default="",
        help="the id prefix, e.g. acme; default: the ledger's prefix setting",
    )
    create.add_argument("--title", default="", help="the record's title")
    create.add_argument(
        "--field",
        action="append",
        default=[],
        metavar="NAME=VALUE",
        help="an extra field; the value is read as JSON when it parses, else as a string",
    )
    create.add_argument("--status", default=DEFAULT_STATUS, help="the status to open it at")
    _add_shape_arguments(create)

    show = sub.add_parser("show", help="read one record's folded state and both edge directions")
    show.add_argument("directory", help=DIRECTORY_HELP)
    show.add_argument("record", help="the record id")
    record_view_arguments(show)

    _add_list_parser(sub)

    compaction = sub.add_parser(
        "compact", help="fold every pending writer shard into the trunk log and unlink it"
    )
    compaction.add_argument("directory", help=DIRECTORY_HELP)
    compaction.add_argument(
        "--writer",
        action="append",
        default=[],
        metavar="WRITER",
        help="only this writer's shard; repeats. Every shard when omitted",
    )

    shards = sub.add_parser("shards", help="the pending writer shards this ledger holds")
    shards.add_argument("directory", help=DIRECTORY_HELP)

    page = sub.add_parser("board", help="write one self-contained HTML page a human can open")
    page.add_argument("directory", help=DIRECTORY_HELP)
    page.add_argument("--out", default="tracker-board.html", help="the file to write")

    _add_commit_check(sub)

    check = sub.add_parser(
        "fsck", help="fold the whole log and report anything unparseable or broken"
    )
    check.add_argument("directory", help=DIRECTORY_HELP)
    check.add_argument(
        "--rebuild",
        action="store_true",
        help="delete every derived file and write it again from the log before checking",
    )

    loss = sub.add_parser(
        "acknowledge-loss", help="append an audit of proven unrecoverable history"
    )
    loss.add_argument("directory", help=DIRECTORY_HELP)
    loss.add_argument("record", help="the record whose history is lost")
    loss.add_argument("--sequence", type=int, action="append", required=True)
    loss.add_argument("--reason", required=True)
    loss.add_argument("--evidence", action="append", required=True)

    gate = sub.add_parser(
        "dor",
        help="the definition of ready: refuse a record that cannot be verified against",
    )
    gate.add_argument("directory", help=DIRECTORY_HELP)
    gate.add_argument("record", help="the record id")

    _kit("repository_arguments").add_parsers(sub)

    shape = sub.add_parser("scaffold", help="print what a record of one type must carry")
    shape.add_argument("directory", help=DIRECTORY_HELP)
    shape.add_argument("--type", default="", help="the record type, as its issue_type field")

    _add_query_parsers(sub)
    _add_write_parsers(sub)
    _add_config_parser(sub)
    return parser


def _add_query_parsers(sub: Any) -> None:
    for name, helping in (
        ("ready", "the ranked ready set: what can be worked on now"),
        ("blocked", "each dispatchable record that is not ready, and what holds it"),
        ("stats", "counts by status, plus the ready and blocked counts"),
        ("fields", "each record field, its role and its reader"),
        ("refine", "the open records a refinement pass owes: labelled refine or not ready"),
        ("migrate-fields", "move section-only acceptance criteria and requirements into fields"),
    ):
        view = sub.add_parser(name, help=helping)
        view.add_argument("directory", help=DIRECTORY_HELP)
        if name == "ready":
            view.add_argument("--limit", type=int, default=None, help="at most this many")
            view.add_argument("--mine", action="store_true", help="only records you hold")
            all_projects_argument(view)
    search.add_arguments(sub.add_parser(search.VERB, help=search.HELP))
    flow = sub.add_parser(
        "flow", help="per day: items delivered, median lead time, and the oldest waiting item"
    )
    flow.add_argument("directory", help=DIRECTORY_HELP)
    flow.add_argument("--days", type=int, default=7, help="the UTC days to print, today last")


def _add_write_parsers(sub: Any) -> None:
    child = sub.add_parser("child", help="mint the next child id under a parent")
    child.add_argument("directory", help=DIRECTORY_HELP)
    child.add_argument("parent", help="the parent record id")
    child.add_argument("--title", default="", help="the record's title")
    child.add_argument("--field", action="append", default=[], metavar="NAME=VALUE")
    child.add_argument("--status", default=DEFAULT_STATUS, help="the status to open it at")
    _add_shape_arguments(child)

    update = sub.add_parser("update", help="set a record's fields, status or labels")
    update.add_argument("directory", help=DIRECTORY_HELP)
    update.add_argument("record", help="the record id")
    update.add_argument("--field", action="append", default=[], metavar="NAME=VALUE")
    update.add_argument("--status", default="", help="the status to move it to")
    update.add_argument("--add-label", action="append", default=[], metavar="LABEL")
    update.add_argument("--remove-label", action="append", default=[], metavar="LABEL")
    update.add_argument(
        "--if-seq",
        type=int,
        default=None,
        help="refuse when a field this update writes changed after this seq, as show reports it",
    )
    _add_shape_arguments(update)

    closing = sub.add_parser("close", help="move records to the closed status")
    closing.add_argument("directory", help=DIRECTORY_HELP)
    closing.add_argument("record", nargs="+", help="the record ids to close")
    closing.add_argument("--reason", default="", help="why, recorded as a field")
    closing.add_argument("--resolution", choices=("completed", "cancelled"), default="completed")
    closing.add_argument("--superseded-by", default="", help="the record or tag that replaced it")

    _add_process_parsers(sub)

    note = sub.add_parser("comment", help="append one comment to a record")
    note.add_argument("directory", help=DIRECTORY_HELP)
    note.add_argument("record", help="the record id")
    note.add_argument("text", nargs="?", default=argparse.SUPPRESS, help="the comment body")
    note.add_argument("--text", dest="text", help="the comment body, as an option")

    _add_edge_parsers(sub)

    _add_hold_parsers(sub)

    settle = sub.add_parser("resolve", help="keep the current value of each conflicting fork")
    settle.add_argument("directory", help=DIRECTORY_HELP)
    settle.add_argument("record", help="the record id")

    _add_release_parser(sub)
    _add_ready_mark_parser(sub)

    removal = sub.add_parser("delete", help="tombstone a record; its id is never reused")
    removal.add_argument("directory", help=DIRECTORY_HELP)
    removal.add_argument("record", help="the record id")


def _add_edge_parsers(sub: Any) -> None:
    dep = sub.add_parser("dep", help="record a dependency edge on the dependent")
    dep.add_argument("directory", help=DIRECTORY_HELP)
    dep.add_argument("record", help="the dependent record id")
    dep.add_argument("target", help="the record it depends on")
    dep.add_argument("--type", dest="edge_type", default="blocks", help="the edge type")

    undep = sub.add_parser("undep", help="retract a dependency edge the dependent holds")
    undep.add_argument("directory", help=DIRECTORY_HELP)
    undep.add_argument("record", help="the dependent record id")
    undep.add_argument("target", help="the record it no longer depends on")
    undep.add_argument("--type", dest="edge_type", default="blocks", help="the edge type")

    reparent = sub.add_parser("reparent", help="move a record from its parent to another")
    reparent.add_argument("directory", help=DIRECTORY_HELP)
    reparent.add_argument("record", help="the record to move")
    reparent.add_argument("parent", help="its new parent")


def _add_hold_parsers(sub: Any) -> None:
    for name, helping in (
        ("assign", "reserve a record for a person without changing its status"),
        ("claim", "reserve a record for a person and set it in_progress"),
    ):
        hold = sub.add_parser(name, help=helping)
        hold.add_argument("directory", help=DIRECTORY_HELP)
        hold.add_argument("record", help="the record id")
        hold.add_argument("--to", default="", help="the holder; default: git config basicly.holder")
        hold.add_argument("--take", action="store_true", help="take it from its current holder")
        hold.add_argument("--session", help=SESSION_HELP)


def _add_release_parser(sub: Any) -> None:
    release = sub.add_parser("unassign", help="give a reserved record back")
    release.add_argument("directory", help=DIRECTORY_HELP)
    release.add_argument("record", help="the record id")
    release.add_argument("--by", default="", help="who gives it back; default: basicly.holder")
    release.add_argument("--take", action="store_true", help="release another holder's record")
    release.add_argument("--session", help=SESSION_HELP)


def _add_ready_mark_parser(sub: Any) -> None:
    mark = sub.add_parser("mark-ready", help="record that a built record waits for delivery")
    mark.add_argument("directory", help=DIRECTORY_HELP)
    mark.add_argument("record", help="the record id")
    mark.add_argument("--to", default="", help="the holder marking it; default: your holder name")
    action = mark.add_mutually_exclusive_group()
    again = "mark it again after a change"
    action.add_argument("--again", dest="mode", action="store_const", const="again", help=again)
    clear = "remove the ready mark"
    action.add_argument("--clear", dest="mode", action="store_const", const="clear", help=clear)
    mark.set_defaults(mode="")


def _add_config_parser(sub: Any) -> None:
    config = sub.add_parser("config", help="every tracker setting, its value and its source")
    config.add_argument("directory", help=DIRECTORY_HELP)
    actions = config.add_subparsers(dest="config_action")
    setting = actions.add_parser("set", help="set one setting in its one home")
    setting.add_argument("name", help="the setting, as config lists it")
    setting.add_argument("value", help="the value; a list or a number is read as JSON")


def _add_commit_check(sub: Any) -> None:
    claim_check = sub.add_parser(
        "commit-check", help="refuse a code commit that names no record the committer holds"
    )
    claim_check.add_argument("directory", help=DIRECTORY_HELP)
    claim_check.add_argument("message", help="the commit message file git passes to commit-msg")
    claim_check.add_argument("path", nargs="*", help="the staged paths")
    claim_check.add_argument("--stdin", action="store_true", help="read staged paths from stdin")
    claim_check.add_argument(
        "--ledger-label", default="", help="the repository ledger shown in remedies"
    )
    claim_check.add_argument(
        "--installed",
        action="append",
        default=[],
        help="a path an install manages, not code; a trailing / names a folder",
    )
    claim_check.add_argument(
        "--runner", default="", help="the tracker command a refusal tells the committer to type"
    )


def _add_process_parsers(sub: Any) -> None:
    for action in ("review", "confirm"):
        process = sub.add_parser(action, help="record current review or completion evidence")
        process.add_argument("directory", help=DIRECTORY_HELP)
        process.add_argument("record", help="the card id")
        process.add_argument("--evidence", required=True, help="the structured evidence as JSON")
