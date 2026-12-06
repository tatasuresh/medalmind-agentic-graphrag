# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

Setup (Windows; use `.venv/bin` on Linux/macOS):

```bash
python -m venv .venv && .venv/Scripts/pip install -r requirements-dev.txt
cp .env.example .env   # fill in OPENAI_*, TG_* values; .env is git-ignored
```

There is no test suite, linter or formatter configured. The eval harness is the closest thing to a test run.

Evaluate pipelines (requires TigerGraph and OpenAI; `eval.run` reads questions from `../hackathon-resources/questions/`, which sits outside this repo):

```bash
python -m eval.run --split public --pipelines rag graphrag agentic adaptive   # all 100 public questions
python -m eval.run --split public --pipelines agentic --qids pub-060          # one question
python -m eval.run --split public --n 15 --pipelines agentic                 # small stratified smoke run
python -m eval.judge                                                          # LLM-as-judge scoring
python -m eval.run --split hidden --pipelines rag graphrag agentic
```

Runs are resumable: qids already present in `results/{split}_{pipeline}.jsonl` are skipped, so delete those lines to re-run a question.

Graph setup and dashboard:

```bash
python -c "import tg; print(tg.gsql(open('ingest/schema.gsql').read()))"   # create schema once
python -m ingest.load_graph                                                 # load graph + embeddings (~7 min, costs embeddings)
python -m dashboard.build                                                   # writes dashboard/index.html
```

Live demo (FastAPI, served by uvicorn locally):

```bash
python demo/prepare_data.py     # builds data/ from results/ (needed before first run)
python demo/setup_quota.py      # one time: adds the Quota vertex to the graph
uvicorn api.index:app --port 8000
```

Deploy: `vercel deploy --prod`. Vercel needs the env vars listed in README.md; `vercel.json` bundles `data/**` into the function.

## Architecture

**Three pipelines answer the same questions over the same graph** (the point of the repo is comparing them):
- `pipelines/rag.py`: embed question, top-6 chunks, one LLM call.
- `pipelines/graphrag.py`: fixed recipe (vector seeds, entity linking, one-hop expansion), one LLM call.
- `pipelines/agentic.py`: an orchestrator LLM with OpenAI function calling picks each next tool until it calls `finish`. Max 10 steps (`MAX_STEPS`), then a forced answer. An optional wall-clock deadline (`deadline_s`, used by the live demo) forces an answer early.
- `pipelines/adaptive.py`: a classifier routes "simple" questions to RAG. Kept for the benchmark; the README shows it does not help.

**Tools are grouped by the "specialised agent" that owns them** (`tools/graph_tools.py`, `AGENT_OF` in `agentic.py`). The names (EntityLinker, Aggregator, GraphTraverser, Retriever, EvidenceEvaluator) are labels used in traces; they are not separate processes. `Toolbox` is the single class holding them.

**Where data lives:**
- TigerGraph Savanna holds the typed graph (Event, Games, Sport, Venue, Athlete, Nation, Doc/Chunk). Built deterministically from Wikipedia infoboxes by `ingest/parse_infobox.py` and `ingest/load_graph.py`, with no LLM extraction.
- Chunk embeddings are not in TigerGraph. They sit in a local numpy index: `results/chunk_emb.npy` for the benchmark, or `data/chunk_emb.f16.npy` (float16) for deployment. `Toolbox.__init__` prefers `data/` when present.
- `find_events` in `graph_tools.py` filters numeric fields in TigerGraph (REST filter) but matches string fields (sport, games, venue) in Python. The TigerGraph REST filter silently returns nothing for string values containing spaces. Keep this split when changing filters.

**Why aggregation questions work:** `find_events` scans all matching events in the graph (exact counts and thresholds). Similarity search only returns top-k chunks. Most of the design follows from this distinction.

**Metering:** `llm.py` wraps every OpenAI call. A `metering()` context is thread-local, so `eval.run` (4 worker threads) and the live demo (3 pipeline threads) each get per-question token counts. Calls made outside a `metering()` block are not counted.

**Live app / serverless:**
- `api/index.py` is only the Vercel entrypoint; it imports `service/web.py` (the FastAPI app). Other files in `api/` (`health.py`, `wake.py`, `run.py`) are one-line stubs for the same reason.
- `service/engine.py` runs all three pipelines concurrently and yields NDJSON events. `service/ops.py` holds per-visitor and daily quota counters stored in TigerGraph, plus the Savanna "wake" call.
- Replay mode plays back `public/cassettes/*.json` (recordings made by `python -m demo.record`), so the demo works without TigerGraph or network access.
- `.vercelignore` excludes `eval/`, `ingest/load_graph.py`, `results/` and `docs/`; `data/` must stay included.

**Environment:** `tg.py` (TigerGraph client: GSQL with basic auth, RESTPP with bearer token) and `llm.py` both call `load_dotenv()` at import. Model names come from `OPENAI_CHAT_MODEL` / `OPENAI_EMBED_MODEL`. `NO_TIKTOKEN=1` disables tiktoken and falls back to a 4-characters-per-token estimate; the serverless entrypoint sets this.

## Gotchas

- `results/*.jsonl` are the benchmark outputs cited in the README. Re-running `eval.run` appends to them, so treat them as committed evidence, not scratch files.
- `dashboard/index.html` and `submission/hidden_outputs.json` are generated; regenerate them rather than editing by hand.
