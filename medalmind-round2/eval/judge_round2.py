"""Public accuracy for round two: LLM judge against the reference answers in the public question file.

  python -m eval.judge_round2 questions_public.jsonl answers_public.jsonl
Prints accuracy and writes answers_public.judged.jsonl. Pass the printed number to metrics.py
(./run.sh does this when PUBLIC_ACCURACY is set). Judge tokens are NOT counted in the answer metrics.
Reference fields are read flexibly (answer / gold_answer / expected_answer; status / expected_status).
"""
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from llm import chat  # noqa: E402

PROMPT = """You grade a question-answering system.
Question: {q}
Reference answer: {gold}
Reference status (answered / partial / not_in_corpus, if given): {gold_status}
System status: {status}
System answer: {pred}
System explanation: {expl}

Reply JSON: {{"correct": true|false}}. Be strict about numbers and names (minor spelling, diacritics and formatting are fine).
If the reference says the answer is not in the corpus, only a not_in_corpus status is correct.
If the reference gives a definite answer, a hedged, empty or not_in_corpus answer is incorrect."""


def first(d, *keys):
    for k in keys:
        if d.get(k) not in (None, ""):
            return d[k]
    return None


def main(qpath, apath):
    gold = {}
    for line in open(qpath, encoding="utf-8"):
        if line.strip():
            g = json.loads(line)
            gold[first(g, "qid", "id", "question_id")] = g
    recs = [json.loads(l) for l in open(apath, encoding="utf-8") if l.strip()]

    def grade(r):
        g = gold.get(r["qid"], {})
        ref = first(g, "answer", "gold_answer", "expected_answer", "answers")
        if ref is None:
            r["correct"] = None
            return r
        try:
            out = chat([{"role": "user", "content": PROMPT.format(
                q=first(g, "question", "q", "text"), gold=ref, gold_status=first(g, "status", "expected_status") or "not given",
                status=r["status"], pred=r.get("answer") or "(none)", expl=r.get("explanation") or "")}],
                response_format={"type": "json_object"}, max_tokens=20)
            r["correct"] = bool(json.loads(out.choices[0].message.content).get("correct"))
        except Exception:
            r["correct"] = False
        return r

    with ThreadPoolExecutor(8) as ex:
        recs = list(ex.map(grade, recs))
    graded = [r for r in recs if r["correct"] is not None]
    acc = round(100 * sum(r["correct"] for r in graded) / max(1, len(graded)), 1)
    out = Path(apath).with_suffix(".judged.jsonl")
    with open(out, "w", encoding="utf-8") as f:
        for r in recs:
            f.write(json.dumps({k: r[k] for k in ("qid", "status", "answer", "correct")}, ensure_ascii=False) + "\n")
    print(f"graded {len(graded)} of {len(recs)}; accuracy {acc}% -> {out}")
    print(acc)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
