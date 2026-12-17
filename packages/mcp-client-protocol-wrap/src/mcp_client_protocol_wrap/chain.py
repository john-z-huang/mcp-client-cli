"""Session-local call-chain goals. Only complete Serena bodies can supply citations."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from mcp_client_protocol_impl import ClientError

# Never silently evict a source that the analyst may still need to cite.
_MAX_BODY_BYTES = 8 * 1024 * 1024
_MAX_SOURCES = 2048


def _text(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 1024:
        raise ClientError(
            "invalid_request", f"Expected nonempty {label} (max 1024 characters)"
        )
    return value.strip()


@dataclass(frozen=True)
class Source:
    path: str
    symbol: str
    start: int
    body: str

    @classmethod
    def parse(cls, value: object) -> Source | None:
        if not isinstance(value, dict):
            return None
        path, name = value.get("relative_path"), value.get("name_path")
        body, loc = value.get("body"), value.get("body_location")
        if (
            not isinstance(path, str)
            or not path
            or not isinstance(name, str)
            or not name
        ):
            return None
        if not isinstance(body, str) or not body.strip() or not isinstance(loc, dict):
            return None
        start = loc.get("start_line")
        if type(start) is not int or start < 0:
            return None
        body = body.replace("\r\n", "\n").removesuffix("\n")
        if "end_line" in loc:
            end = loc["end_line"]
            if type(end) is not int or end != start + body.count("\n"):
                return None
        return cls(path, name, start + 1, body)

    def line(self, snippet: str) -> int:
        hits = [
            n
            for n, line in enumerate(self.body.split("\n"), self.start)
            if snippet in line
        ]
        if len(hits) != 1:
            raise ClientError(
                "invalid_citation",
                f"Snippet matches {len(hits)} lines. Use a unique part of one line from that source.",
            )
        return hits[0]


@dataclass
class Goal:
    title: str
    state: Literal["pending", "verified", "blocked"] = "pending"
    note: str = ""
    evidence: list[tuple[int, int]] = field(default_factory=list)


class Chain:
    def __init__(self) -> None:
        self.goals: list[Goal] = []
        self.sources: dict[int, Source] = {}
        self._next_id = 1
        self._size = 0

    def summary(self) -> dict[str, Any]:
        pending = [i for i, goal in enumerate(self.goals, 1) if goal.state == "pending"]
        blocked = [i for i, goal in enumerate(self.goals, 1) if goal.state == "blocked"]
        return {
            "complete": bool(self.goals) and not (pending or blocked),
            "pending": pending,
            "blocked": blocked,
            "next": self.goals[pending[0] - 1].title if pending else None,
        }

    def report(self) -> dict[str, Any]:
        items = []
        for i, goal in enumerate(self.goals, 1):
            item: dict[str, Any] = {"id": i, "goal": goal.title, "state": goal.state}
            if goal.state == "verified":
                item["finding"] = goal.note
                item["evidence"] = [
                    {
                        "source": key,
                        "relative_path": self.sources[key].path,
                        "name_path": self.sources[key].symbol,
                        "line": line,
                    }
                    for key, line in goal.evidence
                ]
            elif goal.state == "blocked":
                item["reason"] = goal.note
            items.append(item)
        return {**self.summary(), "goals": items}

    def _cite(self, citation: object) -> tuple[int, int]:
        key, _, snippet = _text(citation, "SOURCE=snippet").partition("=")
        if not key.isascii() or not key.isdecimal() or int(key) not in self.sources:
            raise ClientError(
                "invalid_citation", "Use a source ID from this session's chain.sources"
            )
        return int(key), self.sources[int(key)].line(_text(snippet, "snippet"))

    def update(self, payload: dict[str, Any]) -> dict[str, Any]:
        op = payload.get("op")
        if op == "add":
            names = payload.get("goals")
            if (
                not isinstance(names, list)
                or not names
                or len(names) + len(self.goals) > 128
            ):
                raise ClientError(
                    "invalid_request", "Provide goals (max 128 per session)"
                )
            additions = [Goal(_text(name, "goal")) for name in names]
            self.goals.extend(additions)
        elif not self.goals:
            raise ClientError(
                "chain_missing", "Start with chain add ID GOAL [GOAL ...]"
            )
        elif op != "check":
            index = payload.get("goal")
            if type(index) is not int or not 1 <= index <= len(self.goals):
                raise ClientError(
                    "invalid_request", "Unknown goal ID. See session status."
                )
            title = self.goals[index - 1].title
            if op == "record":
                refs = payload.get("citations")
                if not isinstance(refs, list) or not 1 <= len(refs) <= 32:
                    raise ClientError(
                        "invalid_request", "Provide 1 to 32 SOURCE=snippet citations"
                    )
                goal = Goal(
                    title,
                    "verified",
                    _text(payload.get("finding"), "finding"),
                    [self._cite(ref) for ref in refs],
                )
            elif op == "block":
                goal = Goal(title, "blocked", _text(payload.get("reason"), "reason"))
            elif op == "reopen":
                goal = Goal(title)
            else:
                raise ClientError("invalid_request", "Unknown chain operation")
            self.goals[index - 1] = goal
        return self.report()

    def observe(
        self, method: str, params: dict[str, Any], result: dict[str, Any]
    ) -> dict[str, Any]:
        if method != "tools/call" or result.get("isError"):
            return self.summary()
        name = params.get("name")
        if name == "activate_project" and self.sources:
            self.goals = [Goal(goal.title) for goal in self.goals]
            self.sources.clear()
            self._size = 0
            return {
                **self.summary(),
                "notice": "Project activation invalidated earlier evidence",
            }
        if name != "find_symbol":
            return self.summary()
        data = result.get("structuredContent")
        symbols = (
            data.get("result")
            if isinstance(data, dict) and data.get("status") == "complete"
            else None
        )
        if not isinstance(symbols, list) or not symbols:
            return {
                **self.summary(),
                "notice": "No complete body. Check the name, omit a guessed path or narrow the query.",
            }
        accepted: dict[int, Source] = {}
        ids: list[int | None] = []
        size = self._size
        for symbol in symbols:
            # Serena can return a bodyless file alongside its same-named function.
            # Keep positional alignment without assigning a citable ID to the file.
            if isinstance(symbol, dict) and not symbol.get("body"):
                ids.append(None)
                continue
            source = Source.parse(symbol)
            if source is None:
                return {
                    **self.summary(),
                    "notice": "Need complete find_symbol results with include_body:true and valid locations",
                }
            size += (
                len(source.body.encode())
                + len(source.path.encode())
                + len(source.symbol.encode())
            )
            if (
                size > _MAX_BODY_BYTES
                or len(self.sources) + len(accepted) >= _MAX_SOURCES
            ):
                return {
                    **self.summary(),
                    "notice": "Source limit reached. Split the analysis into smaller sessions.",
                }
            key = self._next_id + len(accepted)
            accepted[key] = source
            ids.append(key)
        if not accepted:
            return {
                **self.summary(),
                "notice": "No bodies. Request find_symbol with include_body:true.",
            }
        self._size = size
        self._next_id += len(accepted)
        self.sources.update(accepted)
        return {
            **self.summary(),
            "sources": ids,
            "hint": "chain record ID GOAL FINDING 'SOURCE=unique line fragment' [...]",
        }
