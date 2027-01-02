"""Position-preserving SugarCube definition index for trial migration only."""
import re

from .macros import MACRO

_START = re.compile(r"<!--|/\*|/%|<<")
_END = {"<!--": "-->", "/*": "*/", "/%": "%/"}
_HEADER = re.compile(r"""widget\s+(["'])([a-zA-Z_]\w*(?:-\w+)*)\1(?:\s+container)?\s*""")
_UNKNOWN = re.compile(r'\s*(?:/?widget\b|endwidget\b|script\b|nowiki\b|html\b)', re.I)


def definitions(body):
    """Return live definitions and non-prose ranges, or fail the whole unit."""
    result, opaque = {}, []
    cursor = 0
    current = None
    while (token := _START.search(body, cursor)):
        if not current and body[cursor:token.start()].strip():
            return {}, []
        if token[0] in _END:
            closer = _END[token[0]]
            stop = body.find(closer, token.end())
            if stop < 0 or body.find(token[0], token.end(), stop) >= 0:
                return {}, []
            cursor = stop + len(closer)
            opaque.append((token.start(), cursor))
            continue
        macro = MACRO.match(body, token.start())
        if not macro:
            return {}, []
        cursor = macro.end()
        opaque.append((token.start(), cursor))
        header = _HEADER.fullmatch(macro[1])
        if header:
            if current or header[2] in result:
                return {}, []
            current = header[2], token.start()
        elif macro[1] == "/widget":
            if not current:
                return {}, []
            name, start = current
            result[name] = (start, cursor, body[start:cursor], "")
            current = None
        elif current and macro[1] == "script":
            end = body.find("<</script>>", cursor)
            if end < 0 or "<<script" in body[cursor:end]:
                return {}, []
            cursor = end + len("<</script>>")
            opaque[-1] = (token.start(), cursor)
        elif not current or _UNKNOWN.match(macro[1]):
            return {}, []
    if current or body[cursor:].strip():
        return {}, []
    return result, opaque
