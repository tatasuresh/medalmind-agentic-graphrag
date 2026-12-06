"""Answer a question file with the Agentic GraphRAG pipeline and write round two answer lines.

  python run_questions.py questions_public.jsonl answers_public.jsonl [--workers 4]

Each output line: qid, status, answer, explanation, citations, input_tokens, output_tokens, latency_ms, trace.
Output keeps the question file's order and is rewritten from scratch on every run, so it is reproducible.
"""
import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pipelines import agentic  # noqa: E402
from tools.graph_tools import Toolbox  # noqa: E402

KEYS = ("qid", "status", "answer", "explanation", "citations", "input_tokens", "output_tokens", "latency_ms", "trace")


def load_questions(path):
    qs = []
    for line in open(path, encoding="utf-8"):
        if line.strip():
            d = json.loads(line)
            qs.append({"qid": d.get("qid") or d.get("id") or d.get("question_id"),
                       "question": d.get("question") or d.get("q") or d.get("text")})
    return qs


def answer(q, tb):
    for attempt in range(2):  # one retry on an infrastructure error (timeouts, rate limits)
        t0 = time.perf_counter()
        try:
            res = agentic.run(q["question"], tb, qid=q["qid"])
            return {k: res[k] for k in KEYS if k in res} | {"qid": q["qid"]}
        except Exception as e:
            err = f"{type(e).__name__}: {e}"[:300]
            if attempt == 1:
                return {"qid": q["qid"], "status": "partial", "answer": None,
                        "explanation": f"The system failed on this question ({err}); no answer was produced.",
                        "citations": [], "input_tokens": 0, "output_tokens": 0,
                        "latency_ms": round((time.perf_counter() - t0) * 1000), "trace": [], "error": err}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("questions")
    ap.add_argument("answers")
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    qs = load_questions(a.questions)
    tb = Toolbox()
    t0 = time.time()
    with ThreadPoolExecutor(a.workers) as ex:
        rows = list(ex.map(lambda q: answer(q, tb), qs))
    with open(a.answers, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps({k: r.get(k) for k in KEYS} | ({"error": r["error"]} if "error" in r else {}),
                               ensure_ascii=False) + "\n")
    by = {}
    for r in rows:
        by[r["status"]] = by.get(r["status"], 0) + 1
    print(f"{len(rows)} answers -> {a.answers} in {time.time() - t0:.0f}s; statuses {by}")


if __name__ == "__main__":
    main()
