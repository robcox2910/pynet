"""The HTTP/1.1 message format: parse and write heads, frame bodies.

Think of this module as the post office sorting room. Letters (bytes)
arrive in a bag; this code checks the address label (the request or
status line), reads each sticker on the envelope (the headers), and
refuses anything that looks suspicious. It never talks to a socket or an
event loop, so it is pure and easy to test.

Two programs that read the same bytes must agree on where one message
ends and the next begins, or an attacker can hide a second message
inside the first ("request smuggling"). So every rule here follows one
idea: **when two implementations disagree, the stricter one wins**.
Lines end in CRLF only; a bare CR, LF or NUL is refused; folded header
lines are refused; header names are token characters only; only spaces
and tabs count as padding; Content-Length is plain ASCII digits whose
repeats must agree; and Content-Length together with Transfer-Encoding
is refused. Every encoder refuses CR, LF and NUL, so nobody can split
one message into two on the way out.
"""

import string
from dataclasses import dataclass
from urllib.parse import parse_qsl, unquote_to_bytes

from pynet._digits import is_plain_digits
from pynet.errors import HttpParseError

__all__ = [
    "DEFAULT_MAX_HEADERS",
    "KNOWN_METHODS",
    "STATUS_REASONS",
    "SUPPORTED_VERSIONS",
    "HttpParseError",
    "RequestHead",
    "content_length",
    "encode_chunk",
    "encode_response_head",
    "header_values",
    "parse_request_head",
    "request_body_length",
    "split_target",
    "wants_keep_alive",
]

KNOWN_METHODS = frozenset({"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"})
SUPPORTED_VERSIONS = frozenset({"HTTP/1.0", "HTTP/1.1"})
DEFAULT_MAX_HEADERS = 100

STATUS_REASONS: dict[int, str] = {
    101: "Switching Protocols",
    200: "OK",
    201: "Created",
    204: "No Content",
    301: "Moved Permanently",
    302: "Found",
    303: "See Other",
    304: "Not Modified",
    400: "Bad Request",
    401: "Unauthorized",
    403: "Forbidden",
    404: "Not Found",
    405: "Method Not Allowed",
    408: "Request Timeout",
    411: "Length Required",
    413: "Content Too Large",
    415: "Unsupported Media Type",
    426: "Upgrade Required",
    429: "Too Many Requests",
    431: "Request Header Fields Too Large",
    500: "Internal Server Error",
    501: "Not Implemented",
    502: "Bad Gateway",
    503: "Service Unavailable",
    505: "HTTP Version Not Supported",
}

_BAD_REQUEST = 400
_LENGTH_REQUIRED = 411
_HEADERS_TOO_LARGE = 431
_NOT_IMPLEMENTED = 501
_BAD_VERSION = 505
_REQUEST_LINE_PARTS = 3
_MAX_LENGTH_DIGITS = 18
_TOKEN_CHARS = frozenset(string.ascii_letters + string.digits + "!#$%&'*+-.^_`|~")
_LINE_BANNED = frozenset("\r\n\x00")
_PADDING = " \t"
_MIN_STATUS = 100
_MAX_STATUS = 599


@dataclass(frozen=True)
class RequestHead:
    """A parsed request line plus headers."""

    method: str
    target: str
    version: str
    headers: list[tuple[str, str]]


def _split_head(raw: bytes, status: int) -> tuple[str, list[str]]:
    """Decode a head and split it into its first line and its header lines.

    Refuse a bare CR, LF or NUL anywhere with ``status``.
    """
    text = raw.decode("latin-1")
    lines = text.split("\r\n")
    if any(ch in _LINE_BANNED for line in lines for ch in line):
        # A lone CR or LF (or a NUL) could make two programs disagree about
        # where a line ends -- the trick behind request smuggling.
        raise HttpParseError(status, "bare CR, LF or NUL in the head")
    first, *header_lines = lines
    return first, header_lines


def _parse_header_line(line: str, status: int) -> tuple[str, str]:
    """Split one header line into a (name, value) pair, refusing with ``status``."""
    if line[:1] in (" ", "\t"):
        raise HttpParseError(status, "obsolete line folding is not allowed")
    name, sep, value = line.partition(":")
    if not sep or not name:
        raise HttpParseError(status, "malformed header line")
    if not all(ch in _TOKEN_CHARS for ch in name):
        raise HttpParseError(status, "invalid header name")
    return name, value.strip(_PADDING)


