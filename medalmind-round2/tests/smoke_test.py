"""Offline smoke test: no TigerGraph, no OpenAI. Fakes both and runs two questions end to end,
then checks the round two answer contract (statuses, token sums, TigerGraph steps, query log).

  OPENAI_API_KEY=x TG_HOST=http://fake python tests/smoke_test.py
"""
import json
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace as NS

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
tmp = Path(tempfile.mkdtemp())
os.environ["TG_QUERY_LOG"] = str(tmp / "tg_query_log.jsonl")
os.environ.setdefault("OPENAI_API_KEY", "x")
os.environ.setdefault("TG_HOST", "http://fake")

import numpy as np  # noqa: E402

import llm  # noqa: E402
import tg  # noqa: E402
from tools import graph_tools  # noqa: E402

DOCS = {
    "la-s1": {"title": "Scoreboard: men's 100 m final", "source": "LA28 live timing", "source_type": "scoreboard capture", "published": "2028-07-20T10:00:00", "trust": 0.6, "is_source_record": 1},
    "la-s2": {"title": "Jury of Appeal decision: men's 100 m", "source": "Jury of Appeal", "source_type": "jury decision", "published": "2028-07-20T18:00:00", "trust": 1.0, "is_source_record": 1},
    "la-s3": {"title": "Daily Sport: Smith wins 100 m", "source": "Daily Sport", "source_type": "news item", "published": "2028-07-21T09:00:00", "trust": 0.4, "is_source_record": 1},
    "Q1": {"title": "Athletics at the 2016 Summer Olympics - Men's 100 metres", "is_source_record": 0},
}
CHUNKS = [{"chunk_id": f"{d}#0", "doc_id": d, "title": a["title"], "idx": 0, "text": f"text of {a['title']}", "is_source_record": a["is_source_record"]} for d, a in DOCS.items()]


class Resp:
    def __init__(self, data, code=200):
        self.status_code, self._d, self.text = code, data, json.dumps(data)

    def json(self):
        return self._d

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


def fake_rest(method, path, **kw):
    p = path.split("/")
    params = kw.get("params") or {}
    if p[3] == "vertices" and p[4] == "Doc":
        if len(p) > 5:
            d = DOCS.get(p[5])
            return Resp({"results": [{"v_id": p[5], "attributes": d}]} if d else {"error": True, "message": "not found"}, 200 if d else 400)
        return Resp({"results": [{"v_id": k, "attributes": v} for k, v in DOCS.items() if v["is_source_record"]]})
    if p[3] == "vertices" and p[4] == "Chunk":
        did = params["filter"].split('"')[1]
        return Resp({"results": [{"v_id": c["chunk_id"], "attributes": c} for c in CHUNKS if c["doc_id"] == did]})
    raise AssertionError(path)


SCRIPTS = {
    "Who won the men's 100 m at LA 2028?": [
        [("source_records", {"about": "men's 100 m final LA 2028"})],
        [("finish", {"status": "answered", "answer": "Jones", "explanation": "The jury decision (18:00) overturned the scoreboard; the later news item repeats the provisional result.", "doc_ids": ["la-s2", "la-s1", "made-up-id"]})],
    ],
    "What colour was the mascot's hat?": [
        [("vector_search", {"query": "mascot hat colour"})],
        [("finish", {"status": "not_in_corpus", "answer": "", "explanation": "No document mentions it.", "doc_ids": []})],
    ],
}


class FakeChat:
    def create(self, **kw):
        q = kw["messages"][1]["content"]
        turn = sum(1 for m in kw["messages"] if getattr(m, "tool_calls", None))
        calls = [NS(id=f"c{turn}{i}", function=NS(name=n, arguments=json.dumps(a))) for i, (n, a) in enumerate(SCRIPTS[q][turn])]
        return NS(choices=[NS(message=NS(content=None, tool_calls=calls, role="assistant"))], usage=NS(prompt_tokens=1000 + turn, completion_tokens=50))


class FakeEmb:
    def create(self, model, input):
        return NS(data=[NS(embedding=[1.0, 0.0, 0.0, 0.0]) for _ in input], usage=NS(total_tokens=7 * len(input)))


tg._rest = fake_rest
llm._client = NS(chat=NS(completions=FakeChat()), embeddings=FakeEmb())
(tmp / "results").mkdir()
with open(tmp / "results" / "chunks.jsonl", "w") as f:
    for c in CHUNKS:
        f.write(json.dumps(c) + "\n")
np.save(tmp / "results" / "chunk_emb.npy", np.eye(len(CHUNKS), 4, dtype=np.float32))
graph_tools.RESULTS = tmp / "results"

import run_questions  # noqa: E402

qfile, afile = tmp / "q.jsonl", tmp / "a.jsonl"
qfile.write_text("".join(json.dumps({"qid": f"t{i}", "question": q}) + "\n" for i, q in enumerate(SCRIPTS)))
sys.argv = ["run_questions.py", str(qfile), str(afile), "--workers", "2"]
run_questions.main()

rows = [json.loads(l) for l in open(afile)]
for r in rows:
    assert list(r)[:9] == list(run_questions.KEYS), list(r)
    assert r["input_tokens"] == sum(s["input_tokens"] for s in r["trace"])
    assert r["output_tokens"] == sum(s["output_tokens"] for s in r["trace"])
    assert abs(sum(s["ms"] for s in r["trace"]) - r["latency_ms"]) <= max(50, 0.2 * r["latency_ms"])
a, b = rows
assert a["status"] == "answered" and a["answer"] == "Jones", a
assert a["citations"] == ["la-s2", "la-s1"], a["citations"]  # invented id dropped by the TigerGraph check
assert any(s["tigergraph"] for s in a["trace"])
assert b["status"] == "not_in_corpus" and b["answer"] is None and b["citations"] == [], b
log = [json.loads(l) for l in open(os.environ["TG_QUERY_LOG"])]
tg_steps = {(r["qid"], s["step"]) for r in rows for s in r["trace"] if s["tigergraph"]}
assert {(x["qid"], x["step"]) for x in log} == tg_steps, "query log and traces disagree"
print(json.dumps(a, indent=1)[:2500])
import metrics  # noqa: E402
m = metrics.summarise(afile, 100.0, "smoke test")
assert m["answers_with_tigergraph_step"] == 2 and m["status_counts"]["not_in_corpus"] == 1, m
print(json.dumps(m))
print("SMOKE TEST PASSED:", len(rows), "answers,", len(log), "TigerGraph calls logged")
