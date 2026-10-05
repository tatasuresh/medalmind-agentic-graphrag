"""Live-event helpers shared by the pipelines.

Pipelines accept an optional `emit(event: dict)` callback. When given, they report each step as it begins and ends
so a UI can stream progress. Passing nothing (as the benchmark does) changes no behavior.
"""
import json


def safe(emit):
    """Wrap a callback so a failing consumer can never break a pipeline run."""
    if not emit:
        return lambda e: None

    def _emit(e):
        try:
            emit(e)
        except Exception:
            pass
    return _emit


def fmt_call(name: str, args: dict, limit: int = 170) -> str:
    inner = ", ".join(f"{k}={json.dumps(v, ensure_ascii=False)}" for k, v in (args or {}).items())
    s = f"{name}({inner})"
    return s if len(s) <= limit else s[: limit - 2] + "…)"


def _short(s, n=70):
    s = str(s)
    return s if len(s) <= n else s[: n - 1] + "…"


def preview(name: str, out) -> str:
    """One-line, plain-text summary of a tool result for the UI."""
    try:
        if isinstance(out, dict) and "error" in out:
            return _short(out["error"], 110)
        if name == "find_events" and isinstance(out, dict):
            n = out.get("count", 0)
            evs = out.get("events") or []
            if not evs:
                return f"count: {n}"
            first = evs[0]
            label = first["title"].split("–")[-1].strip()
            s = f"{n} event{'s' if n != 1 else ''}"
            if first.get("medals"):
                gold = next((m.split(": ", 1)[1] for m in first["medals"] if m.startswith("gold")), None)
                s += f" · {_short(label, 44)}" + (f" · gold: {_short(gold, 40)}" if gold else "")
            elif first.get("competitors") is not None and first["competitors"] >= 0:
                s += f" · first: {_short(label, 44)} ({first['competitors']} competitors)"
            return s
        if name == "get_event" and isinstance(out, dict):
            gold = next((m["athlete"] for m in out.get("medals", []) if m["medal"] == "gold"), None)
            return f"{_short(out.get('event', ''), 50)}" + (f" · gold: {_short(gold, 40)}" if gold else "")
        if name == "previous_games":
            return "→ " + (", ".join(out) if out else "none")
        if name == "link_entity":
            return "matched: " + ", ".join(f"{c['label'].split('–')[-1].strip()[:36]}" for c in out[:2])
        if name == "vector_search":
            return f"{len(out)} chunks · top: {_short(out[0]['title'], 60)}" if out else "no chunks"
        if name == "get_chunks":
            return f"{len(str(out))} characters read"
        if name == "check_evidence" and isinstance(out, dict):
            return ("sufficient" if out.get("sufficient") else f"insufficient: {_short(out.get('missing', ''), 60)}")
        if name == "finish":
            return "answer submitted"
    except Exception:
        pass
    return _short(json.dumps(out, ensure_ascii=False), 110)
