"""Operational helpers for the deployed demo: TigerGraph health/wake-up and a simple usage quota."""
import hashlib
import os
import time

import requests

import tg

IP_HOURLY_CAP = int(os.getenv("IP_HOURLY_CAP", "8"))
DAY_CAP = int(os.getenv("DAY_CAP", "400"))
_SALT = os.getenv("QUOTA_SALT", "medalmind")
_CONTROL = "https://api.tgcloud.io/controller/v4/v2"


# ------------------------------------------------------------------ TigerGraph workspace
def tigergraph_state() -> str:
    """'up' when the database answers, otherwise 'down' (stopped, or waking up)."""
    try:
        r = requests.get(f"{tg.HOST}/restpp/echo", timeout=4)
        return "up" if r.ok and "Hello GSQL" in r.text else "down"
    except Exception:
        return "down"


def wake_workspace() -> dict:
    """Ask Savanna to resume the workspace (idempotent). Takes roughly 1-3 minutes to come up."""
    key, wg, ws = os.getenv("TG_SECRET"), os.getenv("TG_WORKGROUP"), os.getenv("TG_WORKSPACE")
    if not (key and wg and ws):
        return {"ok": False, "message": "wake-up is not configured"}
    try:
        r = requests.post(f"{_CONTROL}/workgroups/{wg}/workspaces/{ws}/resume", headers={"x-api-key": key}, timeout=15)
        return {"ok": r.ok, "message": "resuming" if r.ok else f"control plane returned {r.status_code}"}
    except Exception as e:
        return {"ok": False, "message": str(e)[:100]}


# ------------------------------------------------------------------ quota (counters live in TigerGraph, so every serverless instance shares them)
def _buckets(ip: str):
    now = time.gmtime()
    ip_hash = hashlib.sha256(f"{_SALT}:{ip}".encode()).hexdigest()[:12]
    return f"day:{time.strftime('%Y%m%d', now)}", f"ip:{ip_hash}:{time.strftime('%Y%m%d%H', now)}"


def _count(bucket: str) -> int:
    rows = tg.vertices("Quota", vid=bucket)
    return int(rows[0]["attributes"]["n"]) if rows else 0


def quota_status(ip: str) -> dict:
    try:
        day, ipb = _buckets(ip)
        return {"ip_left": max(0, IP_HOURLY_CAP - _count(ipb)), "day_left": max(0, DAY_CAP - _count(day))}
    except Exception:
        return {"ip_left": None, "day_left": None}


def take_quota(ip: str):
    """Reserve one live run. Returns (allowed, reason)."""
    day, ipb = _buckets(ip)
    if _count(day) >= DAY_CAP:
        return False, "daily"
    if _count(ipb) >= IP_HOURLY_CAP:
        return False, "hourly"
    payload = {"vertices": {"Quota": {day: {"n": {"value": 1, "op": "add"}}, ipb: {"n": {"value": 1, "op": "add"}}}}}
    r = tg._rest("POST", f"/graph/{tg.GRAPH}", json=payload)
    r.raise_for_status()
    return True, "ok"
