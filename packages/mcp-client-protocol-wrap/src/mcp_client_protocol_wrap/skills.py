"""Resolve file references within an MCP Skill."""

from urllib.parse import quote, unquote, urlsplit


def resolve_skill_uri(entry_uri: str, reference: str) -> str:
    """Resolve a relative file reference from a Skill root without doing I/O."""
    from mcp_client_protocol_impl.skills import skill_root, validate_resource_uri

    root = skill_root(entry_uri)
    target = urlsplit(reference)
    if target.scheme or reference.startswith("/") or target.query:
        raise ValueError("Expected a relative Skill file reference")
    parts = []
    for part in target.path.split("/"):
        decoded = unquote(part)
        if decoded in ("", "."):
            continue
        if decoded == "..":
            if not parts:
                raise ValueError("Reference leaves the Skill root")
            parts.pop()
        elif "/" in decoded or "\\" in decoded:
            raise ValueError("Ambiguous Skill file reference")
        else:
            parts.append(quote(part, safe="!$&'()*+,;=:@%"))
    if not parts:
        raise ValueError("Expected a Skill file reference")
    return validate_resource_uri(f"{root}/{'/'.join(parts)}")
