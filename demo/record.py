"""Record replay cassettes: run each sample question live once and save the event stream with its original timings.

  python -m demo.record [qid ...]   ->  public/cassettes/<qid>.json
Needs TigerGraph running and the OpenAI key in .env. Replay then works with no network or database.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from service import engine  # noqa: E402
from tools.graph_tools import Toolbox  # noqa: E402

lineup = json.loads((ROOT / "public" / "lineup.json").read_text(encoding="utf-8"))
want = set(sys.argv[1:])
out = ROOT / "public" / "cassettes"
out.mkdir(parents=True, exist_ok=True)
tb = Toolbox()
for q in lineup:
    if want and q["qid"] not in want:
        continue
    events = list(engine.stream(q["q"], tb, agent_deadline_s=None))
    (out / f"{q['qid']}.json").write_text(json.dumps({"qid": q["qid"], "question": q["q"], "events": events}, ensure_ascii=False), encoding="utf-8")
    ans = {e["p"]: e["answer"][:28] for e in events if e["type"] == "answer"}
    print(q["qid"], "events:", len(events), "t_end:", events[-1]["t"], ans, flush=True)
