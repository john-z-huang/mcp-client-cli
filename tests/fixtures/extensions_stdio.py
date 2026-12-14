"""Offline Tasks, tool catalog and subscription responses for both client layers."""

import json
import sys
from pathlib import Path

TASK_EXTENSION = "io.modelcontextprotocol/tasks"
SUBSCRIPTION_ID = "io.modelcontextprotocol/subscriptionId"


def _send(**message):
    print(json.dumps({"jsonrpc": "2.0", **message}), flush=True)


def _complete(**fields):
    return {"resultType": "complete", **fields}


def _tool_result(text):
    return _complete(
        content=[{"type": "text", "text": text}],
        structuredContent={"value": text},
        cacheScope="private",
        ttlMs=0,
    )


def _task(kind, status, **fields):
    return {
        "resultType": kind,
        "taskId": "fixture-task",
        "status": status,
        "createdAt": "2026-07-28T00:00:00Z",
        "lastUpdatedAt": "2026-07-28T00:00:00Z",
        "ttlMs": None,
        "pollIntervalMs": 10,
        **fields,
    }


def _serve_fixture(mode):
    label = None
    for line in sys.stdin:
        message = json.loads(line)
        if "id" not in message:
            continue
        request_id = message["id"]
        params = message.get("params", {})
        if mode == "catalog" and message["method"] != "server/discover":
            with Path("requests.jsonl").open("a") as log:
                log.write(line)
        match message["method"]:
            case "server/discover":
                capabilities = {"tools": {"listChanged": True}}
                if mode != "unadvertised":
                    capabilities["extensions"] = {TASK_EXTENSION: {}}
                reply = _complete(
                    supportedVersions=["2026-07-28"], capabilities=capabilities
                )
            case "tools/list":
                reply = _complete(
                    tools=[{"name": "demo", "inputSchema": {"type": "object"}}],
                    **({"nextCursor": ""} if mode == "repeat" else {}),
                    cacheScope="private",
                    ttlMs=0,
                )
            case "tools/call":
                if params.get("arguments", {}).get("refresh"):
                    _send(method="notifications/tools/list_changed")
                advertised = params["_meta"][
                    "io.modelcontextprotocol/clientCapabilities"
                ].get("extensions", {})
                reply = (
                    _task("task", "working")
                    if TASK_EXTENSION in advertised
                    else _tool_result("inline")
                )
            case "tasks/get":
                assert params["taskId"] == "fixture-task"
                if mode == "hanging":
                    reply = _task("complete", "working")
                elif label is None:
                    reply = _task(
                        "complete",
                        "input_required",
                        inputRequests={
                            "question": {
                                "method": "elicitation/create",
                                "params": {
                                    "message": "Choose a label",
                                    "requestedSchema": {
                                        "type": "object",
                                        "properties": {"label": {"type": "string"}},
                                        "required": ["label"],
                                    },
                                },
                            }
                        },
                    )
                else:
                    reply = _task("complete", "completed", result=_tool_result(label))
            case "tasks/update":
                label = params["inputResponses"]["question"]["content"]["label"]
                reply = _complete()
            case "tasks/cancel":
                Path("cancelled").write_text(params["taskId"])
                reply = _complete()
            case "subscriptions/listen":
                assert params["notifications"] == {"toolsListChanged": True}
                meta = {SUBSCRIPTION_ID: request_id}
                _send(
                    method="notifications/subscriptions/acknowledged",
                    params={"_meta": meta, "notifications": params["notifications"]},
                )
                _send(method="notifications/tools/list_changed", params={"_meta": meta})
                reply = _complete(_meta=meta)
            case _:
                _send(
                    id=request_id, error={"code": -32601, "message": "Unknown method"}
                )
                continue
        _send(id=request_id, result=reply)


if __name__ == "__main__":
    _serve_fixture(sys.argv[1])
