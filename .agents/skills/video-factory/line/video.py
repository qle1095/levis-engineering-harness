#!/usr/bin/env python3
"""Video factory: the command the orchestrator runs.

    new      open a ticket
    brief    save the one-page idea Levi will approve
    levi     save what Levi said, in his words; --approves records his yes to the idea or the script
    update   write an update, move the ticket, set the video folder, start the next round
    gate     run the gate of the stage the ticket is in: facts, script, draw, voice, or package
    status   the ticket's stage, approvals, gates, chapters, and what every file says
    list     every ticket

This script is the only writer of ticket.json. It refuses a move the line does not
allow, so the order of the stations does not depend on anyone remembering it.
Standard library only.
"""

import argparse
import fcntl
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import date, datetime, timezone
from pathlib import Path

STAGES = ("idea", "research", "script", "draw", "voice", "sound", "package", "done")
GATE_OF_STAGE = {"research": "facts", "script": "script", "draw": "draw", "voice": "voice", "package": "package"}
SETTABLE_STATES = ("working", "waiting", "stopped")
ROUND_STAGES = ("draw", "voice")
ROUND_LIMIT = 4  # rounds of compose, gate, art director per stage before the line stops and asks Levi
RENDER_TIMEOUT_SECONDS = 1800
RENDER_WORKERS = 4

# The video's shape, decided with Levi. Lengths are estimated from words at a speaking pace;
# the real length is measured once the voice is in.
CHAPTER_COUNT = (4, 8)
CHAPTER_SECONDS = (60, 150)
VIDEO_MINUTES = (8, 15)
WORDS_PER_MINUTE = 155
HOOK_BEATS = 3  # the week's hook is stated within the first beats of the first chapter

# A fact older than this must be marked historical. Long enough to cover the latest annual filing.
MAX_FACT_AGE_DAYS = 400
FACT_FIELDS = ("id", "claim", "value", "unit", "as_of", "source", "locator", "primary")
TREE_KINDS = ("capability", "product")
TREE_STATUSES = ("shipped", "demonstrated", "in-development", "claimed-only", "not-started")

BRIEF_SECTIONS = ("summary", "hook", "tree", "node", "claim", "for", "the number", "working title", "levi owns", "payments")

# A figure is digits, a percent sign, or a word that states a quantity. One to ten are left out:
# "one thesis" and "two sides" are speech, not figures.
FIGURE = re.compile(
    r"\d|%|\bper cent\b|\b(hundreds?|thousands?|millions?|billions?|trillions?|percent|half|halves|"
    r"double[sd]?|doubling|triple[sd]?|tripling|twice|dozens?|eleven|twelve|thirteen|fourteen|fifteen|"
    r"sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|"
    r"(two|three|four|five|six|seven|eight|nine|ten|twenty|hundred|thousand)fold)\b",
    re.I,
)
NUMBER_WORD = re.compile(FIGURE.pattern.replace(r"\d|%|", ""), re.I)
# Phrases that tell a viewer what to do with money. The videos explain reasoning; they never advise.
ADVICE = re.compile(
    r"\b("
    r"(you|we|everyone|people)\s+(should|must|need\s+to|have\s+to|ought\s+to|gotta)\s+(buy|sell|short|own|invest|get\s+in|load\s+up)"
    r"|(buy|sell|short)(ing)?\s+(more\s+|some\s+|the\s+)?(stock|stocks|shares|calls|puts|options)"
    r"|buy\s+(the\s+dip|now|today|before)"
    r"|sell\s+(now|today|before|everything)"
    r"|(time|chance)\s+to\s+(buy|sell|get\s+in)"
    r"|price\s+targets?|target\s+price"
    r"|strong\s+buy|is\s+a\s+(buy|sell)"
    r"|load\s+up|back\s+up\s+the\s+truck|to\s+the\s+moon"
    r"|guaranteed\s+(returns?|gains?|profits?)"
    r"|(can't|cannot|can\s+not)\s+lose"
    r"|easy\s+money|free\s+money|get\s+rich"
    r"|before\s+it'?s\s+too\s+late"
    r"|(stock|shares|share\s+price|price)\s+(will|is\s+going\s+to|gonna|could)\s+(\d+x|double|triple|moon|soar|explode)"
    r")\b",
    re.I,
)
NOT_ADVICE = re.compile(r"not\s+financial\s+advice", re.I)
TIMESTAMP_LINE = re.compile(r"^\(?((\d{1,2}):)?(\d{1,2}):(\d{2})\)?\s")

TICKET_ID = re.compile(r"^[a-z0-9][a-z0-9-]*$")
FACT_ID = re.compile(r"^[a-z][a-z0-9-]*$")
CHAPTER_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
COMPANY = re.compile(r"^[a-z][a-z0-9-]*$")
VERDICT_LINE = re.compile(r"^[A-Z-]+: [A-Z-]+$")
SLUG_LENGTH = 40


class LineError(Exception):
    """A failure the caller can fix, or a move the line refuses. The CLI prints it and exits non-zero."""


# ---- Where things live --------------------------------------------------------


def factory_home():
    override = os.environ.get("VIDEO_FACTORY_HOME")
    return Path(override) if override else Path.home() / ".video-factory"


def tickets_dir():
    return factory_home() / "tickets"


def trees_dir():
    """The channel's tech trees, one file per company. They outlive any one ticket."""
    return factory_home() / "trees"


def engine_root():
    override = os.environ.get("VIDEO_ENGINE")
    return Path(override) if override else Path.home() / "code" / "claude-video"


def utc_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def one_line(text, field):
    cleaned = " ".join((text or "").split())
    if not cleaned:
        raise LineError("%s is empty" % field)
    return cleaned


def ticket_folder(ticket_id):
    # The id becomes a path, so it is checked before it is joined to one.
    if not TICKET_ID.match(ticket_id):
        raise LineError("ticket id may only hold lowercase letters, digits, and hyphens: %r" % ticket_id)
    return tickets_dir() / ticket_id


def read_ticket(ticket_id):
    path = ticket_folder(ticket_id) / "ticket.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise LineError("no ticket named %r under %s" % (ticket_id, tickets_dir()))
    except ValueError as err:
        raise LineError("ticket file is not valid JSON: %s (%s)" % (path, err))


def write_json(path, data):
    # Write to a file of its own, then swap it in, so no reader sees half a file.
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, scratch = tempfile.mkstemp(dir=path.parent, prefix=path.stem + "-", suffix=".tmp")
    with os.fdopen(handle, "w", encoding="utf-8") as out:
        out.write(json.dumps(data, indent=2) + "\n")
    os.replace(scratch, path)


def write_ticket(ticket):
    write_json(ticket_folder(ticket["id"]) / "ticket.json", ticket)


