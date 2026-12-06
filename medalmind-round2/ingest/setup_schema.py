"""Create the graph, or bring a round one graph up to the round two schema. Safe to re-run; never drops data.

  python -m ingest.setup_schema
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import tg  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
NEW_DOC_ATTRS = ("synthetic INT, source STRING, source_type STRING, published STRING, "
                 "trust DOUBLE, is_source_record INT")


def main():
    schema = (ROOT / "ingest" / "schema.gsql").read_text(encoding="utf-8-sig").replace("AgenticOlympics", tg.GRAPH)
    ls = tg.gsql(f"USE GRAPH {tg.GRAPH}\nLS")
    if "Vertex Types" not in ls and "VERTEX" not in ls.upper():
        print(f"creating graph {tg.GRAPH}")
        print(tg.gsql(schema))
        return
    if "is_source_record" in ls:
        print(f"graph {tg.GRAPH} already has the round two schema")
        return
    print(f"adding round two attributes to Doc in {tg.GRAPH}")
    print(tg.gsql(f"""USE GLOBAL
CREATE GLOBAL SCHEMA_CHANGE JOB round2_doc_attrs {{
  ALTER VERTEX Doc ADD ATTRIBUTE ({NEW_DOC_ATTRS});
}}
RUN GLOBAL SCHEMA_CHANGE JOB round2_doc_attrs
DROP JOB round2_doc_attrs"""))


if __name__ == "__main__":
    main()
