from __future__ import annotations

import argparse
import json
import re
import time
from collections.abc import Callable
from pathlib import Path

import runner
from orch_lessons import log
from orch_lessons.log import RefusedError
from orch_relay import record
from orch_state import relay_guard, store

from orch_pace import budget, context, costs, pace_notes, plan, share, snapshot

Clock = Callable[[], int]
MOMENTS = ("start", "done")
VAULT_CONFIG = ".basicly-tracker.toml"
QUICK_S = 15
SETUP = (
    "wrap the status line command in ~/.claude/settings.json as "
    "'orch-statusline-tap -- <your command>' (docs/design/usage-snapshot.md)"
)
PACE_CONFIG = "pace.json"
SESSION_RATE = "session_rate_pct_per_hour"
SESSION_RATE_DEFAULT = 5.0
WEEKLY_GUARD = "weekly_guard_from_pct"
WEEKLY_GUARD_DEFAULT = 50.0
START_MARK = "[pace start]"
DONE_MARK = "[pace done]"
START_NOTE = re.compile(
    r"^\[pace start\] five_hour=(?P<used>[0-9.]+) resets_at=(?P<resets>[0-9]+)(?: |$)"
)


def add_parsers(groups: argparse._SubParsersAction) -> None:
    pace = groups.add_parser("pace")
    actions = pace.add_subparsers(dest="action")
    note = actions.add_parser("note")
    note.add_argument("record")
    note.add_argument("moment", choices=MOMENTS)
    note.set_defaults(by="manual")
    actions.add_parser("import")


def now_s() -> int:
    return int(time.time())


def _state(path: Path, document: object, now: int) -> str:
    if not isinstance(document, dict) or document.get("format") != snapshot.FORMAT:
        return "unreadable or not " + snapshot.FORMAT
    if document.get("version") != snapshot.VERSION:
        version = document.get("version")
        return f"version {version!r}; this orch reads version {snapshot.VERSION}"
    if not snapshot.written_by(document, path.stem):
        return f"writer field is not {path.stem!r}"
    five = snapshot.windows(document).get("five_hour")
    if five is None:
        return "no five_hour reading"
    age = now - int(five["read_at"])  # type: ignore[call-overload]
    if age > plan.STALE_S:
        return f"stale: last five_hour reading {plan.span(age)} old"
    return ""


def fresh(environ: dict[str, str], now: int) -> tuple[Path, list[str], dict[str, snapshot.Window]]:
    where = snapshot.folder(environ)
    found = snapshot.documents(where)
    if not found:
        raise RefusedError(f"no usage snapshot in {where}; {SETUP}")
    kept: list[tuple[str, dict[str, snapshot.Window]]] = []
    skipped: list[str] = []
    for path, document in found:
        why = _state(path, document, now)
        if why:
            skipped.append(f"{path.name}: {why}")
        else:
            kept.append((path.stem, snapshot.windows(document)))
    if not kept:
        raise RefusedError(
            f"no fresh usage snapshot in {where} ({'; '.join(skipped)}); a five_hour reading "
            f"must be under {plan.STALE_S // 60} minutes old; a status line refresh writes one"
        )
    combined: dict[str, snapshot.Window] = {}
    for name in snapshot.WINDOWS:
        chosen = snapshot.best([w[name] for _, w in kept if name in w])
        if chosen is not None:
            combined[name] = chosen
    return where, [writer for writer, _ in kept], combined


