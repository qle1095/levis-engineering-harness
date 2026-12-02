"""Read current activity from the local serial queue lanes without changing them."""

import json
import re
import subprocess
import time
from pathlib import Path

LANE_SUFFIX = re.compile(r"-lane([1-9][0-9]*)$")
PYTHON_RUNNER = re.compile(r"(?:\S*/)?python(?:\d+(?:\.\d+)*)?(?: -[a-z]+)* (/.+)$", re.I)
PHASES = ("checkout", "model", "host gate", "handoff", "release", "usage limit")
DRAIN_FLAG = "DRAIN_THREE_LEGACY_RUNNERS\n"


def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def process_snapshot():
    """One process listing per board read, keyed by the exact lane script argument."""
    try:
        result = subprocess.run(
            ["ps", "-ww", "-axo", "pid=,stat=,command="],
            capture_output=True, text=True, errors="replace", check=True, timeout=1,
        )
    except (OSError, subprocess.SubprocessError):
        return set(), {}
    pids, runners = set(), {}
    for line in result.stdout.splitlines():
        fields = line.split(maxsplit=2)
        if len(fields) != 3:
            continue
        pid, status, command = fields
        if not pid.isdecimal() or status.startswith("Z"):
            continue
        pid = int(pid)
        pids.add(pid)
        match = PYTHON_RUNNER.fullmatch(command)
        if match:
            script = Path(match[1])
            runners.setdefault(script, {})[pid] = status.startswith(("T", "t"))
    return pids, runners


def is_paused(folder, primary, pids):
    for directory in {folder.parent, primary, folder}:
        try:
            flag = (directory / "PAUSED").read_text(encoding="utf-8")
        except FileNotFoundError:
            continue
        except (OSError, UnicodeError):
            return True
        # Old dispatchers drain at their next boundary while replacement workers can take tickets.
        if directory == primary and flag.startswith(('DRAIN_FOR_UNFINISHED_FIRST\n', 'DRAIN_FOR_MODEL_INPUT_GUARD\n')):
            continue
        if directory != primary or not flag.startswith(DRAIN_FLAG):
            return True
        try:
            legacy_pids = json.loads(flag.splitlines()[1])
        except (ValueError, IndexError):
            return True
        if not isinstance(legacy_pids, list) or any(type(pid) is not int for pid in legacy_pids):
            return True
        if pids.intersection(legacy_pids):
            return True
    return False


def lane_activity(folder, members, pids, processes):
    suffix = LANE_SUFFIX.search(folder.name)
    number = int(suffix[1]) if suffix else 1
    primary = folder.with_name(folder.name[:suffix.start()]) if suffix else folder
    # The script itself can be a symlink shared by every lane. Its argument
    # must still name this lane, or another runner could validate a stale marker.
    workers = processes.get(folder.resolve() / "run.py", {})
    available = any(not suspended for suspended in workers.values())
    paused = is_paused(folder, primary, pids)
    quota = read_json(primary / "usage-limit.json")
    deadline = quota.get("retry_at") if isinstance(quota, dict) else None
    cooling_down = type(deadline) in (int, float) and deadline > time.time()
    marker = read_json(folder / "worker-phase.json")
    if not isinstance(marker, dict):
        marker = {}
    pid, phase = marker.get("pid"), marker.get("phase")

    for ticket in members:
        current = marker.get("ticket") == ticket["id"] and phase in PHASES
        live = current and type(pid) is int and pid in workers
        if live and phase != "usage limit":
            state = "paused" if workers[pid] else "running"
        elif paused or cooling_down or (workers and not available):
            state = "paused"
        elif available:
            state = "queued"
        elif current and ticket["state"] == "stopped":
            state = "stopped"
        else:
            state = "quiet"
        reported_phase = phase if live or (current and cooling_down and phase == "usage limit") else None
        yield ticket["id"], {"state": state, "lane": number, "phase": reported_phase}


def by_ticket(home, readable):
    tickets = {ticket["id"]: ticket for ticket in readable if ticket["stage"] != "done"}
    if not tickets:
        return {}
    lanes = {}
    for order in sorted((home / "queues").glob("*/lane-order.json")):
        rows = read_json(order)
        if not isinstance(rows, list):
            continue
        members = []
        for row in rows:
            ticket_id = row.get("ticket") if isinstance(row, dict) else None
            if isinstance(ticket_id, str) and ticket_id in tickets:
                members.append(tickets[ticket_id])
        if members:
            lanes[order.parent] = members
    activities = {}
    if lanes:
        pids, runners = process_snapshot()
        for folder, members in lanes.items():
            for ticket_id, activity in lane_activity(folder, members, pids, runners):
                if ticket_id not in activities or activity["state"] == "running":
                    activities[ticket_id] = activity
    # Tickets lined up for the Claude batch are queued, not waiting on Levi.
    for ahead in sorted((home / "queues").glob("*/claude-next.json")):
        rows = read_json(ahead)
        for ticket_id in rows if isinstance(rows, list) else []:
            if ticket_id in tickets and ticket_id not in activities:
                activities[ticket_id] = {"state": "queued", "lane": "Claude", "phase": None}
    return activities
