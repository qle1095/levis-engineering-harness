"""Explicitly linked Codex sub-agent rollouts and their Standard API cost estimates."""

import json
import os
from pathlib import Path
from uuid import UUID

import tickets

COUNTERS = (
    "input_tokens", "cached_input_tokens", "cache_write_input_tokens", "output_tokens",
    "reasoning_output_tokens",
)


def rollouts():
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    yield from (home / "sessions").glob("*/*/*/rollout-*.jsonl")
    yield from (home / "archived_sessions").glob("rollout-*.jsonl")


def rollout_thread(path):
    # The filename ends in the thread UUID. Metadata confirms the identity and origin.
    return path.stem[-36:]


def spawn_metadata(entry, thread_id):
    payload = entry.get("payload", {})
    if entry.get("type") != "session_meta" or payload.get("id") != thread_id:
        return None
    source = payload.get("source")
    subagent = source.get("subagent") if isinstance(source, dict) else None
    spawn = subagent.get("thread_spawn") if isinstance(subagent, dict) else None
    return spawn if isinstance(spawn, dict) and spawn.get("parent_thread_id") else None


def link_agent(ticket_id, thread_id):
    tickets.read_ticket(ticket_id)
    try:
        thread_id = str(UUID(thread_id))
    except ValueError:
        raise tickets.FactoryError("Codex thread ID must be a UUID") from None
    for path in rollouts():
        if rollout_thread(path) == thread_id:
            with path.open(encoding="utf-8") as lines:
                try:
                    spawn = spawn_metadata(json.loads(lines.readline()), thread_id)
                except ValueError:
                    continue
            if spawn:
                tickets.link_codex_agent(ticket_id, thread_id)
                return
    raise tickets.FactoryError("no Codex sub-agent rollout found for thread %s" % thread_id)


def request_cost(counts, price):
    input_count, cached, written, output, _ = counts
    rates = price["long"] if input_count > price["long_input_threshold"] else price["standard"]
    # Rollouts report a write count without the retention tier needed to price it.
    if written:
        return None
    return ((input_count - cached) * rates["input"] + cached * rates["cache_read"]
            + output * rates["output"]) / 1e6


def read_agent(path, thread_id, prices):
    model = None
    previous = (0,) * len(COUNTERS)
    totals = previous
    models, unpriced = set(), set()
    cost = 0.0
    has_usage = False
    with path.open(encoding="utf-8") as lines:
        try:
            meta = json.loads(lines.readline())
        except ValueError:
            return None
        spawn = spawn_metadata(meta, thread_id)
        if not spawn:
            return None
        started = ended = meta.get("timestamp")
        for line in lines:
            try:
                entry = json.loads(line)
            except ValueError:
                continue  # a running rollout can end with a partial line
            ended = entry.get("timestamp") or ended
            payload = entry.get("payload", {})
            if entry.get("type") == "turn_context":
                model = payload.get("model")
                if model:
                    models.add(model)
            if entry.get("type") != "event_msg" or payload.get("type") != "token_count":
                continue
            cumulative = (payload.get("info") or {}).get("total_token_usage")
            if not cumulative:
                continue
            current = tuple(cumulative.get(counter, 0) for counter in COUNTERS)
            if has_usage and current == previous:
                continue
            has_usage = True
            request = tuple(now - old for now, old in zip(current, previous))
            # A reset starts a fresh sequence of cumulative totals.
            if any(count < 0 for count in request):
                request = current
            previous = current
            totals = tuple(total + count for total, count in zip(totals, request))
            price = prices.get(model)
            estimate = request_cost(request, price) if price else None
            if estimate is None:
                unpriced.add(model or "unknown")
            else:
                cost += estimate

    input_count, cached, written, output, reasoning = totals
    return {
        "label": spawn.get("agent_path") or spawn.get("agent_nickname") or thread_id,
        "provider": "codex",
        "model": model,
        "models": sorted(models),
        "tokens": {
            "input": input_count - cached - written,
            "output": output,
            "cache_read": cached,
            "cache_write_5m": 0,
            "cache_write_1h": 0,
            "cache_write": written,
        },
        "tokens_recorded": has_usage,
        "reasoning_output_tokens": reasoning,
        "cost_usd": round(cost, 4) if has_usage and not unpriced else None,
        "unpriced": sorted(unpriced),
        "started": started,
        "ended": ended,
    }
