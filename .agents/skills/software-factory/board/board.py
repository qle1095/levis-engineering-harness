"""The live board: a local page that shows every ticket, and the small API it reads.

The board only reads. It never changes a ticket.
"""

import errno
import json
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import queue_activity
import tickets
from tickets import FactoryError
from usage import UsageIndex, summarize_usage

DEFAULT_PORT = 4747
BOARD_PAGE = Path(__file__).with_name("board.html")
# How often the running board looks for new sub-agent transcripts.
USAGE_SCAN_SECONDS = 10
# The queue checks Codex every 30 seconds. Allow three intervals before marking a reading stale.
USAGE_READING_MAX_AGE_SECONDS = 90
# The list leaves these out. They can be long, and the list is asked for every two seconds.
DETAIL_ONLY_FIELDS = ("updates",)

LIVE_USAGE = UsageIndex()


def with_usage(ticket, indexed=None):
    """Combine preserved Claude usage with live Codex usage, including for done tickets."""
    claude, codex = indexed if indexed is not None else LIVE_USAGE.agents_by_ticket(max_age=USAGE_SCAN_SECONDS)
    saved = ticket.get("usage")
    agents = (saved["agents"] if saved else claude.get(ticket["id"], [])) + codex.get(ticket["id"], [])
    ticket["usage"] = summarize_usage(agents, complete_cost=True) if agents else None
    return ticket


def summarize(ticket, indexed=None):
    summary = {key: value for key, value in with_usage(ticket, indexed).items() if key not in DETAIL_ONLY_FIELDS}
    summary["last_note"] = ticket["updates"][-1]["note"] if ticket["updates"] else ""
    if summary["usage"]:
        # The per-agent rows are for the drawer.
        summary["usage"] = {key: value for key, value in summary["usage"].items() if key != "agents"}
    return summary


def add_workflow_status(payload, ticket, activity):
    results = tickets.round_results(ticket)
    payload["round_results"] = results
    if activity:
        payload["queue_activity"] = activity
    if ticket["stage"] == "review":
        payload["review_status"] = review_status(ticket, results[-1] if results else {}, activity or {})
    return payload


def review_status(ticket, current_round, activity):
    """Describe review and release separately from the queue lane's activity."""
    verdict = current_round.get("review")
    verdict = verdict if verdict in ("ACCEPT", "REJECT") else None
    folder = tickets.ticket_folder(ticket["id"])
    repair = next(
        (path for name in ("integration-repair.md", "integration-plan.json")
         if (path := folder / name).is_file()),
        None,
    )
    if repair:
        record = queue_activity.read_json(repair)
        reason = record.get("reason") if isinstance(record, dict) else None
        status = "Integration repair required"
        reason = reason if isinstance(reason, str) and reason.strip() else repair.name
    elif verdict == "REJECT":
        status, reason = "Changes requested", None
    elif verdict is None:
        status, reason = "Awaiting reviewer verdict", None
    elif current_round.get("gate") != "PASS":
        status, reason = "Gate pass required", None
    elif activity.get("state") == "running" and activity.get("phase") == "release":
        # The worker enters this phase before acquiring the host publication lock.
        status, reason = "Release worker active", "This phase includes waiting for the host lock."
    elif ticket["state"] == "waiting":
        status, reason = "Awaiting next step", None
    elif ticket["state"] == "stopped" and activity.get("state") not in ("queued", "running"):
        status, reason = ("Release stopped" if activity else "Review handoff stopped"), None
    elif activity or (folder / "release-files.json").is_file():
        files = queue_activity.read_json(folder / "release-files.json")
        if isinstance(files, list) and files and all(
            isinstance(path, str) and path and not Path(path).is_absolute()
            and not {"..", ".git", "node_modules"}.intersection(Path(path).parts)
            for path in files
        ):
            status, reason = "Waiting to publish", None
        else:
            status, reason = "Awaiting release handoff", "The publisher needs a valid list of reviewed files."
    else:
        status, reason = "Ready to finish", None
    if not reason and ticket["state"] in ("stopped", "waiting") and ticket["updates"]:
        reason = ticket["updates"][-1]["note"]
    return {"verdict": verdict, "status": status, "reason": reason}


