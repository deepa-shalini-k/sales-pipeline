"""Read the YAML subset used by config files. PyYAML is used when installed."""
import json
import re

try:
    import yaml as _pyyaml
except ImportError:  # the plugin has no required dependencies
    _pyyaml = None


class YamlError(ValueError):
    pass


def load(text, force_lite=False):
    if _pyyaml and not force_lite:
        try:
            return json.loads(json.dumps(_pyyaml.safe_load(text), default=str))
        except _pyyaml.YAMLError as exc:
            raise YamlError(str(exc)) from exc
    lines = []
    for number, raw in enumerate(text.splitlines(), 1):
        line = _strip_comment(raw).rstrip()
        if not line.strip() or line.strip() == "---":
            continue
        if "\t" in line[: len(line) - len(line.lstrip())]:
            raise YamlError(f"line {number}: indent with spaces, not tabs")
        lines.append((len(line) - len(line.lstrip()), line.strip(), number))
    if not lines:
        return None
    value, used = _block(lines, 0, lines[0][0])
    if used != len(lines):
        raise YamlError(f"line {lines[used][2]}: unexpected indentation")
    return value


def _strip_comment(line):
    quote = None
    for i, ch in enumerate(line):
        if quote:
            if ch == quote:
                quote = None
        elif ch in "\"'" and (i == 0 or line[i - 1] in " [{:,-"):
            quote = ch
        elif ch == "#" and (i == 0 or line[i - 1] == " "):
            return line[:i]
    return line


_KEY = re.compile(r"""^("[^"]*"|'[^']*'|[^:\[\]{}"'][^:]*?):(\s+(.*))?$""")


def _block(lines, i, indent):
    is_list = lines[i][1] == "-" or lines[i][1].startswith("- ")
    result = [] if is_list else {}
    while i < len(lines) and lines[i][0] == indent:
        _, content, number = lines[i]
        item = content == "-" or content.startswith("- ")
        if item != is_list:
            if is_list:
                break
            raise YamlError(f"line {number}: list item where a key was expected")
        if is_list:
            rest = content[1:].strip()
            if not rest:
                value, i = _child(lines, i + 1, indent)
            elif _KEY.match(rest):
                inner = indent + len(content) - len(rest)
                lines[i] = (inner, rest, number)
                value, i = _block(lines, i, inner)
            else:
                value, i = _scalar(rest, number), i + 1
            result.append(value)
        else:
            match = _KEY.match(content)
            if not match:
                raise YamlError(f"line {number}: expected 'key: value'")
            key, rest = _scalar(match.group(1), number), (match.group(3) or "").strip()
            if key in result:
                raise YamlError(f"line {number}: duplicate key '{key}'")
            if rest:
                result[key], i = _scalar(rest, number), i + 1
            elif i + 1 < len(lines) and lines[i + 1][0] == indent and lines[i + 1][1].startswith("-"):
                result[key], i = _block(lines, i + 1, indent)
            else:
                result[key], i = _child(lines, i + 1, indent)
    return result, i


def _child(lines, i, indent):
    if i < len(lines) and lines[i][0] > indent:
        return _block(lines, i, lines[i][0])
    return None, i


def _split(body):
    parts, depth, quote, current = [], 0, None, ""
    for ch in body:
        if quote:
            quote = None if ch == quote else quote
        elif ch in "\"'" and not current.strip().strip(":"):
            quote = ch
        elif ch in "\"'" and current.rstrip().endswith(":"):
            quote = ch
        elif ch in "[{":
            depth += 1
        elif ch in "]}":
            depth -= 1
        elif ch == "," and depth == 0:
            parts.append(current.strip())
            current = ""
            continue
        current += ch
    if current.strip():
        parts.append(current.strip())
    return parts


def _scalar(token, number):
    token = token.strip()
    if token[:1] in ("|", ">", "&", "*"):
        raise YamlError(f"line {number}: multi-line text and anchors are not supported; use a quoted one-line string")
    if token.startswith("["):
        if not token.endswith("]"):
            raise YamlError(f"line {number}: unclosed [")
        return [_scalar(p, number) for p in _split(token[1:-1])]
    if token.startswith("{"):
        if not token.endswith("}"):
            raise YamlError(f"line {number}: unclosed {{")
        out = {}
        for part in _split(token[1:-1]):
            match = _KEY.match(part)
            if not match:
                raise YamlError(f"line {number}: expected 'key: value' inside {{}}")
            out[_scalar(match.group(1), number)] = _scalar(match.group(3) or "null", number)
        return out
    if token.startswith('"'):
        try:
            return json.loads(token)
        except json.JSONDecodeError as exc:
            raise YamlError(f"line {number}: bad quoted string") from exc
    if token.startswith("'"):
        if len(token) < 2 or not token.endswith("'"):
            raise YamlError(f"line {number}: unclosed quote")
        return token[1:-1].replace("''", "'")
    lowered = token.lower()
    if lowered in ("null", "~"):
        return None
    if lowered in ("true", "false"):
        return lowered == "true"
    if re.fullmatch(r"-?\d+", token):
        return int(token)
    if re.fullmatch(r"-?\d+\.\d+", token):
        return float(token)
    return token