@contextmanager
def ticket_lock(ticket_id):
    """One writer at a time per ticket. Without it, two updates read the same file and one is lost."""
    folder = ticket_folder(ticket_id)
    if not folder.is_dir():
        raise LineError("no ticket named %r under %s" % (ticket_id, tickets_dir()))
    with open(folder / "ticket.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def append_update(ticket, note):
    ticket["updated"] = utc_now()
    ticket["updates"].append({"at": ticket["updated"], "stage": ticket["stage"], "state": ticket["state"], "note": note})


def first_line(path):
    try:
        with path.open(encoding="utf-8", errors="replace") as lines:
            return lines.readline().strip()
    except OSError:
        return None


def require_first_line(path, expected, then):
    found = first_line(path)
    if found == expected:
        return
    saw = "It is missing." if found is None else "It starts with `%s`." % found
    raise LineError("refused: %s must start with `%s`. %s %s" % (path.name, expected, saw, then))


def section_of(text, heading):
    """The non-blank lines under `## <heading>`."""
    found, inside = [], False
    for line in text.splitlines():
        if line.startswith("## "):
            if inside:
                break
            inside = line[3:].strip().lower() == heading
        elif inside and line.strip():
            found.append(line.strip())
    return found


def file_hash(path):
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def load_json(path, what):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise LineError("%s is missing: %s" % (what, path))
    except ValueError as err:
        raise LineError("%s is not valid JSON: %s (%s)" % (what, path, err))


# ---- The video folder and its chapters ---------------------------------------


def video_folder(ticket):
    if not ticket.get("video"):
        raise LineError("refused: the ticket has no video folder. Set it with `update %s --video <path>`." % ticket["id"])
    folder = Path(ticket["video"])
    if not folder.is_dir():
        raise LineError("refused: the video folder is not there: %s" % folder)
    return folder


def chapters(ticket):
    """Chapter folders in order: each sub-folder of the video folder that holds a SCRIPT.md."""
    folder = video_folder(ticket)
    found = sorted(p.name for p in folder.iterdir() if p.is_dir() and (p / "SCRIPT.md").is_file())
    bad = [name for name in found if not CHAPTER_ID.match(name)]
    if bad:
        raise LineError("chapter folder names may hold letters, digits, dots, hyphens and underscores only: %s" % ", ".join(bad))
    if not found:
        raise LineError("refused: no chapter folder with a SCRIPT.md in %s" % folder)
    return found


def beat_rows(script):
    """The beat table of a chapter's SCRIPT.md, as dicts keyed by lowercase column header.

    The table is the one whose header row starts `| # |` and has a VO column, as scripts/voice.mjs reads it.
    """
    lines = script.read_text(encoding="utf-8", errors="replace").splitlines()
    header = next((i for i, l in enumerate(lines) if re.match(r"^\|\s*#\s*\|", l) and re.search(r"\|\s*vo", l, re.I)), None)
    if header is None:
        raise LineError("%s has no beat table (a row starting `| # |` with a VO column)" % script)
    cols = [c.strip().lower() for c in lines[header].split("|")[1:-1]]
    rows = []
    for line in lines[header + 2 :]:
        if not line.startswith("|"):
            break
        cells = [c.strip() for c in line.split("|")[1:-1]]
        rows.append(dict(zip(cols, cells)))
    return cols, rows


def column(cols, prefix):
    return next((c for c in cols if c.startswith(prefix)), None)


def fact_ids_in(cell):
    """Fact ids from a beat's facts cell: `f01, f03`. A dash or blank means none."""
    tokens = [t.strip("`*") for t in re.split(r"[,;\s]+", cell or "")]
    return [t for t in tokens if t and t not in ("-", "—", "–")]


def spoken(cell):
    return (cell or "").replace("**", "").strip().strip('"“”')


# ---- The ledger and the tree -------------------------------------------------


def ledger(ticket_id):
    data = load_json(ticket_folder(ticket_id) / "facts.json", "the fact ledger")
    if not isinstance(data, dict) or not isinstance(data.get("facts"), list):
        raise LineError("facts.json must be an object with a `facts` list")
    return data


def facts_by_id(ticket_id):
    return {f.get("id"): f for f in ledger(ticket_id)["facts"] if isinstance(f, dict)}


def strip_names(text, names):
    """Product names that hold digits (Falcon 9, Model 3) are names, not figures."""
    for name in sorted(names, key=len, reverse=True):
        text = text.replace(name, " ")
    return text


def name_problem(name):
    if not isinstance(name, str) or not re.match(r"^[A-Za-z]", name) or not re.search(r"\d", name):
        return "a name starts with a letter and holds a digit"
    if len(name) > 40 or NUMBER_WORD.search(name) or "%" in name:
        return "a name may not hold a number word or a percent"
    tokens = name.split()
    if not any(re.match(r"^[A-Za-z]{2,}", t) for t in tokens) or sum(t.isdigit() for t in tokens) > 1:
        return "a name needs a word of two or more letters and at most one bare number"
    return None


def parse_day(value):
    try:
        return datetime.strptime(str(value), "%Y-%m-%d").date()
    except ValueError:
        return None


def check_facts(ticket_id, max_age_days, today=None):
    """Every rule of the facts gate. Returns the list of problems; empty means the gate passes."""
    folder, today = ticket_folder(ticket_id), today or date.today()
    data, problems = ledger(ticket_id), []
    facts = [f for f in data["facts"] if isinstance(f, dict)]
    if len(facts) != len(data["facts"]):
        problems.append("facts.json: every entry in `facts` must be an object")
    seen = set()
    for fact in facts:
        fid = fact.get("id")
        where = "fact %s" % fid
        missing = [k for k in FACT_FIELDS if fact.get(k) in (None, "")]
        if missing:
            problems.append("%s is missing %s" % (where, ", ".join(missing)))
        if not isinstance(fid, str) or not FACT_ID.match(fid):
            problems.append("%s: an id is lowercase letters, digits and hyphens, starting with a letter" % where)
        elif fid in seen:
            problems.append("%s appears twice in the ledger" % where)
        seen.add(fid)
        if fact.get("source") and not str(fact["source"]).startswith(("http://", "https://")):
            problems.append("%s: the source must be a URL" % where)
        if not isinstance(fact.get("primary"), bool):
            problems.append("%s: `primary` must be true or false" % where)
        day = parse_day(fact.get("as_of"))
        if fact.get("as_of") and not day:
            problems.append("%s: as_of must be a date, YYYY-MM-DD, not %r" % (where, fact.get("as_of")))
        elif day and day > today:
            problems.append("%s: as_of %s is in the future" % (where, day))
        elif day and (today - day).days > max_age_days and fact.get("historical") is not True:
            problems.append(
                "%s is %d days old (as of %s). Over %d days it must be replaced by a newer figure or marked `historical`"
                % (where, (today - day).days, day, max_age_days)
            )
    for name in data.get("names", []):
        why = name_problem(name)
        if why:
            problems.append("names: %r is refused: %s" % (name, why))
    if not any(f.get("brief") is True for f in facts):
        problems.append("no fact is marked `brief`: mark the facts the brief's hook, claim and number stand on")
    if not any(f.get("hook") is True for f in facts):
        problems.append("no fact is marked `hook`: the week's event, with its date, must be in the ledger")

    problems += check_factcheck(folder, facts)
    problems += check_tree(folder, {f.get("id") for f in facts})
    return problems


def check_factcheck(folder, facts):
    """Every fact and every node status was checked by the fact-checker, verified, and not changed since."""
    problems = []
    verdict = first_line(folder / "factcheck.md")
    if verdict != "FACTCHECK: ALL-VERIFIED":
        problems.append("factcheck.md must start with `FACTCHECK: ALL-VERIFIED`; it %s" % ("is missing" if verdict is None else "starts with `%s`" % verdict))
    try:
        check = load_json(folder / "factcheck.json", "the fact-check record")
    except LineError as err:
        return problems + [str(err)]
    checks = {c.get("id"): c for c in check.get("checks", []) if isinstance(c, dict)}
    for fact in facts:
        fid, mark = fact.get("id"), checks.get(fact.get("id"))
        if not mark:
            problems.append("fact %s was never checked by the fact-checker" % fid)
        elif mark.get("verdict") == "rejected":
            problems.append("fact %s was rejected: %s. The researcher removes or replaces it" % (fid, mark.get("reason") or "no reason given"))
        elif mark.get("verdict") != "verified":
            problems.append("fact %s: the fact-checker's verdict is %r, not `verified`" % (fid, mark.get("verdict")))
        else:
            changed = [k for k in ("value", "as_of", "source") if mark.get(k) != fact.get(k)]
            if changed:
                problems.append("fact %s changed after it was checked (%s). The fact-checker checks it again" % (fid, ", ".join(changed)))
    status_checks = {c.get("node"): c for c in check.get("statuses", []) if isinstance(c, dict)}
    tree_path = folder / "tree.json"
    if tree_path.is_file():
        try:
            nodes = load_json(tree_path, "the tech tree").get("nodes", [])
        except (LineError, AttributeError):
            nodes = []  # check_tree reports a broken tree
        for node in nodes:
            if not isinstance(node, dict) or node.get("status") == "not-started":
                continue
            mark = status_checks.get(node.get("id"))
            if not mark:
                problems.append("node %s: its status was never checked by the fact-checker" % node.get("id"))
            elif mark.get("verdict") != "verified":
                problems.append("node %s: status %r was %s: %s" % (node.get("id"), node.get("status"), mark.get("verdict"), mark.get("reason") or "no reason given"))
            elif mark.get("status") != node.get("status"):
                problems.append("node %s: status changed to %r after %r was checked" % (node.get("id"), node.get("status"), mark.get("status")))
    return problems


def check_tree(folder, fact_ids):
    """tree.json: nodes, dependencies, and a status per node that cites the facts behind it."""
    try:
        tree = load_json(folder / "tree.json", "the tech tree")
    except LineError as err:
        return [str(err)]
    nodes = tree.get("nodes") if isinstance(tree, dict) else None
    if not isinstance(nodes, list) or not nodes:
        return ["tree.json must have a non-empty `nodes` list"]
    problems, ids = [], set()
    for node in nodes:
        if not isinstance(node, dict):
            problems.append("tree.json: every node must be an object")
            continue
        nid = node.get("id")
        where = "node %s" % nid
        if not isinstance(nid, str) or not FACT_ID.match(nid) or nid in ids:
            problems.append("%s: a node id is unique, lowercase letters, digits and hyphens" % where)
        ids.add(nid)
        if not node.get("name"):
            problems.append("%s has no name" % where)
        if node.get("kind") not in TREE_KINDS:
            problems.append("%s: kind must be one of %s" % (where, ", ".join(TREE_KINDS)))
        owners = node.get("owners")
        if not isinstance(owners, list) or not owners or not all(isinstance(o, str) and COMPANY.match(o) for o in owners):
            problems.append("%s: owners is a list of company names, lowercase (two or more means shared)" % where)
        status, cited = node.get("status"), node.get("facts") or []
        if status not in TREE_STATUSES:
            problems.append("%s: status must be one of %s" % (where, ", ".join(TREE_STATUSES)))
        elif status != "not-started" and not cited:
            problems.append("%s: status %r cites no fact. With no evidence a node is not-started, or it goes" % (where, status))
        for fid in cited:
            if fid not in fact_ids:
                problems.append("%s cites %s, which is not in the ledger" % (where, fid))
    edges = tree.get("edges", [])
    graph = {nid: [] for nid in ids}
    for edge in edges if isinstance(edges, list) else []:
        if not isinstance(edge, dict) or edge.get("from") not in ids or edge.get("to") not in ids:
            problems.append("tree.json: edge %r must join two nodes in the tree (from = the prerequisite, to = what it unlocks)" % (edge,))
            continue
        graph[edge["from"]].append(edge["to"])
    if has_cycle(graph):
        problems.append("tree.json: the dependencies go in a circle. A node cannot depend on itself")
    return problems


def has_cycle(graph):
    state = {}

    def visit(node):
        state[node] = "open"
        for nxt in graph.get(node, []):
            if state.get(nxt) == "open" or (nxt not in state and visit(nxt)):
                return True
        state[node] = "closed"
        return False

    return any(node not in state and visit(node) for node in graph)


def merge_into_channel_trees(ticket_id):
    """After the facts gate passes, add this video's verified evidence to the channel's trees.

    One file per company. A status change keeps the old status, the date, and the fact that changed it,
    so "where the company is at" builds up over videos.
    """
    folder = ticket_folder(ticket_id)
    tree, facts = load_json(folder / "tree.json", "the tech tree"), facts_by_id(ticket_id)
    nodes = {n["id"]: n for n in tree["nodes"]}
    changed = []
    for company in sorted({o for n in nodes.values() for o in n["owners"]}):
        path = trees_dir() / ("%s.json" % company)
        store = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {"company": company, "nodes": {}, "edges": []}
        for nid, node in nodes.items():
            if company not in node["owners"]:
                continue
            evidence = [
                {"fact": fid, "claim": facts[fid]["claim"], "as_of": facts[fid]["as_of"], "source": facts[fid]["source"], "ticket": ticket_id}
                for fid in node.get("facts") or []
            ]
            dated = max([e["as_of"] for e in evidence] or [date.today().isoformat()])
            kept = store["nodes"].get(nid)
            if kept is None:
                kept = store["nodes"][nid] = {"name": node["name"], "kind": node["kind"], "owners": node["owners"], "status": None, "since": None, "evidence": [], "history": []}
            known = {(e["fact"], e["ticket"]) for e in kept["evidence"]}
            kept["evidence"] += [e for e in evidence if (e["fact"], e["ticket"]) not in known]
            if kept["status"] != node["status"]:
                kept["history"].append({"date": dated, "from": kept["status"], "to": node["status"], "facts": node.get("facts") or [], "ticket": ticket_id})
                kept.update(status=node["status"], since=dated)
                changed.append("%s/%s: %s" % (company, nid, node["status"]))
        for edge in tree.get("edges", []):
            if company in nodes[edge["to"]]["owners"] and edge not in store["edges"]:
                store["edges"].append({"from": edge["from"], "to": edge["to"]})
        write_json(path, store)
    return changed


# ---- The script check ---------------------------------------------------------


def check_script(ticket):
    """Every rule of the script gate a script can decide. Returns (problems, used fact ids)."""
    facts, names = facts_by_id(ticket["id"]), ledger(ticket["id"]).get("names", [])
    problems, used, total_words = [], set(), 0
    names_ = chapters(ticket)
    low, high = CHAPTER_COUNT
    if not low <= len(names_) <= high:
        problems.append("the video has %d chapters; it needs %d to %d" % (len(names_), low, high))
    for index, chapter in enumerate(names_):
        script = video_folder(ticket) / chapter / "SCRIPT.md"
        cols, rows = beat_rows(script)
        vo, fact_col = column(cols, "vo"), column(cols, "fact")
        screen = [c for c in cols if "screen" in c]
        if not fact_col:
            problems.append("%s: the beat table has no facts column" % chapter)
            continue
        if not rows:
            problems.append("%s: the beat table has no beats" % chapter)
        words = 0
        for row in rows:
            beat = "%s beat %s" % (chapter, row.get("#", "?"))
            said = spoken(row.get(vo))
            shown = " ".join(spoken(row.get(c)) for c in screen)
            words += len(said.split())
            ids = fact_ids_in(row.get(fact_col))
            used.update(ids)
            for text, how in ((said, "says"), (shown, "shows")):
                if text and FIGURE.search(strip_names(text, names)) and not ids:
                    problems.append('%s %s a figure and names no fact id: "%s"' % (beat, how, text))
                hit = ADVICE.search(text)
                if hit:
                    problems.append('%s %s advice ("%s"). The video explains reasoning; it never tells viewers what to do with money' % (beat, how, hit.group(0)))
            for fid in ids:
                if fid not in facts:
                    problems.append("%s names %s, which is not a verified fact in the ledger" % (beat, fid))
        if index == 0 and not any(facts.get(fid, {}).get("hook") is True for row in rows[:HOOK_BEATS] for fid in fact_ids_in(row.get(fact_col))):
            problems.append("%s: none of the first %d beats cites the hook fact. The video opens on the week's event" % (chapter, HOOK_BEATS))
        seconds = words * 60.0 / WORDS_PER_MINUTE
        if not CHAPTER_SECONDS[0] <= seconds <= CHAPTER_SECONDS[1]:
            problems.append(
                "%s: %d words is about %d seconds at %d words a minute; a chapter is %d to %d seconds"
                % (chapter, words, seconds, WORDS_PER_MINUTE, CHAPTER_SECONDS[0], CHAPTER_SECONDS[1])
            )
        total_words += words
    minutes = total_words / float(WORDS_PER_MINUTE)
    if not VIDEO_MINUTES[0] <= minutes <= VIDEO_MINUTES[1]:
        problems.append(
            "the narration is %d words, about %.1f minutes at %d words a minute; a video is %d to %d minutes"
            % (total_words, minutes, WORDS_PER_MINUTE, VIDEO_MINUTES[0], VIDEO_MINUTES[1])
        )
    return problems, used


# ---- File fingerprints: what a gate or an approval was given ------------------


def facts_files(ticket):
    folder = ticket_folder(ticket["id"])
    return {name: file_hash(folder / name) for name in ("facts.json", "factcheck.json", "tree.json")}


def script_files(ticket):
    folder = video_folder(ticket)
    hashes = {"video:%s/SCRIPT.md" % c: file_hash(folder / c / "SCRIPT.md") for c in chapters(ticket)}
    hashes.update(facts_files(ticket))
    return hashes


def package_files(ticket):
    folder = video_folder(ticket) / "package"
    hashes = {"package/%s" % n: file_hash(folder / n) for n in ("description.txt", "thumbnail.png")}
    hashes.update(script_files(ticket))
    return hashes


def chapter_fingerprint(ticket, chapter):
    """What the art director judged: the chapter's film and timing, and the hologram kit and props it draws with."""
    folder, engine = video_folder(ticket) / chapter, engine_root()
    parts = [folder / "film.html", folder / "timeline.js", engine / "templates" / "holo.js"]
    props = engine / "props" / "holo"
    parts += sorted(props.rglob("*.js")) if props.is_dir() else []
    digest = hashlib.sha256()
    for path in parts:
        digest.update(str(path).encode() + b"\0" + (file_hash(path) or "missing").encode() + b"\0")
    return digest.hexdigest()


def gate_is_current(ticket, name, files):
    record = ticket.get("gates", {}).get(name)
    return bool(record and record.get("passed") and record.get("files") == files)


def approval_is_current(ticket, what, files):
    record = ticket.get("approved", {}).get(what)
    return bool(record and record.get("files") == files)


# ---- Chapters through the draw loop ------------------------------------------


def art_state(ticket, chapter):
    """accepted, rejected, waiting (the gate passed it, no verdict yet), moved (changed since judged), or new."""
    judged = ticket.get("judged", {}).get(chapter)
    if not judged:
        return "new"
    if judged["fingerprint"] != chapter_fingerprint(ticket, chapter):
        return "moved"
    verdict = first_line(ticket_folder(ticket["id"]) / ("round-%d" % judged["round"]) / ("art-%s.md" % chapter))
    return {"ART: ACCEPT": "accepted", "ART: REJECT": "rejected"}.get(verdict, "waiting")


def require_all_accepted(ticket):
    open_ = ["%s (%s)" % (c, s) for c in chapters(ticket) for s in [art_state(ticket, c)] if s != "accepted"]
    if open_:
        raise LineError(
            "refused: the art director has not accepted every chapter as it is now: %s. "
            "A rejected chapter: `update %s --next-round`, then its compositor. A new or moved one: `gate %s`, then the art director. "
            "Waiting: the art director has not written its verdict yet." % (", ".join(open_), ticket["id"], ticket["id"])
        )


def voice_source(chapter_folder):
    """'take' for Levi's recording, 'scratch' for a TTS voice, None when the files cannot tell.

    A marker in voice/beats.json wins. Without one, today's scripts/voice.mjs leaves evidence:
    --audio writes voice/vo16.wav, and the scratch voice writes one clip per beat (bNN.aiff or .mp3).
    """
    voice = chapter_folder / "voice"
    try:
        beats = json.loads((voice / "beats.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if isinstance(beats.get("scratch"), bool):
        return "scratch" if beats["scratch"] else "take"
    source = str(beats.get("source") or "").lower()
    if source in ("audio", "take", "recording", "human"):
        return "take"
    if source in ("tts", "say", "grok", "scratch"):
        return "scratch"
    if beats.get("audio"):
        return "take"
    if beats.get("tts"):
        return "scratch"
    take, clips = voice / "vo16.wav", list(voice.glob("b[0-9]*.aiff")) + list(voice.glob("b[0-9]*.mp3"))
    if take.is_file() and all(c.stat().st_mtime <= take.stat().st_mtime for c in clips):
        return "take"
    return "scratch" if clips else None


def require_levis_voice(ticket):
    problems = []
    for chapter in chapters(ticket):
        source = voice_source(video_folder(ticket) / chapter)
        if source == "scratch":
            problems.append("%s is on the scratch voice" % chapter)
        elif source is None:
            problems.append("%s: cannot tell whose voice it is (no voice/beats.json, or it names no source)" % chapter)
    if problems:
        raise LineError(
            "refused: %s. Align Levi's take for each chapter (see longform-format.md in the engine), then try again."
            % "; ".join(problems)
        )


def start_round(ticket):
    if ticket["stage_rounds"] >= ticket["round_limit"]:
        raise LineError(
            "refused: %d rounds in %s ended without every chapter accepted. Mark the ticket stopped and tell Levi "
            "what is in the way. If he says to keep going, pass --more-rounds." % (ticket["stage_rounds"], ticket["stage"])
        )
    ticket["rounds"] += 1
    ticket["stage_rounds"] += 1
    (ticket_folder(ticket["id"]) / ("round-%d" % ticket["rounds"])).mkdir(exist_ok=True)


# ---- Opening a ticket, the brief, and Levi's words ---------------------------


def slugify(title):
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    if len(slug) > SLUG_LENGTH:
        slug = slug[: SLUG_LENGTH + 1].rsplit("-", 1)[0]
    return slug[:SLUG_LENGTH] or "video"


def create_ticket(title, request):
    title = one_line(title, "title")
    if not (request or "").strip():
        raise LineError("request is empty")
    tickets_dir().mkdir(parents=True, exist_ok=True)
    base, suffix = "%s-%s" % (datetime.now().strftime("%Y-%m-%d"), slugify(title)), 1
    while True:
        ticket_id = base if suffix == 1 else "%s-%d" % (base, suffix)
        try:
            (tickets_dir() / ticket_id).mkdir()  # fails if another session got there first
            break
        except FileExistsError:
            suffix += 1
    now = utc_now()
    ticket = {
        "id": ticket_id, "title": title, "video": None, "stage": "idea", "state": "working",
        "rounds": 0, "stage_rounds": 0, "round_limit": ROUND_LIMIT,
        "gates": {}, "approved": {}, "judged": {},
        "created": now, "updated": now,
        "updates": [{"at": now, "stage": "idea", "state": "working", "note": "Ticket opened."}],
    }
    (ticket_folder(ticket_id) / "request.md").write_text("# Request\n\n%s\n" % request.strip(), encoding="utf-8")
    write_ticket(ticket)
    return ticket


def save_brief(ticket_id, text):
    """The one-page idea. Every section must be there and filled; the hook carries a date."""
    text = re.sub(r"^BRIEF: [A-Z-]+\s*\n", "", text.strip() + "\n")
    missing = [s for s in BRIEF_SECTIONS if not section_of(text, s)]
    if missing:
        raise LineError("refused: the brief needs these sections, each filled: %s" % ", ".join("## " + s.title() for s in missing))
    if not any(parse_day(d) for d in re.findall(r"\d{4}-\d{2}-\d{2}", " ".join(section_of(text, "hook")))):
        raise LineError("refused: the hook must say when it happened, as a date YYYY-MM-DD")
    with ticket_lock(ticket_id):
        ticket = read_ticket(ticket_id)
        if ticket["stage"] != "idea":
            raise LineError("refused: the brief is written in idea. This ticket is in %s; move it back to idea first." % ticket["stage"])
        path = ticket_folder(ticket_id) / "brief.md"
        path.write_text("BRIEF: READY\n\n" + text, encoding="utf-8")
        append_update(ticket, "Brief saved. Waiting for Levi's approval.")
        write_ticket(ticket)
    return path


def record_levi(ticket_id, about, words, approves=None):
    """Append what Levi said, verbatim. With `approves`, also record that he approved the files as they are now."""
    about = one_line(about, "about")
    if not words.strip():
        raise LineError("Levi's words are empty")
    with ticket_lock(ticket_id):
        ticket = read_ticket(ticket_id)
        if approves:
            ticket.setdefault("approved", {})[approves] = {"files": approvable_files(ticket, approves), "at": utc_now()}
        path = ticket_folder(ticket_id) / "levi.md"
        if not path.exists():
            path.write_text("# Levi's answers and decisions\n\nIn his words. A later entry overrides an earlier one.\n", encoding="utf-8")
        with path.open("a", encoding="utf-8") as out:
            label = " — approves the %s" % approves if approves else ""
            out.write("\n## %s%s (%s)\n\n%s\n" % (about, label, utc_now(), words.strip()))
        if approves:
            append_update(ticket, "Levi approved the %s." % approves)
        write_ticket(ticket)
    return path


def approvable_files(ticket, what):
    """The files Levi is approving. He approves only what the line has already checked."""
    folder = ticket_folder(ticket["id"])
    if what == "idea":
        if ticket["stage"] != "idea" or not (folder / "brief.md").is_file():
            raise LineError("refused: Levi approves the idea in idea, once `brief` has saved brief.md.")
        return {"brief.md": file_hash(folder / "brief.md")}
    if ticket["stage"] != "script":
        raise LineError("refused: Levi approves the script in script. This ticket is in %s." % ticket["stage"])
    files = script_files(ticket)
    if not gate_is_current(ticket, "script", files):
        raise LineError("refused: the script gate has not passed on the chapters as they are now. Run `gate %s` first." % ticket["id"])
    require_review_after_gate(ticket)
    return files


def require_review_after_gate(ticket):
    path = ticket_folder(ticket["id"]) / "script-review.md"
    require_first_line(path, "SCRIPT-REVIEW: ACCEPT", "The script reviewer accepts before Levi sees the script.")
    if path.stat().st_mtime < ticket["gates"]["script"]["at_epoch"]:
        raise LineError("refused: script-review.md is older than the last script gate. The reviewer reviews the chapters as they are now.")


# ---- Moves --------------------------------------------------------------------


def check_move(ticket, stage):
    """Raise unless the line allows this ticket to move to `stage` now."""
    current = ticket["stage"]
    if stage == current:
        raise LineError("refused: the ticket is already in %s." % stage)
    if current == "done":
        raise LineError("refused: a done ticket does not move.")
    here, there = STAGES.index(current), STAGES.index(stage)
    if there < here:
        return  # back to an earlier station is always allowed; coming forward again meets every check again
    if there > here + 1:
        raise LineError("refused: the line goes one station at a time. From %s the next stage is %s." % (current, STAGES[here + 1]))
    folder = ticket_folder(ticket["id"])
    if current == "idea":
        if not (folder / "brief.md").is_file():
            raise LineError("refused: there is no brief. Save it with `brief %s -`, show it to Levi, and save his yes." % ticket["id"])
        if not approval_is_current(ticket, "idea", {"brief.md": file_hash(folder / "brief.md")}):
            raise LineError("refused: Levi has not approved this brief. Show him brief.md, then save his yes with `levi %s --approves idea`." % ticket["id"])
    elif current == "research":
        if not gate_is_current(ticket, "facts", facts_files(ticket)):
            raise LineError("refused: the facts gate has not passed on the ledger and tree as they are now. Run `gate %s`." % ticket["id"])
    elif current == "script":
        if not gate_is_current(ticket, "script", script_files(ticket)):
            raise LineError("refused: the script gate has not passed on the chapters as they are now. Run `gate %s`." % ticket["id"])
        require_review_after_gate(ticket)
        if not approval_is_current(ticket, "script", script_files(ticket)):
            raise LineError("refused: Levi has not approved the script as it is now. Ask him, then save his yes with `levi %s --approves script`." % ticket["id"])
    elif current == "draw":
        require_all_accepted(ticket)
    elif current == "voice":
        require_levis_voice(ticket)
        require_all_accepted(ticket)
    elif current == "sound":
        missing = [c for c in chapters(ticket) if first_line(folder / ("sound-%s.md" % c)) != "SOUND: READY"]
        if missing:
            raise LineError("refused: these chapters have no sound-<chapter>.md starting `SOUND: READY`: %s" % ", ".join(missing))
    elif current == "package":
        if not gate_is_current(ticket, "package", package_files(ticket)):
            raise LineError("refused: the package gate has not passed on the package as it is now. Run `gate %s`." % ticket["id"])


def update_ticket(ticket_id, note, stage=None, state=None, video=None, title=None, next_round=False, more_rounds=False):
    note = one_line(note, "note")
    if stage == "done" and state:
        raise LineError("a done ticket cannot also be %s" % state)
    with ticket_lock(ticket_id):
        ticket = read_ticket(ticket_id)
        if title is not None:
            ticket["title"] = one_line(title, "title")
        if video is not None:
            ticket["video"] = str(Path(video).expanduser().resolve())
        if more_rounds:
            ticket["round_limit"] += ROUND_LIMIT
        if stage:
            check_move(ticket, stage)
            ticket["stage"] = stage
            if stage in ROUND_STAGES:
                ticket["stage_rounds"] = 0
                start_round(ticket)
        if next_round:
            require_rejected_this_round(ticket)
            start_round(ticket)
        ticket["state"] = "done" if ticket["stage"] == "done" else (state or "working")
        append_update(ticket, note)
        write_ticket(ticket)
    return ticket


def require_rejected_this_round(ticket):
    if ticket["stage"] not in ROUND_STAGES:
        raise LineError("refused: rounds are for draw and voice. This ticket is in %s." % ticket["stage"])
    this_round = ticket["rounds"]
    if first_line(ticket_folder(ticket["id"]) / ("round-%d" % this_round) / "gate.md") != "GATE: PASS":
        raise LineError("refused: the next round starts after an art director's reject, and this round's gate has not passed.")
    round_dir = ticket_folder(ticket["id"]) / ("round-%d" % this_round)
    rejected = [c for c, j in ticket.get("judged", {}).items() if j["round"] == this_round and first_line(round_dir / ("art-%s.md" % c)) == "ART: REJECT"]
    if not rejected:
        raise LineError("refused: no chapter was rejected in round %d. If every chapter is accepted, move the ticket on." % this_round)


# ---- Gates --------------------------------------------------------------------


def write_report(path, passed, summary, problems, extra=()):
    lines = ["GATE: %s" % ("PASS" if passed else "FAIL"), "", "## Summary"] + ["- %s" % s for s in summary]
    lines += ["", "## Problems", ""] + (["- %s" % p for p in problems] or ["None."])
    lines += list(extra) + [""]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


def record_gate(ticket, name, passed, files):
    ticket.setdefault("gates", {})[name] = {"passed": passed, "files": files, "at": utc_now(), "at_epoch": datetime.now().timestamp()}


def gate(ticket_id, max_age_days=MAX_FACT_AGE_DAYS, timeout=RENDER_TIMEOUT_SECONDS):
    """Run the gate for the ticket's stage. Returns (passed, problems, ticket)."""
    ticket = read_ticket(ticket_id)
    name = GATE_OF_STAGE.get(ticket["stage"])
    if not name:
        raise LineError("refused: %s has no gate. Gates run in research, script, draw, voice and package." % ticket["stage"])
    if name in ("draw", "voice"):
        return picture_gate(ticket_id, timeout)
    with ticket_lock(ticket_id):
        ticket = read_ticket(ticket_id)
        folder = ticket_folder(ticket_id)
        if name == "facts":
            files, problems = facts_files(ticket), check_facts(ticket_id, max_age_days)
            summary = ["%d facts in the ledger" % len(ledger(ticket_id)["facts"]), "Freshness limit: %d days, unless marked historical" % max_age_days]
            if not problems:
                changed = merge_into_channel_trees(ticket_id)
                summary.append("Channel trees updated in %s: %s" % (trees_dir(), "; ".join(changed) or "no status changed"))
        elif name == "script":
            if not gate_is_current(ticket, "facts", facts_files(ticket)):
                raise LineError("refused: the ledger or tree changed after the facts gate passed. Move back to research and run the facts gate again.")
            files = script_files(ticket)
            problems, used = check_script(ticket)
            summary = ["%d chapters, %d fact ids cited" % (len(chapters(ticket)), len(used))]
        else:
            files = package_files(ticket)
            problems = check_package(ticket)
            summary = ["Description and thumbnail in %s" % (video_folder(ticket) / "package")]
        passed = not problems
        summary.insert(0, "%s gate %s with %d problem%s" % (name, "passed" if passed else "failed", len(problems), "" if len(problems) == 1 else "s"))
        write_report(folder / ("gate-%s.md" % name), passed, summary, problems)
        record_gate(ticket, name, passed, files)
        append_update(ticket, "%s gate %s: see gate-%s.md." % (name.capitalize(), "passed" if passed else "failed", name))
        write_ticket(ticket)
    return passed, problems, ticket


def check_package(ticket):
    folder = video_folder(ticket) / "package"
    problems = []
    if not approval_is_current(ticket, "script", script_files(ticket)):
        problems.append("the chapter scripts or the ledger changed after Levi approved the script")
    try:
        description = (folder / "description.txt").read_text(encoding="utf-8")
    except OSError:
        return problems + ["there is no description: %s" % (folder / "description.txt")]
    facts = facts_by_id(ticket["id"])
    _, used = check_script(ticket)
    for fid in sorted(used):
        source = facts.get(fid, {}).get("source")
        if source and source not in description:
            problems.append("%s is used in the script, but its source is not in the description: %s" % (fid, source))
    lines = [l.strip() for l in description.splitlines()]
    if not any(l.lower().startswith("disclosure:") for l in lines):
        problems.append("the description has no `Disclosure:` line (what Levi owns, and any payment from a company covered)")
    if not NOT_ADVICE.search(description):
        problems.append("the description does not say it is not financial advice")
    hit = ADVICE.search(description)
    if hit:
        problems.append('the description gives advice ("%s")' % hit.group(0))
    stamps = [l for l in lines if TIMESTAMP_LINE.match(l + " ")]
    if len(stamps) < 3 or not re.match(r"^\(?(0?0:)?0?0:00", stamps[0]):
        problems.append("the description needs chapter timestamps: three or more lines, the first at 0:00")
    size = png_size(folder / "thumbnail.png")
    if size != (1280, 720):
        problems.append("thumbnail.png must be a 1280x720 PNG; %s" % ("it is missing or not a PNG" if size is None else "it is %dx%d" % size))
    return problems


def png_size(path):
    try:
        head = path.read_bytes()[:24]
    except OSError:
        return None
    if head[:8] != b"\x89PNG\r\n\x1a\n" or head[12:16] != b"IHDR":
        return None
    return int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big")


def render(args, timeout):
    """Run the engine's renderer. Returns (passed, output)."""
    script = engine_root() / "scripts" / "render.mjs"
    try:
        done = subprocess.run(["node", str(script)] + args, cwd=str(engine_root()), capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return False, "did not finish in %d seconds" % timeout
    except FileNotFoundError:
        return False, "node is not installed"
    output = (done.stdout + done.stderr).strip()
    # The purity check exits 0 even when the page threw; a film that throws is broken.
    return done.returncode == 0 and "page errors" not in output, output


def check_chapter_picture(film, sheet, timeout):
    passed, verify_out = render([str(film), "--verify"], timeout)
    if not passed:
        return ["purity check failed: %s" % (verify_out.splitlines()[-1] if verify_out else "no output")], verify_out
    made, sheet_out = render([str(film), str(sheet), "--sheet", "1"], timeout)
    if not made or not sheet.is_file():
        return ["contact sheet was not made: %s" % (sheet_out.splitlines()[-1] if sheet_out else "no output")], verify_out + "\n" + sheet_out
    return [], verify_out + "\n" + sheet_out


def picture_gate(ticket_id, timeout):
    """Draw and voice: purity check and contact sheet for every chapter that changed since the art director judged it."""
    with ticket_lock(ticket_id):
        ticket = read_ticket(ticket_id)
        if ticket["stage"] == "voice":
            require_levis_voice(ticket)
        this_round = ticket["rounds"]
        round_dir = ticket_folder(ticket_id) / ("round-%d" % this_round)
        if (round_dir / "gate.md").is_file():
            raise LineError("refused: round %d's gate already ran. After an art director's reject, start the next round with `update %s --next-round`." % (this_round, ticket_id))
        if not (engine_root() / "scripts" / "render.mjs").is_file():
            raise LineError("refused: the engine's renderer is not there: %s. Set VIDEO_ENGINE to the engine folder." % (engine_root() / "scripts" / "render.mjs"))
        to_judge = {c: chapter_fingerprint(ticket, c) for c in chapters(ticket) if art_state(ticket, c) != "accepted"}
        films = {c: video_folder(ticket) / c / "film.html" for c in to_judge}

    # Rendering takes minutes, so the lock is not held; progress notes still land.
    problems, logs = [], []

    def one(chapter):
        if not films[chapter].is_file():
            return chapter, ["has no film.html"], ""
        found, out = check_chapter_picture(films[chapter], round_dir / ("%s-sheet.jpg" % chapter), timeout)
        return chapter, found, out

    with ThreadPoolExecutor(max_workers=RENDER_WORKERS) as pool:
        for chapter, found, out in pool.map(one, sorted(to_judge)):
            problems += ["%s: %s" % (chapter, p) for p in found]
            logs.append("== %s\n%s" % (chapter, out))

    with ticket_lock(ticket_id):
        ticket = read_ticket(ticket_id)
        if ticket["stage"] not in ROUND_STAGES or ticket["rounds"] != this_round:
            raise LineError("the ticket moved while the gate ran. Its result was not recorded.")
        changed = [c for c in to_judge if chapter_fingerprint(ticket, c) != to_judge[c]]
        problems += ["%s changed while the gate ran; run the gate again next round" % c for c in changed]
        passed = not problems
        (round_dir / "gate.log").write_text("\n".join(logs) + "\n", encoding="utf-8")
        summary = [
            "Round %d (%d of %d in %s): %d chapter%s checked" % (this_round, ticket["stage_rounds"], ticket["round_limit"], ticket["stage"], len(to_judge), "" if len(to_judge) == 1 else "s"),
            "Contact sheets: <chapter>-sheet.jpg beside this file; full output in gate.log",
        ]
        extra = ["", "## For the art director", ""] + (["- %s" % c for c in sorted(to_judge)] if passed and to_judge else ["None."])
        write_report(round_dir / "gate.md", passed, summary, problems, extra)
        ticket["state"] = "working"
        if passed:
            for chapter, fingerprint in to_judge.items():
                ticket["judged"][chapter] = {"round": this_round, "fingerprint": fingerprint}
            note = "Gate passed in round %d. The art director judges: %s." % (this_round, ", ".join(sorted(to_judge)) or "nothing moved")
        else:
            note = "Gate failed in round %d: see round-%d/gate.md. Back to the compositors." % (this_round, this_round)
            try:
                start_round(ticket)
            except LineError:
                ticket["state"] = "stopped"
                note = "Gate failed in round %d, the last round this stage has. The line stopped." % this_round
        append_update(ticket, note)
        write_ticket(ticket)
    return passed, problems, ticket


# ---- Status -------------------------------------------------------------------


def documents(folder):
    top = sorted(p for p in folder.iterdir() if p.is_file() and p.suffix == ".md")
    rounds = sorted((d for d in folder.glob("round-*") if d.is_dir() and d.name[6:].isdigit()), key=lambda d: int(d.name[6:]))
    for subfolder in rounds:
        top += sorted(p for p in subfolder.iterdir() if p.suffix == ".md")
    return top


def status_text(ticket_id):
    ticket, folder = read_ticket(ticket_id), ticket_folder(ticket_id)
    lines = [
        "%s: %s" % (ticket["id"], ticket["title"]),
        "stage: %s | state: %s | round: %s" % (
            ticket["stage"], ticket["state"],
            "%d (%d of %d in this stage)" % (ticket["rounds"], ticket["stage_rounds"], ticket["round_limit"]) if ticket["stage"] in ROUND_STAGES else ticket["rounds"],
        ),
        "folder: %s" % folder,
        "video: %s" % (ticket.get("video") or "not set"),
        "channel trees: %s" % trees_dir(),
        "approved: %s" % (", ".join("%s (%s)" % (k, v["at"]) for k, v in ticket.get("approved", {}).items()) or "nothing yet"),
        "gates: %s" % (", ".join("%s %s" % (k, "passed" if v["passed"] else "failed") for k, v in ticket.get("gates", {}).items()) or "none run"),
    ]
    if ticket.get("video") and Path(ticket["video"]).is_dir() and ticket["stage"] in ("draw", "voice", "sound", "package", "done"):
        try:
            lines.append("chapters: %s" % ", ".join("%s %s" % (c, art_state(ticket, c)) for c in chapters(ticket)))
        except LineError as err:
            lines.append("chapters: %s" % err)
    lines.append("last update: %s" % ticket["updates"][-1]["note"])
    for path in documents(folder):
        verdict = first_line(path)
        name = str(path.relative_to(folder))
        lines += ["", "%s: %s" % (name, verdict) if VERDICT_LINE.match(verdict or "") else name]
        lines += ["  %s" % b for b in section_of(path.read_text(encoding="utf-8", errors="replace"), "summary")[:6]]
    return "\n".join(lines)


def list_text():
    rows = []
    for folder in sorted(tickets_dir().iterdir()) if tickets_dir().is_dir() else []:
        try:
            t = read_ticket(folder.name)
            rows.append("%s\t%s\t%s\t%s" % (t["id"], t["stage"], t["state"], t["title"]))
        except (LineError, KeyError):
            rows.append("%s\tunreadable" % folder.name)
    return "\n".join(rows)


# ---- Command line ---------------------------------------------------------------


def stdin_or(value):
    """`-` means the text is on stdin, so a long paste needs no shell quoting."""
    return sys.stdin.read() if value == "-" else value


def build_parser():
    parser = argparse.ArgumentParser(description="Video factory tickets and gates.")
    commands = parser.add_subparsers(dest="command", required=True)

    new = commands.add_parser("new", help="open a ticket")
    new.add_argument("--title", required=True, help="a few words that name the video")
    new.add_argument("--request", required=True, help="Levi's words, or - to read them from stdin")

    brief = commands.add_parser("brief", help="save the one-page idea")
    brief.add_argument("id")
    brief.add_argument("text", help="the brief, or - to read it from stdin")

    levi = commands.add_parser("levi", help="save Levi's words; --approves records his yes")
    levi.add_argument("id")
    levi.add_argument("--about", required=True, help="what he was answering, in a few words")
    levi.add_argument("--approves", choices=("idea", "script"), help="he approved the brief, or the script, as it is now")
    levi.add_argument("words", help="his words, or - to read them from stdin")

    update = commands.add_parser("update", help="write an update, or move the ticket")
    update.add_argument("id")
    update.add_argument("--note", required=True, help="what just happened and what happens next")
    update.add_argument("--stage", choices=STAGES)
    update.add_argument("--state", choices=SETTABLE_STATES)
    update.add_argument("--video", help="the video folder in the engine")
    update.add_argument("--title", help="rename the ticket")
    update.add_argument("--next-round", action="store_true", help="draw or voice: start the next round after an art reject")
    update.add_argument("--more-rounds", action="store_true", help="Levi said to keep going past the round limit")

    gate_ = commands.add_parser("gate", help="run the gate of the ticket's stage")
    gate_.add_argument("id")
    gate_.add_argument("--max-age-days", type=int, default=MAX_FACT_AGE_DAYS, help="facts gate: the freshness limit")
    gate_.add_argument("--timeout", type=int, default=RENDER_TIMEOUT_SECONDS, help="draw and voice: seconds per render")

    status = commands.add_parser("status", help="stage, approvals, gates, chapters, and every file's verdict and summary")
    status.add_argument("id")
    commands.add_parser("list", help="every ticket")
    return parser


def run(args):
    if args.command == "new":
        ticket = create_ticket(args.title, stdin_or(args.request))
        folder = ticket_folder(ticket["id"])
        print("Ticket: %s" % ticket["id"])
        print("Folder: %s" % folder)
        print("First line of every brief: Ticket folder: %s/" % folder)
    elif args.command == "brief":
        print("Saved: %s" % save_brief(args.id, stdin_or(args.text)))
    elif args.command == "levi":
        print("Saved: %s" % record_levi(args.id, args.about, stdin_or(args.words), args.approves))
    elif args.command == "update":
        t = update_ticket(args.id, args.note, args.stage, args.state, args.video, args.title, args.next_round, args.more_rounds)
        print("%s: %s, %s, round %d" % (t["id"], t["stage"], t["state"], t["rounds"]))
    elif args.command == "gate":
        passed, problems, t = gate(args.id, args.max_age_days, args.timeout)
        print("GATE: %s" % ("PASS" if passed else "FAIL"))
        for problem in problems:
            print("  - %s" % problem)
        print("%s: %s, %s, round %d" % (t["id"], t["stage"], t["state"], t["rounds"]))
    elif args.command == "status":
        print(status_text(args.id))
    elif args.command == "list":
        print(list_text())


def main():
    args = build_parser().parse_args()
    try:
        run(args)
    except LineError as err:
        sys.exit("error: %s" % err)


if __name__ == "__main__":
    main()