def show(
    environ: dict[str, str], now: int, cwd: Path, tracker: record.Tracker | None = None
) -> str:
    where, writers, windows = fresh(environ, now)
    root = store.find(cwd, environ)
    five, seven = windows.get("five_hour"), windows.get("seven_day")
    advices: list[str] = []
    lines = [f"usage snapshots in {where}, fresh from: {', '.join(writers)}"]
    if five is not None:
        found = plan.pace("five_hour", five, now)
        advices.append(found.advice)
        lines.append(plan.line(found, now, budget.short_burn(five, now)))
    hold = None
    if seven is not None:
        used = plan.number(seven, "used_percentage")
        guard = weekly_guard(root)
        stored = stored_stop(root, now)
        binds = used >= guard or stored is not None
        today = budget.today(seven, now, stored)
        advice = budget.advise(used, today) if binds else budget.advise(used, None)
        advices.append(advice)
        lines.append(budget.seven_line(seven, five, now, advice))
        lines.append(budget.today_line(today))
        lines.append(budget.guard_line(used, guard, binds, stored is not None))
        hold = budget.sessions_hold(used, today, advice)
    lines.append(f"advice: {max(advices, key=plan.ADVICE.index, default='hold')}")
    if five is not None:
        count = working_count(cwd, environ)
        lines.append(plan.target_line(five, now, count))
        lines.append(plan.fit_line(five, now, count))
        assumed = session_rate(root)
        lines.append(hold or plan.sessions_line(five, now, count, assumed))
        found = plan.pace("five_hour", five, now)
        if not found.over and found.projected > plan.CLOSE_AT:
            keep = plan.keep_count(five, now, count, assumed)
            ranks = priorities(cwd, tracker)
            lines.append(plan.stop_line(found.projected, members(cwd, environ, ranks), keep))
    lines += context.lines(root)
    fetch = costs.once(cwd, environ)
    if five is not None:
        lines.append(share.line(cwd, int(plan.number(five, "resets_at")), root, environ, fetch))
    lines += costs.lines(cwd, environ, fetch)
    return "\n".join(lines)


def order_stop(environ: dict[str, str], now: int, cwd: Path) -> tuple[str, bool]:
    try:
        _, _, windows = fresh(environ, now)
    except RefusedError:
        return "today's stop unknown (no fresh usage snapshot); run orch pace", False
    seven = windows.get("seven_day")
    if seven is None:
        return "today's stop unknown (no seven_day reading); run orch pace", False
    root = store.find(cwd, environ)
    used = plan.number(seven, "used_percentage")
    stored = stored_stop(root, now)
    today = budget.today(seven, now, stored)
    binds = used >= weekly_guard(root) or stored is not None
    advice = budget.advise(used, today if binds else None)
    return f"{budget.today_line(today)}; orch pace advice: {advice}", advice == "close idle"


def pace_config(root: Path | None) -> tuple[object, str]:
    path = root / PACE_CONFIG if root else None
    if path is None or not path.is_file():
        return None, ""
    try:
        return json.loads(path.read_text(encoding="utf-8")), str(path)
    except (OSError, ValueError) as error:
        raise RefusedError(f"the pace config {path} is not readable JSON; fix it") from error


def stored_stop(root: Path | None, now: int) -> budget.Stop | None:
    value, path = pace_config(root)
    return budget.stored_stop(value, budget.day(now), path)


def _setting(root: Path | None, key: str, default: float, top: float | None = None) -> float:
    value, path = pace_config(root)
    if not path:
        return default
    found = value.get(key, default) if isinstance(value, dict) else None
    if (
        isinstance(found, bool)
        or not isinstance(found, int | float)
        or found <= 0
        or (top is not None and found > top)
    ):
        limit = f"above 0 and at most {top:g}" if top is not None else "above 0"
        raise RefusedError(
            f"the pace config {path} needs {key} as a number {limit}, "
            f'for example {{"{key}": {default:g}}}'
        )
    return float(found)


def session_rate(root: Path | None) -> float:
    return _setting(root, SESSION_RATE, SESSION_RATE_DEFAULT)


def weekly_guard(root: Path | None) -> float:
    return _setting(root, WEEKLY_GUARD, WEEKLY_GUARD_DEFAULT, 100.0)


def _dead(session: dict[str, object]) -> bool:
    pid, began = session.get("pid"), session.get("pid_start")
    return isinstance(pid, int) and isinstance(began, int) and store.alive(pid, began) is False


def working_count(cwd: Path, environ: dict[str, str]) -> int:
    root = store.find(cwd, environ)
    if root is None:
        return 0
    return sum(1 for s in store.sessions(root) if s.get("state") == "working" and not _dead(s))


def priorities(cwd: Path, tracker: record.Tracker | None) -> Callable[[str], int | None]:
    try:
        found = tracker or record.Tracker(log.repo_root(cwd))
    except RefusedError, OSError, ValueError:
        return lambda _item: None

    def rank(item: str) -> int | None:
        try:
            fields = found.show(item).get("fields")
        except RefusedError, OSError, ValueError:
            return None
        value = fields.get("priority") if isinstance(fields, dict) else None
        return value if isinstance(value, int) and not isinstance(value, bool) else None

    return rank


