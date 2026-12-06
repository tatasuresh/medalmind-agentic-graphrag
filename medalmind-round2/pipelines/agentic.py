"""Pipeline 3: Agentic GraphRAG, round two.

An orchestrator LLM plans an investigation and picks its next action each turn (function calling) from
tools owned by specialised agents. The loop ends when the orchestrator calls `finish` with a status
(answered | partial | not_in_corpus), or the step budget is exhausted (forced answer).

Round two additions:
- SourceInspector.source_records: dated, attributed records (scoreboard captures, jury decisions, schedules,
  bulletins, news, blogs, emails) pulled from TigerGraph with their source type, publication time and trust,
  so the agent can tell an official decision from a provisional or out-of-date claim.
- Honest status: `partial` when equally authoritative sources disagree or only part of the answer is supported,
  `not_in_corpus` when the corpus does not contain it (the corpus wins over real-world knowledge).
- Full trace: one step per orchestrator turn and per tool call; every TigerGraph call is logged with the
  same timestamp in logs/tg_query_log.jsonl (see trace_ctx.py). Citations are checked against TigerGraph.
No rule looks at the question's wording: the question only ever goes to the LLM.
"""
import json

import trace_ctx
from llm import chat

MAX_STEPS = 10
RESULT_CHAR_CAP = 3500

SYSTEM = """You are the orchestrator of an investigation over a fixed corpus of Wikipedia-style articles about Olympic events
(1896 to Milano Cortina 2026, real) plus Los Angeles 2028 articles and LA 2028 source records (fictional).
The corpus is the ONLY source of truth. Never use outside knowledge: where the corpus differs from the real world, the corpus wins.
Every answer must be supported by tool results, and every answer must consult the TigerGraph graph at least once.

Data model (TigerGraph): Event(doc_id, title, sport, event, games, year, season, venue, date_str, competitors, nations)
with MEDAL edges to athletes (gold/silver/bronze), PREV_EDITION to the same event at the previous Games, and
Games -PREV_GAMES-> previous Games of the same season. competitors/nations = -1 means unknown.
Games names look like "2016 Summer Olympics"; sport names like "Athletics", "Biathlon", "Alpine skiing".
Doc vertices carry source metadata; LA 2028 source records have source, source_type, published (time) and trust.

Your tools belong to specialised agents:
- EntityLinker.link_entity: map words to exact Sport/Games/Venue/Event names before filtering.
- Aggregator.find_events: FILTER/COUNT/RANK events by sport, games, year, season, venue, competitors. Use it for any
  "how many", "more than N", "highest/lowest/most" question: it scans ALL matching events, unlike similarity search.
- GraphTraverser.get_event: medalists + attributes of one event. previous_games: temporal hops.
- SourceInspector.source_records: the dated, attributed LA 2028 records about a topic, oldest to newest, with trust.
  Use it for any LA 2028 result, schedule, entry or decision, and whenever sources might disagree or a fact might have changed.
- Retriever.vector_search / get_chunks: similarity search and full document text.
- EvidenceEvaluator.check_evidence: judge whether collected evidence suffices. Use only when unsure.
- finish: submit the final answer with its status.

Weighing sources (LA 2028 and any conflict):
- Some records are provisional, out of date or wrong, and none says so about itself. Judge by source type and time.
- An official decision (jury, appeal, official result, ratified record) outranks a scoreboard capture, live timing,
  news item, blog or email, whatever their dates. A later news item repeating an early provisional result does not override it.
- Among equally authoritative records, the most recently published one wins. Mention superseded values in the explanation.
- If equally authoritative records disagree and nothing settles it, report both and use status "partial".

Status:
- "answered": the corpus fully supports the answer.
- "partial": only part is supported, or equally authoritative sources disagree. Say exactly what is missing or disputed.
- "not_in_corpus": you searched the graph and the documents and the corpus does not contain the answer. Do not guess.

Recipes:
- Temporal ("at the Games held immediately before 2016"): previous_games -> find_events(games=<that Games>, sport=..., name_contains=..., include_medals=true).
- "Event held at <venue> on <date> at <Games>": find_events(venue=..., date_contains=..., games=..., include_medals=true) in ONE call.
- Counting / thresholds / highest / lowest: find_events(sport, games, min_competitors / sort_by). The `count` field is exact.
Medal order: the first 'gold' listed is the winner; teams/pairs appear as one combined name.

Strategy: pick the cheapest reliable path. Simple lookups need 1-3 calls. Do NOT repeat identical calls. If a call returns nothing,
change strategy. When you have enough evidence, call finish immediately. The answer must be short (a name, number, date or title);
the explanation is one or two sentences naming the decisive evidence. doc_ids must be the documents that support the answer."""