def parse_request_head(raw: bytes, *, max_headers: int = DEFAULT_MAX_HEADERS) -> RequestHead:
    """Parse a request head (everything before the blank line).

    Raises:
        HttpParseError: With 400 for a malformed head, 431 for more than
            ``max_headers`` headers, 501 for an unknown method and 505 for
            an unsupported version.

    """
    request_line, header_lines = _split_head(raw, _BAD_REQUEST)
    parts = request_line.split(" ")
    if len(parts) != _REQUEST_LINE_PARTS or not all(parts):
        raise HttpParseError(_BAD_REQUEST, "malformed request line")
    method, target, version = parts
    if not version.startswith("HTTP/"):
        raise HttpParseError(_BAD_REQUEST, "malformed request line")
    if version not in SUPPORTED_VERSIONS:
        raise HttpParseError(_BAD_VERSION, f"unsupported version {version}")
    if method not in KNOWN_METHODS:
        raise HttpParseError(_NOT_IMPLEMENTED, f"unsupported method {method}")
    if len(header_lines) > max_headers:
        raise HttpParseError(_HEADERS_TOO_LARGE, "too many headers")
    headers = [_parse_header_line(line, _BAD_REQUEST) for line in header_lines]
    return RequestHead(method, target, version, headers)


def header_values(headers: list[tuple[str, str]], name: str) -> list[str]:
    """Return every value of the header ``name``, matching names case-insensitively."""
    wanted = name.lower()
    return [value for key, value in headers if key.lower() == wanted]


def content_length(values: list[str]) -> int | None:
    """Read the Content-Length from every value it was given, or None if there are none.

    Each value may be a comma list. Every piece must be 1 to 18 plain
    ASCII digits, padded only by spaces and tabs, and all pieces must
    agree.

    Raises:
        HttpParseError: With 400 if a piece is not plain digits or the
            pieces disagree.

    """
    if not values:
        return None
    # Only spaces and tabs are padding (RFC 9110 section 5.6.3). A bare
    # strip() would also eat \x0b, \x85 and friends, and accept "0\x0b".
    tokens = [t.strip(_PADDING) for value in values for t in value.split(",")]
    if not all(is_plain_digits(t) and len(t) <= _MAX_LENGTH_DIGITS for t in tokens):
        raise HttpParseError(_BAD_REQUEST, "invalid Content-Length")
    if len({int(t) for t in tokens}) != 1:
        raise HttpParseError(_BAD_REQUEST, "conflicting Content-Length values")
    return int(tokens[0])


def request_body_length(head: RequestHead) -> int:
    """Return a request's declared body length, refusing ambiguous framing.

    Raises:
        HttpParseError: With 400 for Content-Length and Transfer-Encoding
            together or a bad Content-Length, and 411 for
            Transfer-Encoding alone.

    """
    lengths = header_values(head.headers, "content-length")
    has_te = bool(header_values(head.headers, "transfer-encoding"))
    if lengths and has_te:
        raise HttpParseError(_BAD_REQUEST, "both Content-Length and Transfer-Encoding")
    if has_te:
        raise HttpParseError(_LENGTH_REQUIRED, "Transfer-Encoding is not supported")
    length = content_length(lengths)
    return 0 if length is None else length


def split_target(target: str) -> tuple[str, list[tuple[str, str]]]:
    """Split a request target into a decoded path and query pairs."""
    if not target.startswith("/"):
        raise HttpParseError(_BAD_REQUEST, "target must start with /")
    raw_path, _, query = target.partition("?")
    try:
        # The head was decoded as latin-1, so re-encode to get the original bytes.
        path = unquote_to_bytes(raw_path.encode("latin-1")).decode("utf-8")
    except (UnicodeDecodeError, UnicodeEncodeError) as exc:
        raise HttpParseError(_BAD_REQUEST, "invalid percent-encoding in path") from exc
    return path, parse_qsl(query, keep_blank_values=True)


def wants_keep_alive(head: RequestHead) -> bool:
    """Return whether the connection should stay open after this request."""
    values = header_values(head.headers, "connection")
    tokens = {t.strip(_PADDING).lower() for value in values for t in value.split(",")}
    if head.version == "HTTP/1.1":
        return "close" not in tokens
    return "keep-alive" in tokens and "close" not in tokens


def _refuse_line_breaks(parts: tuple[str, ...], what: str) -> None:
    """Raise ValueError if CR, LF or NUL appears in any of ``parts``."""
    for part in parts:
        if any(ch in _LINE_BANNED for ch in part):
            msg = f"CR, LF and NUL are not allowed in a {what} head: {part!r}"
            raise ValueError(msg)


def encode_response_head(status: int, reason: str, headers: list[tuple[str, str]]) -> bytes:
    """Encode a status line and headers, ending with the blank line.

    Raises:
        ValueError: If the status is not from 100 to 599, or CR, LF or NUL
            appears in the reason or any header -- which would let someone
            split one response into two ("response splitting").

    """
    if not _MIN_STATUS <= status <= _MAX_STATUS:
        msg = f"status must be from {_MIN_STATUS} to {_MAX_STATUS}, got {status}"
        raise ValueError(msg)
    _refuse_line_breaks((reason, *(piece for pair in headers for piece in pair)), "response")
    lines = [f"HTTP/1.1 {status} {reason}", *(f"{k}: {v}" for k, v in headers), "", ""]
    return "\r\n".join(lines).encode("latin-1")


def encode_chunk(data: bytes) -> bytes:
    """Frame data as one chunk; empty data gives the terminating chunk."""
    if not data:
        return b"0\r\n\r\n"
    return b"%x\r\n%b\r\n" % (len(data), data)
