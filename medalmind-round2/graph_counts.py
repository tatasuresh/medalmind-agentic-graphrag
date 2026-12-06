"""Vertex and edge counts by type, straight from TigerGraph (submission item).

  python graph_counts.py [graph_counts.json]
"""
import json
import sys

import tg


def builtin(fn):
    r = tg._rest("POST", f"/builtins/{tg.GRAPH}", json={"function": fn, "type": "*"})
    r.raise_for_status()
    return {x.get("v_type") or x.get("e_type"): x["count"] for x in r.json()["results"]}


if __name__ == "__main__":
    out = {"graph": tg.GRAPH, "vertices": builtin("stat_vertex_number"), "edges": builtin("stat_edge_number")}
    out["vertices_total"] = sum(out["vertices"].values())
    out["edges_total"] = sum(out["edges"].values())
    path = sys.argv[1] if len(sys.argv) > 1 else "graph_counts.json"
    json.dump(out, open(path, "w"), indent=2)
    print(json.dumps(out, indent=2))
