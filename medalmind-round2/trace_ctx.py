"""Round two step trace and TigerGraph query log.

One Trace per question. The agent opens a step for every orchestrator turn and every tool call.
tg.py and llm.py report into whichever step is open on the current thread, so:
  - every TigerGraph REST/GSQL call lands in its step (tigergraph=True, query, rows, ms) and is also
    appended, with the same UTC timestamp, qid and step number, to logs/tg_query_log.jsonl;
  - every LLM or embedding call adds its tokens to its step.
Question-level input/output tokens are the sums over the steps, so the totals always add up.
"""
import json
import os
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone

LOG_PATH = os.environ.get("TG_QUERY_LOG", "logs/tg_query_log.jsonl")
_local = threading.local()
_log_lock = threading.Lock()


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class Trace:
    def __init__(self, qid):
        self.qid = qid
        self.steps = []
        self.t0 = time.perf_counter()
        self.cur = None

    @contextmanager
    def step(self, tool, params=None):
        s = {"step": len(self.steps) + 1, "tool": tool, "tigergraph": False, "query": None, "params": params,
             "rows": None, "input_tokens": 0, "output_tokens": 0, "llm_calls": 0, "ms": 0, "ts": _now()}
        self.steps.append(s)
        prev, self.cur = self.cur, s
        t = time.perf_counter()
        try:
            yield s
        finally:
            s["ms"] = round((time.perf_counter() - t) * 1000)
            self.cur = prev

    @property
    def input_tokens(self):
        return sum(s["input_tokens"] for s in self.steps)

    @property
    def output_tokens(self):
        return sum(s["output_tokens"] for s in self.steps)

    def latency_ms(self):
        return round((time.perf_counter() - self.t0) * 1000)


@contextmanager
def tracing(qid):
    tr = Trace(qid)
    prev = getattr(_local, "tr", None)
    _local.tr = tr
    try:
        yield tr
    finally:
        _local.tr = prev


def current():
    return getattr(_local, "tr", None)


def note_tg(query, rows, ms, ts):
    """Called by tg.py after every TigerGraph call made while answering a question."""
    tr = current()
    if tr is None:  # build-time loading: not part of any answer
        return
    s = tr.cur
    if s is None:  # a TigerGraph call outside any step still gets a step of its own
        with tr.step("tigergraph") as s:
            pass
    s["tigergraph"] = True
    s.setdefault("tg_calls", []).append({"query": query, "rows": rows, "ms": ms, "ts": ts})
    s["query"] = s["tg_calls"][0]["query"] if len(s["tg_calls"]) == 1 else f"{len(s['tg_calls'])} calls: " + " | ".join(c["query"] for c in s["tg_calls"][:5])
    s["rows"] = (s["rows"] or 0) + rows
    line = {"ts": ts, "qid": tr.qid, "step": s["step"], "tool": s["tool"], "query": query, "rows": rows, "ms": ms}
    with _log_lock:
        os.makedirs(os.path.dirname(LOG_PATH) or ".", exist_ok=True)
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(line, ensure_ascii=False) + "\n")


def note_llm(input_tokens, output_tokens):
    tr = current()
    if tr is None:
        return
    s = tr.cur
    if s is None:
        with tr.step("llm") as s:
            pass
    s["input_tokens"] += input_tokens
    s["output_tokens"] += output_tokens
    s["llm_calls"] += 1


def note_embed(tokens):
    """Embedding tokens count as input tokens (the query embedding is an LLM-provider call too)."""
    tr = current()
    if tr is None or tr.cur is None:
        return
    tr.cur["input_tokens"] += tokens
    tr.cur["embed_tokens"] = tr.cur.get("embed_tokens", 0) + tokens
