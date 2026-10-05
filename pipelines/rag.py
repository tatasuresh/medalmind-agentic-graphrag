"""Pipeline 1: vanilla RAG. Embed question -> top-k chunks -> one LLM call."""
import time

from llm import chat, metering
from pipelines.common import ANSWER_RULES, Timer, count_tokens, extract_answer
from pipelines.events import safe

K = 6


def run(question: str, tb, emit=None) -> dict:
    emit = safe(emit)
    with metering() as m, Timer() as t:
        emit({"type": "begin", "n": 1, "agent": "Retriever", "tool": f"vector_search(k={K})"})
        t1 = time.time()
        hits = tb.vector_search(question, k=K)
        emit({"type": "step", "n": 1, "agent": "Retriever", "tool": f"vector_search(k={K})",
              "res": f"{len(hits)} chunks · top: {hits[0]['title'][:60]}" if hits else "no chunks",
              "sec": round(time.time() - t1, 2), "tok": m.total_tokens})
        context = "\n\n".join(f"[{h['doc_id']}] {h['title']}\n{h['text']}" for h in hits)
        emit({"type": "begin", "n": 2, "agent": "Generator", "tool": "llm.answer(context)"})
        t2 = time.time()
        r = chat([{"role": "system", "content": ANSWER_RULES},
                  {"role": "user", "content": f"Evidence:\n{context}\n\nQuestion: {question}"}])
        text = r.choices[0].message.content
        emit({"type": "step", "n": 2, "agent": "Generator", "tool": "llm.answer(context)", "res": f"1 LLM call · {m.total_tokens:,} tokens",
              "sec": round(time.time() - t2, 2), "tok": m.total_tokens, "fin": True})
    return {
        "pipeline": "rag", "answer": extract_answer(text), "raw_answer": text,
        "citations": sorted({h["doc_id"] for h in hits}), "num_chunks": len(hits),
        "context_tokens": count_tokens(context), **m.as_dict(), "seconds": round(t.seconds, 2),
        "trace": [{"step": 1, "agent": "Retriever", "tool": "vector_search", "args": {"k": K},
                   "result_summary": [h["title"] for h in hits]}],
    }