def queue_usage_limits(home):
    """Read configured caps and the last readings without contacting Codex."""
    now = time.time()
    for path in sorted((home / "queues").glob("*/usage-limit-policy.json")):
        policy = queue_activity.read_json(path)
        threshold = policy.get("threshold_percent") if isinstance(policy, dict) else None
        if type(threshold) not in (int, float) or not 0 < threshold <= 100:
            continue
        status = queue_activity.read_json(path.with_name("usage-limit-status.json"))
        status = status if isinstance(status, dict) else {}
        checked_at = status.get("checked_at")
        windows = status.get("windows")
        valid_reading = (
            type(checked_at) in (int, float) and 0 < checked_at <= now
            and isinstance(windows, list) and bool(windows)
            and all(
                isinstance(window, dict)
                and type(window.get("used_percent")) is int and window["used_percent"] >= 0
                and type(window.get("window_minutes")) is int and window["window_minutes"] > 0
                and type(window.get("resets_at")) in (int, type(None))
                for window in windows
            )
        )
        latch = queue_activity.read_json(path.with_name("usage-limit-latch.json"))
        yield {
            "queue": path.parent.name,
            "threshold_percent": threshold,
            "sampled_at": checked_at if valid_reading else None,
            "windows": [
                {key: window.get(key) for key in ("used_percent", "window_minutes", "resets_at")}
                for window in windows
            ] if valid_reading else [],
            "stale": valid_reading and (
                now - checked_at >= USAGE_READING_MAX_AGE_SECONDS
                or any(window.get("resets_at") is not None and window["resets_at"] <= now for window in windows)
            ),
            "pause_reason": latch.get("reason") if isinstance(latch, dict) else None,
        }


def board_payload():
    readable, unreadable = tickets.load_tickets()
    indexed = LIVE_USAGE.agents_by_ticket(max_age=USAGE_SCAN_SECONDS) if readable else None
    home = tickets.factory_home()
    activities = queue_activity.by_ticket(home, readable)
    summaries = [
        add_workflow_status(summarize(ticket, indexed), ticket, activities.get(ticket["id"]))
        for ticket in readable
    ]
    return {
        "home": str(home),
        "tickets": summaries,
        "unreadable": unreadable,
        "queue_usage_limits": list(queue_usage_limits(home)),
    }


def ticket_payload(ticket_id):
    ticket = with_usage(tickets.read_ticket(ticket_id))
    activities = queue_activity.by_ticket(tickets.factory_home(), [ticket])
    add_workflow_status(ticket, ticket, activities.get(ticket_id))
    ticket["files"] = tickets.list_files(ticket_id)
    return ticket


class BoardHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if not self.host_is_local():
            # A page on another site can point its own name at 127.0.0.1 to read the tickets.
            self.respond(403, "text/plain; charset=utf-8", b"this board only answers on localhost")
            return
        route = self.path.split("?", 1)[0]
        if route == "/":
            self.respond(200, "text/html; charset=utf-8", BOARD_PAGE.read_bytes())
        elif route == "/api/tickets":
            self.respond_json(board_payload())
        elif route.startswith("/api/tickets/"):
            self.respond_ticket_route(route[len("/api/tickets/"):])
        else:
            self.respond(404, "text/plain; charset=utf-8", b"not found")

    def host_is_local(self):
        port = self.server.server_address[1]
        return self.headers.get("Host") in ("127.0.0.1:%d" % port, "localhost:%d" % port)

    def respond_ticket_route(self, rest):
        """`<id>` is the full ticket. `<id>/files/<path>` is one document from its folder."""
        ticket_id, _, document = rest.partition("/files/")
        try:
            if document:
                text = tickets.read_file(ticket_id, document)
                self.respond(200, "text/plain; charset=utf-8", text.encode("utf-8"))
            else:
                self.respond_json(ticket_payload(ticket_id))
        except FactoryError as err:
            self.respond(404, "text/plain; charset=utf-8", str(err).encode("utf-8"))

    def respond_json(self, payload):
        self.respond(200, "application/json", json.dumps(payload).encode("utf-8"))

    def respond(self, status, content_type, body):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        # An open board asks every two seconds. Logging each ask is noise.
        pass


def board_is_running(url):
    try:
        with urllib.request.urlopen(url + "/api/tickets", timeout=2) as response:
            return "tickets" in json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError):
        return False


def serve(port):
    url = "http://127.0.0.1:%d" % port
    try:
        # Loopback only. Tickets hold request text and are not for the network.
        server = ThreadingHTTPServer(("127.0.0.1", port), BoardHandler)
    except OSError as err:
        if err.errno != errno.EADDRINUSE:
            raise FactoryError("cannot start the board on port %d: %s" % (port, err))
        if board_is_running(url):
            print("Board already running at %s" % url)
            return
        raise FactoryError("port %d is used by something that is not the board. Pass --port." % port)
    print("Board running at %s" % url, flush=True)
    print("Tickets: %s" % tickets.tickets_dir(), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
