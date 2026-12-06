"""HTTP API for the deployed MedalMindAgent demo (FastAPI on Vercel's Python runtime; also runs locally with uvicorn).

  GET  /api/health  -> TigerGraph state, quota left for this visitor
  POST /api/wake    -> ask Savanna to resume a stopped workspace
  POST /api/run     -> {"q": "..."}: streams newline-delimited JSON events from all three pipelines
"""
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("NO_TIKTOKEN", "1")

from fastapi import FastAPI, Request  # noqa: E402
from fastapi.responses import JSONResponse, StreamingResponse  # noqa: E402

from service import engine, ops  # noqa: E402

AGENT_DEADLINE_S = float(os.getenv("AGENT_DEADLINE_S", "50"))
MAX_Q_CHARS = 400

app = FastAPI(title="MedalMindAgent", docs_url=None, redoc_url=None, openapi_url=None)
_toolbox = None


def toolbox():
    global _toolbox
    if _toolbox is None:
        from tools.graph_tools import Toolbox
        _toolbox = Toolbox()
    return _toolbox


def client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "")
    return (fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "unknown")) or "unknown"


@app.get("/api/health")
def health(request: Request):
    state = ops.tigergraph_state()
    out = {"tigergraph": state, "openai": bool(os.getenv("OPENAI_API_KEY")), "caps": {"ip_hourly": ops.IP_HOURLY_CAP, "day": ops.DAY_CAP}}
    if state == "up":
        out["quota"] = ops.quota_status(client_ip(request))
    return JSONResponse(out, headers={"Cache-Control": "no-store"})


@app.post("/api/wake")
def wake():
    return JSONResponse(ops.wake_workspace(), headers={"Cache-Control": "no-store"})


@app.post("/api/run")
async def run(request: Request):
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "bad_request", "message": "Send JSON like {\"q\": \"your question\"}."}, status_code=400)
    q = re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f]", " ", str(body.get("q", "")))).strip()
    if len(q) < 8:
        return JSONResponse({"error": "too_short", "message": "Please ask a full question (at least 8 characters)."}, status_code=400)
    if len(q) > MAX_Q_CHARS:
        return JSONResponse({"error": "too_long", "message": f"Please keep the question under {MAX_Q_CHARS} characters."}, status_code=400)
    if ops.tigergraph_state() != "up":
        return JSONResponse({"error": "tigergraph_down", "message": "TigerGraph is asleep. Wake it up and try again in 1-3 minutes."}, status_code=503)
    try:
        allowed, reason = ops.take_quota(client_ip(request))
    except Exception:
        return JSONResponse({"error": "quota_unavailable", "message": "Usage limits could not be checked right now."}, status_code=503)
    if not allowed:
        msg = ("The site-wide daily limit of live runs has been reached." if reason == "daily"
               else "You have used your live runs for this hour.")
        return JSONResponse({"error": f"quota_{reason}", "message": msg + " Sample questions can still be replayed."}, status_code=429)

    tb = toolbox()

    def gen():
        for e in engine.stream(q, tb, agent_deadline_s=AGENT_DEADLINE_S):
            yield json.dumps(e, ensure_ascii=False) + "\n"

    return StreamingResponse(gen(), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-store, no-transform", "X-Accel-Buffering": "no"})


# Local development only: Vercel serves public/ from its CDN.
if not os.getenv("VERCEL") and (ROOT / "public").exists():
    from fastapi.staticfiles import StaticFiles
    app.mount("/", StaticFiles(directory=str(ROOT / "public"), html=True), name="static")
