#!/usr/bin/env bash
# Answer a question file:  ./run.sh questions_public.jsonl answers_public.jsonl
# Writes the answers, and the TigerGraph query log for this run to logs/<answers>.tg_query_log.jsonl
# (one line per TigerGraph call, same timestamps, qid and step numbers as the traces).
# When both answers_public.jsonl and answers_hidden.jsonl exist, metrics.json is refreshed.
set -euo pipefail
cd "$(dirname "$0")"
Q="${1:?usage: ./run.sh questions.jsonl answers.jsonl}"; A="${2:?usage: ./run.sh questions.jsonl answers.jsonl}"
PY="${PYTHON:-python}"
mkdir -p logs
export TG_QUERY_LOG="logs/$(basename "${A%.jsonl}").tg_query_log.jsonl"
: > "$TG_QUERY_LOG"
"$PY" run_questions.py "$Q" "$A" --workers "${WORKERS:-4}"
if [ -f answers_public.jsonl ] && [ -f answers_hidden.jsonl ]; then
  "$PY" metrics.py answers_public.jsonl answers_hidden.jsonl ${PUBLIC_ACCURACY:+"$PUBLIC_ACCURACY"}
fi
