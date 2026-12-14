"""Shared tool schemas for the command line and MCP stdio."""
import json
import re
import sqlite3
import sys
from . import store

OPS = {
    "submit": ("Queue a read-only review. Reuse key for identical retries.",
               "key revision prompt", "parent expected_evidence"),
    "inbox": ("List open reviews visible to this client without acknowledging.", "", ""),
    "wait": ("Wait for queued reviews or returned results. IDs only, no acknowledgment.",
             "", "seconds"),
    "status": ("Read a review by task ID.", "id", ""),
    "claim": ("Acknowledge and claim for 600 seconds. Keep the token private.", "id", ""),
    "renew": ("Extend a live claim. Save progress for a replacement reviewer.",
              "id token", "checkpoint"),
    "report": ("Submit a finding or blocker with a relative evidence path.",
               "id token revision state result evidence", ""),
    "close": ("Record the requester's decision. Grants no deployment rights.",
              "id decision", ""),
}
FIELDS = {
    "revision": {"pattern": "^[a-f0-9]{7,64}$", "description": "Input commit or manifest hash"},
    "id": {"pattern": "^[a-f0-9]{24}$"},
    "parent": {"pattern": "^[a-f0-9]{24}$"},
    "key": {"pattern": "^[a-zA-Z0-9_-]{1,96}$"},
    "token": {"pattern": "^[a-f0-9]{64}$"},
    "evidence": {"pattern": "^[A-Za-z0-9][-A-Za-z0-9_./]{0,199}$",
                 "description": "Public-safe relative path only. Never include confidential names."},
    "state": {"enum": ["reported", "blocked"]},
    "decision": {"enum": ["accepted", "changes-requested", "dismissed"]},
}


FIELDS["expected_evidence"] = FIELDS["evidence"]


def schema(op):
    description, required, optional = OPS[op]
    fields = {k: dict(type="string", minLength=1, maxLength=8192, **FIELDS.get(k, {}))
              for k in required.split() + optional.split()}
    if op == "wait":
        fields["seconds"] = {"type": "integer", "minimum": 0, "maximum": 25, "default": 20}
    return dict(name=op, description=description, inputSchema=dict(
        type="object", required=required.split(), properties=fields, additionalProperties=False))


def validate(op, args):
    check = store.require
    check(isinstance(op, str) and op in OPS and isinstance(args, dict), "unknown tool or arguments")
    s = schema(op)["inputSchema"]
    check(set(s["required"]) <= args.keys() <= s["properties"].keys(), "missing or extra field")
    for key, val in args.items():
        rule = s["properties"][key]
        if key == "seconds":
            check(type(val) is int and 0 <= val <= rule["maximum"], "invalid seconds")
            continue
        check(isinstance(val, str) and val.strip() and len(val) <= rule["maxLength"],
              "invalid " + key)
        check("pattern" not in rule or re.fullmatch(rule["pattern"], val), "invalid " + key)
        check("enum" not in rule or val in rule["enum"], "invalid " + key)
        if key in ("evidence", "expected_evidence"):
            check(all(part not in ("", ".", "..") for part in val.split("/")), "unsafe path")


def serve(folder, key):
    with store.transaction(folder) as db:
        _, role = store.authenticate(db, key)
    versions = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
    initialized = False
    for line in sys.stdin:
        response = {"jsonrpc": "2.0", "id": None}
        try:
            msg = json.loads(line)
            if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method"), str):
                response["error"] = dict(code=-32600, message="Invalid Request")
            elif "id" not in msg:
                continue
            else:
                response["id"] = msg["id"]
                method, p = msg["method"], msg.get("params", {})
                if not isinstance(p, dict):
                    response["error"] = dict(code=-32602, message="Invalid params")
                elif method == "initialize":
                    version = p.get("protocolVersion")
                    response["result"] = dict(protocolVersion=version if version in versions else versions[0],
                                              capabilities={"tools": {}},
                                              serverInfo={"name": "agent-coord", "version": "0.2.0"})
                    initialized = True
                elif method == "ping":
                    response["result"] = {}
                elif not initialized:
                    response["error"] = dict(code=-32002, message="Initialize first")
                elif method == "tools/list":
                    response["result"] = {"tools": [schema(op) for op in store.ROLES[role]]}
                elif method == "tools/call":
                    try:
                        result = store.call(folder, key, p.get("name"), p.get("arguments", {}))
                        failed, text = False, json.dumps(result)
                    except store.Error as exc:
                        failed, text = True, str(exc)
                    except (OSError, sqlite3.Error):
                        failed, text = True, "storage unavailable"
                    response["result"] = dict(isError=failed, content=[dict(type="text", text=text)])
                else:
                    response["error"] = dict(code=-32601, message="Method not found")
        except json.JSONDecodeError:
            response["error"] = dict(code=-32700, message="Parse error")
        print(json.dumps(response), flush=True)