TOOLS = [
    {"type": "function", "function": {"name": "link_entity", "description": "EntityLinker: fuzzy-match text to Sport/Games/Venue/Event names in the graph.",
        "parameters": {"type": "object", "properties": {"text": {"type": "string"}, "types": {"type": "array", "items": {"type": "string", "enum": ["Sport", "Games", "Venue", "Event"]}}}, "required": ["text"]}}},
    {"type": "function", "function": {"name": "find_events", "description": "Aggregator: filter/count/rank Event vertices in TigerGraph. Exact sport/games strings (use link_entity). Returns count and rows.",
        "parameters": {"type": "object", "properties": {
            "sport": {"type": "string"}, "games": {"type": "string", "description": "e.g. '2018 Winter Olympics'"},
            "year": {"type": "integer"}, "season": {"type": "string", "enum": ["Summer", "Winter"]}, "venue": {"type": "string"}, "date_contains": {"type": "string", "description": "e.g. '12 August 2008' or '3 to 4 August'"},
            "include_medals": {"type": "boolean", "description": "attach medalists to each returned event"},
            "min_competitors": {"type": "integer", "description": "strictly greater than"}, "max_competitors": {"type": "integer", "description": "strictly less than"},
            "name_contains": {"type": "string", "description": "substring of event title, case-insensitive"},
            "sort_by": {"type": "string", "enum": ["competitors", "nations", "year"]}, "descending": {"type": "boolean"},
            "limit": {"type": "integer"}, "count_only": {"type": "boolean"}}}}},
    {"type": "function", "function": {"name": "get_event", "description": "GraphTraverser: one event's attributes, medalists, previous edition.",
        "parameters": {"type": "object", "properties": {"doc_id": {"type": "string"}}, "required": ["doc_id"]}}},
    {"type": "function", "function": {"name": "previous_games", "description": "GraphTraverser: the Games edition immediately before the given one (same season).",
        "parameters": {"type": "object", "properties": {"games": {"type": "string"}}, "required": ["games"]}}},
    {"type": "function", "function": {"name": "source_records", "description": "SourceInspector: dated, attributed source records (scoreboard captures, jury decisions, schedules, bulletins, news, blogs, emails) about a topic, from TigerGraph, oldest to newest, each with source_type, published time and trust.",
        "parameters": {"type": "object", "properties": {"about": {"type": "string", "description": "the event, athlete or fact you need records about"}, "k": {"type": "integer"}}, "required": ["about"]}}},
    {"type": "function", "function": {"name": "vector_search", "description": "Retriever: similarity search over document chunks.",
        "parameters": {"type": "object", "properties": {"query": {"type": "string"}, "k": {"type": "integer"}}, "required": ["query"]}}},
    {"type": "function", "function": {"name": "get_chunks", "description": "Retriever: text of a document by doc_id (from TigerGraph), with its source metadata if it is a source record.",
        "parameters": {"type": "object", "properties": {"doc_id": {"type": "string"}}, "required": ["doc_id"]}}},
    {"type": "function", "function": {"name": "check_evidence", "description": "EvidenceEvaluator: given a summary of evidence so far, says if it suffices and what is missing.",
        "parameters": {"type": "object", "properties": {"evidence_summary": {"type": "string"}}, "required": ["evidence_summary"]}}},
    {"type": "function", "function": {"name": "finish", "description": "Submit the final answer.",
        "parameters": {"type": "object", "properties": {
            "status": {"type": "string", "enum": ["answered", "partial", "not_in_corpus"]},
            "answer": {"type": "string", "description": "short answer; empty if not_in_corpus"},
            "explanation": {"type": "string", "description": "one or two sentences: the decisive evidence, and any superseded or disputed values"},
            "doc_ids": {"type": "array", "items": {"type": "string"}}}, "required": ["status", "answer", "explanation", "doc_ids"]}}},
]
AGENT_OF = {"link_entity": "EntityLinker", "find_events": "Aggregator", "get_event": "GraphTraverser",
            "previous_games": "GraphTraverser", "source_records": "SourceInspector", "vector_search": "Retriever",
            "get_chunks": "Retriever", "check_evidence": "EvidenceEvaluator", "finish": "Orchestrator"}
STATUSES = ("answered", "partial", "not_in_corpus")


def _execute(tb, name, args, question):
    if name == "link_entity":
        return tb.link_entity(args["text"], types=tuple(args.get("types") or ("Sport", "Games", "Venue", "Event")))
    if name == "find_events":
        return tb.find_events(**{k: v for k, v in args.items()})
    if name == "get_event":
        return tb.get_event(args["doc_id"])
    if name == "previous_games":
        return tb.previous_games(args["games"])
    if name == "source_records":
        return tb.source_records(args["about"], k=int(args.get("k") or 6))
    if name == "vector_search":
        hits = tb.vector_search(args["query"], k=int(args.get("k") or 4))
        return [{"doc_id": h["doc_id"], "title": h["title"], "text": h["text"][:1200]} for h in hits]
    if name == "get_chunks":
        return tb.get_chunks(args["doc_id"], max_chars=2500)
    if name == "check_evidence":
        r = chat([{"role": "system", "content": "You judge whether evidence suffices to answer a question. Reply JSON: {\"sufficient\": bool, \"missing\": str}."},
                  {"role": "user", "content": f"Question: {question}\nEvidence so far:\n{args['evidence_summary'][:3000]}"}],
                 response_format={"type": "json_object"}, max_tokens=150)
        return json.loads(r.choices[0].message.content)
    raise ValueError(f"unknown tool {name}")


