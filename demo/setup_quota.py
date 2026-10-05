"""One-time: add the Quota vertex (usage counters for the deployed demo) to the TigerGraph graph."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import tg  # noqa: E402

print(tg.gsql(f"""USE GRAPH {tg.GRAPH}
CREATE SCHEMA_CHANGE JOB add_quota FOR GRAPH {tg.GRAPH} {{
  ADD VERTEX Quota(PRIMARY_ID bucket STRING, n INT) WITH primary_id_as_attribute="true";
}}
RUN SCHEMA_CHANGE JOB add_quota
"""))
