"""HTTP client -- writing and mailing letters to web servers.

An HTTP client builds a request, sends it to a server over a TCP
socket, and reads the response. This is what happens every time your
browser visits a webpage.

The client is strict on purpose. It writes and reads every message
through ``pynet.http1``, the shared sorting room, so it refuses what a
careless (or hostile) server sends: replies whose lines end in a bare
LF, Content-Length values that disagree, Content-Length together with
Transfer-Encoding, and header names with spaces in them. Each of those
is a way for two programs to disagree about where a message ends.
"""

import socket
from urllib.parse import quote, urlencode

from pynet.errors import HTTPError, HttpParseError, NetConnectionError
from pynet.http1 import (
    MAX_INTERIM_REPLIES,
    Chunked,
    Length,
    ResponseHead,
    decode_chunked,
    encode_request_head,
    is_interim,
    parse_response_head,
    response_body_framing,
)
from pynet.url import URL, parse_url

BUFFER_SIZE = 4096
_BAD_GATEWAY = 502
_PATH_SAFE = "/%:@!$&'()*+,;=-._~"


class Response:
    """An HTTP response received from a server.

    Args:
        status: The HTTP status code (e.g., 200).
        headers: Response headers as a dict.
        body: The response body as a string.

    """

    __slots__ = ("body", "headers", "status")

    def __init__(self, status: int, headers: dict[str, str], body: str) -> None:
        """Create a response."""
        self.status = status
        self.headers = headers
        self.body = body


def get(url: str, headers: dict[str, str] | None = None) -> Response:
    """Send an HTTP GET request.

    Args:
        url: The URL to request.
        headers: Optional extra headers.

    Returns:
        The server's response.

    """
    return _request("GET", url, headers=headers)


def post(url: str, body: str = "", headers: dict[str, str] | None = None) -> Response:
    """Send an HTTP POST request.

    Args:
        url: The URL to send to.
        body: The request body.
        headers: Optional extra headers.

    Returns:
        The server's response.

    """
    return _request("POST", url, body=body, headers=headers)


def _request_target(parsed: URL) -> str:
    """Build the request target -- the path plus any query string.

    Like writing the full room number on an envelope: "/users" alone
    reaches the wrong desk, so we tack the "?page=2" back on to land
    exactly where the caller asked.

    Args:
        parsed: The parsed URL whose path and query we combine.

    Returns:
        The percent-encoded path, followed by "?" and the url-encoded
        query if present.

    """
    # A request line is ASCII, so anything else in the path is written as
    # UTF-8 percent escapes ("/café" -> "/caf%C3%A9"), the way a server
    # reads it back. Existing escapes and the URL's own punctuation stay.
    path = quote(parsed.path, safe=_PATH_SAFE)
    if parsed.query:
        return f"{path}?{urlencode(parsed.query)}"
    return path


def _request(
    method: str,
    url: str,
    body: str = "",
    headers: dict[str, str] | None = None,
) -> Response:
    """Build and send an HTTP request, return the response.

    Args:
        method: The HTTP method (GET, POST, etc.).
        url: The URL to request.
        body: The request body (for POST).
        headers: Extra headers to include.

    Returns:
        The parsed response.

    Raises:
        NetConnectionError: If the connection fails, or if the URL uses
            https:// (this from-scratch client speaks plain HTTP only).
        ValueError: If a header would break the request head (CR, LF or
            NUL, or a name that is not token characters), or a header
            value holds a character latin-1 can't write (that is a
            ``UnicodeEncodeError``, a kind of ``ValueError``). Either is a
            bug in the caller, so it is raised before anything is sent.

    """
    parsed = parse_url(url)
    if parsed.scheme == "https":
        msg = (
            "HTTPS is not supported: PyNet's HTTP client speaks plain, "
            "unencrypted HTTP only. Use an http:// URL. (Wrapping the socket "
            "in TLS is a great exercise to try yourself -- see pynet.tls.)"
        )
        raise NetConnectionError(msg)
    all_headers = {
        "Host": parsed.host,
        "Connection": "close",
        "User-Agent": "PyNet/1.0",
    }
    if headers:
        all_headers.update(headers)
    if body:
        all_headers["Content-Length"] = str(len(body.encode("utf-8")))

    # Build the raw HTTP request with the strict encoder, which refuses
    # anything that could split it into two requests.
    head = encode_request_head(method, _request_target(parsed), list(all_headers.items()))
    raw_request = head + body.encode("utf-8")

    # Send it over a TCP socket.
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(10.0)
            sock.connect((parsed.host, parsed.port))
            sock.sendall(raw_request)

            # Read the full response.
            chunks: list[bytes] = []
            while True:
                chunk = sock.recv(BUFFER_SIZE)
                if not chunk:
                    break
                chunks.append(chunk)
    except (OSError, TimeoutError) as exc:
        msg = f"Connection to {parsed.host}:{parsed.port} failed: {exc}"
        raise NetConnectionError(msg) from exc

    return _parse_response(b"".join(chunks), request_method=method)


def _final_head(raw: bytes) -> tuple[ResponseHead, bytes]:
    """Parse response heads until one is not an interim 1xx reply; return it and the rest."""
    for _ in range(MAX_INTERIM_REPLIES + 1):
        head_bytes, separator, raw = raw.partition(b"\r\n\r\n")
        if not separator:
            raise HttpParseError(_BAD_GATEWAY, "Response head never ended (no blank line)")
        head = parse_response_head(head_bytes)
        if not is_interim(head):
            return head, raw
    raise HttpParseError(_BAD_GATEWAY, f"more than {MAX_INTERIM_REPLIES} interim replies")


def _parse_response(raw: bytes, *, request_method: str = "GET") -> Response:
    """Parse a raw HTTP response, byte by byte.

    We work with **bytes**, not text, because the sizes in a response --
    ``Content-Length`` and the chunk sizes -- count bytes. An emoji is one
    letter but four bytes, so counting letters would cut the body short.

    Args:
        raw: The raw HTTP response bytes, exactly as they arrived.
        request_method: The method of the request this answers; a reply
            to ``HEAD`` never has a body.

    Interim replies (``100 Continue``, ``103 Early Hints``: any 1xx but
    101) are skipped, and the real reply after them is returned.

    Returns:
        A parsed Response object.

    Raises:
        HTTPError: If the response is malformed. Format errors are an
            ``HttpParseError`` (a kind of ``HTTPError``) with status 502.

    """
    if not raw.strip():
        msg = "Empty response"
        raise HTTPError(msg)

    head, body = _final_head(raw)

    framing = response_body_framing(head, request_method=request_method)
    if isinstance(framing, Length):
        if len(body) < framing.size:
            msg = f"Response ended early: expected {framing.size} body bytes, got {len(body)}"
            raise HTTPError(msg)
        body = body[: framing.size]
    elif isinstance(framing, Chunked):
        body = decode_chunked(body)
    # Otherwise (UntilClose) the body is simply everything after the head.

    return Response(
        status=head.status,
        headers=dict(head.headers),
        body=body.decode("utf-8", errors="replace"),
    )
