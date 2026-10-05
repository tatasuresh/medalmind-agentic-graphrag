"""Runs the three pipelines concurrently on one question and yields their live events as plain dicts.

Used by the HTTP API (streamed as NDJSON) and by demo/record.py (saved as replay cassettes).
"""
import queue
import threading
import time

from pipelines import agentic, graphrag, rag

PIPELINES = (("rag", rag), ("graphrag", graphrag), ("agentic", agentic))


def stream(question: str, tb, agent_deadline_s=None):
    q = queue.Queue()
    t0 = time.time()

    def work(name, mod):
        def emit(e):
            e = dict(e)
            e["p"], e["t"] = name, round(time.time() - t0, 2)
            q.put(e)
        try:
            kw = {"deadline_s": agent_deadline_s} if name == "agentic" else {}
            r = mod.run(question, tb, emit=emit, **kw)
            q.put({"p": name, "type": "answer", "t": round(time.time() - t0, 2), "answer": r["answer"], "tokens": r["total_tokens"],
                   "seconds": r["seconds"], "steps": r.get("tool_calls") or len(r["trace"]), "citations": len(r["citations"]),
                   "stop": r.get("stop_reason")})
        except Exception as ex:  # one failing pipeline must not take down the others
            q.put({"p": name, "type": "error", "t": round(time.time() - t0, 2), "message": f"{type(ex).__name__}: {str(ex)[:160]}"})
        finally:
            q.put({"p": name, "type": "_end"})

    for name, mod in PIPELINES:
        threading.Thread(target=work, args=(name, mod), daemon=True).start()
    yield {"type": "start", "t": 0, "question": question}
    ended = 0
    while ended < len(PIPELINES):
        e = q.get()
        if e["type"] == "_end":
            ended += 1
            continue
        yield e
    yield {"type": "done", "t": round(time.time() - t0, 2)}
