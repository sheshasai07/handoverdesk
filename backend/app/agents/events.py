"""Bounded public activity events; private model reasoning is never emitted."""
import json
import re


class StreamCancelled(Exception):
    pass


def public_data(value, depth=0):
    if depth > 5:
        return "[nested data]"
    if isinstance(value, dict):
        return {str(key): "[redacted]" if any(term in str(key).lower() for term in ("password", "secret", "token", "authorization", "reasoning", "api_key")) else public_data(item, depth + 1) for key, item in list(value.items())[:40]}
    if isinstance(value, (list, tuple)):
        return [public_data(item, depth + 1) for item in value[:25]]
    if isinstance(value, bytes):
        return "[file bytes]"
    if isinstance(value, str):
        value = re.sub(r"sk-or-[A-Za-z0-9_-]+|Bearer\s+[^\s]+", "[redacted]", value)
        return value[:6000] + ("…" if len(value) > 6000 else "")
    return value


def answer_text(raw):
    """Only a structured public answer may be projected into visible streaming."""
    match = re.search(r'"answer"\s*:\s*"', raw)
    if not match:
        return ""
    position, result = match.end(), []
    while position < len(raw):
        char = raw[position]
        if char == '"':
            break
        if char == "\\":
            if position + 1 >= len(raw):
                break
            count = 6 if raw[position + 1] == "u" else 2
            if position + count > len(raw):
                break
            try:
                result.append(json.loads('"' + raw[position:position + count] + '"'))
            except ValueError:
                break
            position += count
        else:
            result.append(char)
            position += 1
    # Combine split UTF-16 surrogate pairs without leaking incomplete code points.
    return "".join(result).encode("utf-16", "surrogatepass").decode("utf-16", "ignore")
