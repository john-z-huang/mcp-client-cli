"""A scripted STDIO peer. Record exactly which requests reached the server."""

import json
import sys
from pathlib import Path


def main():
    capabilities = json.loads(sys.argv[1])
    replies = iter(json.loads(sys.argv[2]))
    with Path("requests.jsonl").open("a", encoding="utf-8") as log:
        for line in sys.stdin:
            message = json.loads(line)
            if "id" not in message:
                continue
            if message["method"] == "server/discover":
                reply = {
                    "result": {
                        "resultType": "complete",
                        "supportedVersions": ["2026-07-28"],
                        "capabilities": capabilities,
                    }
                }
            elif message["method"] == "initialize":
                reply = {
                    "result": {
                        "protocolVersion": "2025-11-25",
                        "serverInfo": {"name": "fixture", "version": "1"},
                        "capabilities": capabilities,
                    }
                }
            else:
                log.write(line)
                log.flush()
                reply = next(
                    replies,
                    {"error": {"code": -32601, "message": "Unexpected request"}},
                )
            print(
                json.dumps({"jsonrpc": "2.0", "id": message["id"], **reply}), flush=True
            )


if __name__ == "__main__":
    main()
