"""Builds metrics.json from the two answer files (submission item 3).
Usage: python3 metrics.py answers_public.jsonl answers_hidden.jsonl [public_accuracy_pct] [accuracy_method]
Cost uses PRICE_IN / PRICE_OUT env vars, USD per million tokens."""
import json, os, sys, statistics

PIN, POUT = float(os.environ.get("PRICE_IN", "0.15")), float(os.environ.get("PRICE_OUT", "0.60"))

def pct(xs, p):
    xs = sorted(xs); k = (len(xs) - 1) * p / 100
    lo, hi = int(k), min(int(k) + 1, len(xs) - 1)
    return round(xs[lo] + (xs[hi] - xs[lo]) * (k - lo))

def summarise(path, accuracy=None, method=None):
    rows = [json.loads(l) for l in open(path, encoding="utf-8") if l.strip()]
    n = len(rows)
    tin = sum(r["input_tokens"] for r in rows); tout = sum(r["output_tokens"] for r in rows)
    lat = [r["latency_ms"] for r in rows]
    llm = [sum(s.get("llm_calls", 0) for s in r["trace"]) for r in rows]
    tg = [sum(len(s.get("tg_calls", [])) for s in r["trace"]) for r in rows]
    out = {"questions": n, "accuracy_pct": accuracy}
    if method: out["accuracy_method"] = method
    out.update({
        "status_counts": {k: sum(r["status"] == k for r in rows) for k in ("answered", "partial", "not_in_corpus")},
        "not_in_corpus_answers": sum(r["status"] == "not_in_corpus" for r in rows),
        "system_errors": sum(1 for r in rows if r.get("error")),
        "input_tokens_total": tin, "output_tokens_total": tout,
        "tokens_per_question_avg": round((tin + tout) / n),
        "latency_ms_avg": round(statistics.mean(lat)), "latency_ms_p50": pct(lat, 50), "latency_ms_p95": pct(lat, 95),
        "llm_calls_per_question_avg": round(statistics.mean(llm), 2),
        "tigergraph_queries_per_question_avg": round(statistics.mean(tg), 2),
        "trace_steps_per_question_avg": round(statistics.mean(len(r["trace"]) for r in rows), 2),
        "answers_with_tigergraph_step": sum(t > 0 for t in tg),
        "answers_with_citations": sum(1 for r in rows if r["citations"]),
        "total_run_time_s": round(sum(lat) / 1000),
        "cost_usd_total": round(tin / 1e6 * PIN + tout / 1e6 * POUT, 4)})
    return out

if __name__ == "__main__":
    pub, hid = sys.argv[1], sys.argv[2]
    acc = float(sys.argv[3]) if len(sys.argv) > 3 else None
    method = sys.argv[4] if len(sys.argv) > 4 else ("LLM judge (eval/judge.py) against the public reference answers" if acc is not None else None)
    json.dump({"public": summarise(pub, acc, method), "hidden": summarise(hid, None)},
              open("metrics.json", "w", encoding="utf-8"), indent=2)
    print(open("metrics.json").read())
