#!/usr/bin/env bash
# Build everything from the corpus:  ./build.sh corpus.jsonl
# 1. create the graph, or add the round two attributes to an existing one (never drops data)
# 2. load docs, chunks, events, medals and source metadata into TigerGraph
# 3. build the chunk embedding index
# 4. write vertex and edge counts by type to graph_counts.json
set -euo pipefail
cd "$(dirname "$0")"
CORPUS="${1:?usage: ./build.sh corpus.jsonl}"
CORPUS="$(cd "$(dirname "$CORPUS")" && pwd)/$(basename "$CORPUS")"
PY="${PYTHON:-python}"
[ -f .env ] || { echo "missing .env (copy .env.example and fill it in)"; exit 1; }
echo "== source records in this corpus"; "$PY" -m ingest.source_meta "$CORPUS"
echo "== schema";      "$PY" -m ingest.setup_schema
rm -f results/chunk_emb.partial.npy
echo "== load graph";  "$PY" -m ingest.load_graph --corpus "$CORPUS"
echo "== counts";      "$PY" graph_counts.py graph_counts.json
