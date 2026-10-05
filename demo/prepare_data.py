"""Build the compact retrieval bundle used by the deployed app (and optionally locally).

  python demo/prepare_data.py   ->  data/chunk_emb.f16.npy (float16, L2-normalised) + data/chunks.jsonl.gz

Requires results/chunk_emb.npy and results/chunks.jsonl from `python -m ingest.load_graph`.
Only the fields used at answer time are kept, which keeps the serverless bundle small.
"""
import gzip
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data"
OUT.mkdir(exist_ok=True)

emb = np.load(ROOT / "results" / "chunk_emb.npy").astype(np.float32)
emb /= np.linalg.norm(emb, axis=1, keepdims=True) + 1e-9
np.save(OUT / "chunk_emb.f16.npy", emb.astype(np.float16))

n = 0
with open(ROOT / "results" / "chunks.jsonl", encoding="utf-8") as src, gzip.open(OUT / "chunks.jsonl.gz", "wt", encoding="utf-8", compresslevel=9) as dst:
    for line in src:
        c = json.loads(line)
        dst.write(json.dumps({k: c[k] for k in ("chunk_id", "doc_id", "title", "idx", "text")}, ensure_ascii=False) + "\n")
        n += 1
assert n == len(emb), (n, len(emb))
print(f"{n} chunks | emb {(OUT / 'chunk_emb.f16.npy').stat().st_size / 1e6:.1f} MB | chunks {(OUT / 'chunks.jsonl.gz').stat().st_size / 1e6:.1f} MB")