def members(
    cwd: Path, environ: dict[str, str], rank: Callable[[str], int | None]
) -> list[plan.Member]:
    root = store.find(cwd, environ)
    if root is None:
        return []
    found = []
    for session in store.sessions(root):
        name = str(session.get("name") or session.get("id") or "?")
        if _dead(session) or relay_guard.reserved(name):
            continue
        item = session.get("item") if isinstance(session.get("item"), str) else ""
        working_now = session.get("state") == "working"
        priority = rank(str(item)) if working_now and item else None
        found.append(plan.Member(name, working_now, priority, str(item)))
    return found


def working(cwd: Path, environ: dict[str, str]) -> str:
    if store.find(cwd, environ) is None:
        return ""
    return f" working_sessions={working_count(cwd, environ)}"


def note(
    args: argparse.Namespace,
    cwd: Path,
    environ: dict[str, str],
    now: int,
    tracker: record.Tracker | None = None,
) -> str:
    by = getattr(args, "by", "manual")
    path = pace_notes.location(cwd, environ)
    if path is None:
        raise RefusedError(f"no orch state folder keeps pace notes here; set {store.ROOT_ENV}")
    _, _, windows = fresh(environ, now)
    five = windows["five_hour"]
    used, resets = float(five["used_percentage"]), int(five["resets_at"])  # type: ignore[arg-type, call-overload]
    head = f"five_hour={used:.1f} resets_at={resets}"
    if args.moment == "start":
        text = f"{START_MARK} {head}{working(cwd, environ)} by={by}"
        pace_notes.add(path, args.record, text)
        return f"noted for {args.record} in {path}: {text}"
    starts = [
        m for t in pace_notes.texts(path, args.record) if (m := START_NOTE.match(t)) is not None
    ]
    if not starts:
        raise RefusedError(
            f"{args.record} has no {START_MARK} note; run: orch pace note {args.record} start"
        )
    began = starts[-1]
    found = tracker or record.Tracker(log.repo_root(cwd))
    shown = json.loads(found.runner([*found.base, "show", found.ledger, args.record]))
    fields = shown.get("fields", {}) if isinstance(shown, dict) else {}
    kind = fields.get("issue_type", "") if isinstance(fields, dict) else ""
    same = abs(resets - int(began["resets"])) <= snapshot.CYCLE_APART_S
    change = f"{used - float(began['used']):.1f}" if same else "unknown_crossed_reset"
    kind = kind or "unknown"
    text = f"{DONE_MARK} {head} change={change} type={kind}{working(cwd, environ)} by={by}"
    labels = fields.get("labels", "") if isinstance(fields, dict) else ""
    shown_labels = ",".join(map(str, labels)) if isinstance(labels, list) else str(labels or "")
    pace_notes.add(path, args.record, text, shown_labels)
    return f"noted for {args.record} in {path}: {text}"


def import_notes(cwd: Path, environ: dict[str, str], tracker: record.Tracker | None = None) -> str:
    path = pace_notes.location(cwd, environ)
    if path is None:
        raise RefusedError(f"no orch state folder keeps pace notes here; set {store.ROOT_ENV}")
    found = tracker or record.Tracker(log.repo_root(cwd))
    listed: list[object] = []
    for mark in pace_notes.MARKS:
        shown = json.loads(found.runner([*found.base, "list", found.ledger, "--query", mark]))
        records = shown.get("records", []) if isinstance(shown, dict) else []
        listed += records if isinstance(records, list) else []
    return f"imported {pace_notes.imported(path, listed)} pace note(s) into {path}"


def quick(argv: list[str]) -> str:
    done = runner.attempt(argv, QUICK_S)
    if done.code != 0:
        raise RefusedError(f"the tracker refused: {done.err.strip() or done.out.strip()}")
    return done.out


def auto(cwd: Path, environ: dict[str, str], args: argparse.Namespace) -> bool:
    try:
        repo = log.repo_root(cwd)
        if not (repo / VAULT_CONFIG).is_file():
            return False
        tracker = record.Tracker(repo, quick) if args.moment == "done" else None
        note(args, cwd, environ, now_s(), tracker)
    except RefusedError, OSError, ValueError, KeyError, TypeError:
        return False
    return True


def run(
    args: argparse.Namespace, cwd: Path, environ: dict[str, str], clock: Clock = now_s
) -> str | None:
    if args.group != "pace":
        return None
    if args.action == "note":
        return note(args, cwd, environ, clock())
    if args.action == "import":
        return import_notes(cwd, environ)
    return show(environ, clock(), cwd)