def _read_doc_ids(name, out):
    """Documents the agent actually read in a step (fallback citations)."""
    ids = []
    if isinstance(out, dict):
        if out.get("doc_id"):
            ids.append(out["doc_id"])
        ids += [r["doc_id"] for r in out.get("records", [])]
        if name != "find_events" or out.get("count", 99) <= 3:  # a small filtered set is evidence; a long list is not
            ids += [e["doc_id"] for e in out.get("events", [])]
    elif isinstance(out, list):
        ids += [h["doc_id"] for h in out if isinstance(h, dict) and h.get("doc_id")]
    return ids


def _is_empty(result):
    return (isinstance(result, dict) and (result.get("count") == 0 or "error" in result)) or result in ([], "", None) \
        or (isinstance(result, dict) and result.get("sufficient") is False)


def run(question: str, tb, qid: str = "q") -> dict:
    """Answer one question. Returns the round two answer line (without qid ordering concerns)."""
    messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": question}]
    seen_calls, read = set(), []
    final, stop_reason = None, "step_budget"
    with trace_ctx.tracing(qid) as tr:
        for _ in range(MAX_STEPS):
            with tr.step("orchestrator"):
                r = chat(messages, tools=TOOLS, max_tokens=500)
            msg = r.choices[0].message
            messages.append(msg)
            if not msg.tool_calls:  # plain text -> treat as final
                final = {"status": "partial", "answer": (msg.content or "").strip(),
                         "explanation": "Answered without calling finish.", "doc_ids": []}
                stop_reason = "answered_without_finish"
                break
            for call in msg.tool_calls:
                name = call.function.name
                try:
                    args = json.loads(call.function.arguments or "{}")
                except json.JSONDecodeError:
                    args = {}
                if name == "finish":
                    final = args
                    out = {"ok": True}
                else:
                    with tr.step(name, params=args) as st:
                        sig = (name, json.dumps(args, sort_keys=True))
                        try:
                            if sig in seen_calls:  # loop guard: push the orchestrator to change strategy
                                out = {"error": "duplicate call: you already ran this exact call. Use a different tool or parameters, or finish."}
                            else:
                                seen_calls.add(sig)
                                out = _execute(tb, name, args, question)
                        except Exception as e:  # tool errors are fed back so the agent can recover
                            out = {"error": str(e)[:300]}
                        st["agent"] = AGENT_OF.get(name, "?")
                        st["empty"] = _is_empty(out)
                        if st["rows"] is None:
                            st["rows"] = out.get("count", len(out.get("records", []))) if isinstance(out, dict) else (len(out) if isinstance(out, list) else 1)
                    read += _read_doc_ids(name, out)
                messages.append({"role": "tool", "tool_call_id": call.id,
                                 "content": json.dumps(out, ensure_ascii=False)[:RESULT_CHAR_CAP]})
            if final is not None:
                stop_reason = stop_reason if stop_reason != "step_budget" else "finish_called"
                break
        if final is None:  # budget exhausted: force a final answer
            messages.append({"role": "user", "content": "Step budget exhausted. Reply with JSON only: "
                             '{"status": "answered|partial|not_in_corpus", "answer": "...", "explanation": "...", "doc_ids": [...]}'})
            with tr.step("orchestrator_forced_answer"):
                r = chat(messages, max_tokens=250, response_format={"type": "json_object"})
            try:
                final = json.loads(r.choices[0].message.content or "{}")
            except json.JSONDecodeError:
                final = {}
            stop_reason = "step_budget_forced_answer"

        status = final.get("status") if final.get("status") in STATUSES else "partial"
        answer = (final.get("answer") or "").strip()
        claimed = [d for d in (final.get("doc_ids") or []) if isinstance(d, str)]
        # Check every cited document exists in TigerGraph (drops invented ids). With no citations given,
        # check the documents the agent read instead; for not_in_corpus those are what was examined, not evidence.
        with tr.step("verify_citations", params={"doc_ids": claimed or read[:5]}) as st:
            citations = tb.verify_docs(claimed or read[:5])
            st["agent"] = "EvidenceEvaluator"
            st["rows"] = len(citations)
        if status == "not_in_corpus":
            answer = None
            citations = tb.verify_docs(claimed) if claimed else []
        elif not answer:
            status = "not_in_corpus" if not citations else status
            answer = None if status == "not_in_corpus" else answer
        return {"status": status, "answer": answer, "explanation": (final.get("explanation") or "").strip(),
                "citations": citations, "input_tokens": tr.input_tokens, "output_tokens": tr.output_tokens,
                "latency_ms": tr.latency_ms(), "trace": tr.steps, "stop_reason": stop_reason}
