"""Record signatures shared by CP2K output selection, parsing and quality checks."""
import re

CP2K_MARKER = re.compile(r"^[ \t]*(?:CP2K\|(?=[ \t\r]|$)|ENERGY\|[ \t]+Total FORCE_EVAL\b)", re.M)
PROJECT = re.compile(r"^[ \t]*GLOBAL\|[ \t]+Project name[ \t]+(\S+)", re.I | re.M)

# Native CP2K banners may be star-decorated. Undecorated records and the
# literal 'synthetic' payload are retained for our format fixtures.
_BANNER_PREFIX = r"[ \t*]*PROGRAM "
_TIMESTAMP = r"[0-9]{4}-[0-9]{2}-[0-9]{2}[ \t]+[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?"
_BANNER_PAYLOAD = rf"[ \t]+(?:{_TIMESTAMP}|synthetic)[ \t]*"
PROGRAM_STARTED = re.compile(_BANNER_PREFIX + "STARTED AT" + _BANNER_PAYLOAD)
PROGRAM_ENDED = re.compile(_BANNER_PREFIX + "ENDED AT" + _BANNER_PAYLOAD)

_KIND = r"(ERROR|WARNING|ABORT)"
_DIAGNOSTIC = re.compile(
    r"^[ \t]*(?:(?:\*+[ \t]*)?\[" + _KIND + r"\](?=[: \t*]|$)"
    r"|\*{3,}[ \t]*" + _KIND + r"(?=[: \t*]|$)"
    r"|" + _KIND + r"[ \t]*:)", re.I)


def diagnostic_kind(line):
    match = _DIAGNOSTIC.match(line)
    if match:
        return (match[1] or match[2] or match[3]).upper()
    return None
