"""Tests for the hardened HTTP/1.1 message format in ``pynet.http1``."""

import pytest

from pynet.errors import HTTPError
from pynet.http1 import (
    KNOWN_METHODS,
    STATUS_REASONS,
    Chunked,
    HttpParseError,
    Length,
    RequestHead,
    ResponseHead,
    UntilClose,
    content_length,
    decode_chunked,
    encode_chunk,
    encode_request_head,
    encode_response_head,
    header_values,
    parse_chunk_size,
    parse_request_head,
    parse_response_head,
    request_body_length,
    response_body_framing,
    split_target,
    wants_keep_alive,
)

OK = 200
BAD_REQUEST = 400
LENGTH_REQUIRED = 411
HEADER_TOO_LARGE = 431
NOT_IMPLEMENTED = 501
BAD_VERSION = 505
BAD_GATEWAY = 502
NOT_FOUND = 404
NO_CONTENT = 204
NOT_MODIFIED = 304
SWITCHING = 101
TEN = 10
FIVE = 5
TOO_MANY = 101


def head(headers: list[tuple[str, str]], version: str = "HTTP/1.1") -> RequestHead:
    """Build a request head with the given headers."""
    return RequestHead("GET", "/", version, headers)


class TestParseRequestHead:
    """Test parse_request_head."""

    def test_valid_get(self) -> None:
        """Parse a simple GET."""
        result = parse_request_head(b"GET /a?x=1 HTTP/1.1\r\nHost: example\r\nX-A:  b  ")
        assert result == RequestHead(
            "GET", "/a?x=1", "HTTP/1.1", [("Host", "example"), ("X-A", "b")]
        )

    def test_valid_post_http10(self) -> None:
        """Parse a POST on HTTP/1.0 with no headers."""
        result = parse_request_head(b"POST /submit HTTP/1.0")
        assert result.method == "POST"
        assert result.version == "HTTP/1.0"
        assert result.headers == []

    def test_known_methods(self) -> None:
        """Expose the supported methods."""
        assert "GET" in KNOWN_METHODS
        assert "TRACE" not in KNOWN_METHODS

    @pytest.mark.parametrize(
        ("raw", "status"),
        [
            (b"GET / HTTP/2.0", BAD_VERSION),
            (b"GET / HTTP/1.2", BAD_VERSION),
            (b"BREW / HTTP/1.1", NOT_IMPLEMENTED),
            (b"get / HTTP/1.1", NOT_IMPLEMENTED),
            (b"GET /", BAD_REQUEST),
            (b"GET  / HTTP/1.1", BAD_REQUEST),
            (b"GET / FTP/1.1", BAD_REQUEST),
            (b"", BAD_REQUEST),
            (b"GET / HTTP/1.1\r\nHost : x", BAD_REQUEST),
            (b"GET / HTTP/1.1\r\nHost: x\r\n folded", BAD_REQUEST),
            (b"GET / HTTP/1.1\r\nHost: x\r\n\tfolded", BAD_REQUEST),
            (b"GET / HTTP/1.1\r\nnocolon", BAD_REQUEST),
            (b"GET / HTTP/1.1\r\n: empty", BAD_REQUEST),
            (b"GET / HTTP/1.1\r\nBad Name: x", BAD_REQUEST),
            (b"GET /\r HTTP/1.1", BAD_REQUEST),
            (b"GET /a\nb HTTP/1.1", BAD_REQUEST),
            (b"GET /\x00 HTTP/1.1", BAD_REQUEST),
            (b"GET / HTTP/1.1\r\nX-A: one\rtwo", BAD_REQUEST),
            (b"GET / HTTP/1.1\r\nX-A: one\ntwo", BAD_REQUEST),
            (b"GET / HTTP/1.1\r\nX-A: one\x00two", BAD_REQUEST),
        ],
    )
    def test_rejections(self, raw: bytes, status: int) -> None:
        """Map each malformed head to its status."""
        with pytest.raises(HttpParseError) as info:
            parse_request_head(raw)
        assert info.value.status == status

    def test_too_many_headers(self) -> None:
        """Reject 101 headers with 431."""
        lines = [b"GET / HTTP/1.1"] + [b"X-%d: v" % i for i in range(TOO_MANY)]
        with pytest.raises(HttpParseError) as info:
            parse_request_head(b"\r\n".join(lines))
        assert info.value.status == HEADER_TOO_LARGE

    def test_exactly_max_headers_allowed(self) -> None:
        """Accept exactly 100 headers."""
        lines = [b"GET / HTTP/1.1"] + [b"X-%d: v" % i for i in range(TOO_MANY - 1)]
        assert len(parse_request_head(b"\r\n".join(lines)).headers) == TOO_MANY - 1


class TestRequestBodyLength:
    """Test request_body_length."""

    def test_absent_is_zero(self) -> None:
        """Return zero without Content-Length."""
        assert request_body_length(head([])) == 0

    def test_single_value(self) -> None:
        """Read a Content-Length."""
        assert request_body_length(head([("content-length", "5")])) == FIVE

    def test_duplicate_equal_values(self) -> None:
        """Accept repeated equal values."""
        assert request_body_length(head([("Content-Length", "5"), ("Content-Length", "5")])) == FIVE

    def test_eighteen_digits_parse(self) -> None:
        """Accept the longest allowed Content-Length."""
        assert request_body_length(head([("Content-Length", "9" * 18)])) == int("9" * 18)

    def test_comma_list_equal_values(self) -> None:
        """Accept a comma list of equal values."""
        assert request_body_length(head([("Content-Length", "5, 5")])) == FIVE

    @pytest.mark.parametrize(
        "values",
        [["5", "6"], ["9" * 5000], ["1" * 19], ["-1"], ["abc"], [""], ["+5"], ["5 5"]],
    )
    def test_bad_values(self, values: list[str]) -> None:
        """Reject conflicting or non-digit values with 400."""
        headers = [("Content-Length", v) for v in values]
        with pytest.raises(HttpParseError) as info:
            request_body_length(head(headers))
        assert info.value.status == BAD_REQUEST

    def test_blank_lookalike_padding_is_400(self) -> None:
        """Reject ``0`` padded with a vertical tab: only spaces and tabs are padding."""
        # Found in review; the Content-Length property shrinks to this input.
        with pytest.raises(HttpParseError) as info:
            request_body_length(head([("Content-Length", "0\x0b")]))
        assert info.value.status == BAD_REQUEST

    def test_te_and_cl_is_400(self) -> None:
        """Reject both framings with 400."""
        headers = [("Content-Length", "5"), ("Transfer-Encoding", "chunked")]
        with pytest.raises(HttpParseError) as info:
            request_body_length(head(headers))
        assert info.value.status == BAD_REQUEST

    def test_te_alone_is_411(self) -> None:
        """Reject Transfer-Encoding alone with 411."""
        with pytest.raises(HttpParseError) as info:
            request_body_length(head([("Transfer-Encoding", "chunked")]))
        assert info.value.status == LENGTH_REQUIRED


class TestSplitTarget:
    """Test split_target."""

    def test_path_and_query(self) -> None:
        """Decode the path and parse the query."""
        assert split_target("/a%20b?x=1&x=2&y=") == (
            "/a b",
            [("x", "1"), ("x", "2"), ("y", "")],
        )

    def test_plus_kept_in_path(self) -> None:
        """Keep a plus sign in the path."""
        assert split_target("/a+b") == ("/a+b", [])

    @pytest.mark.parametrize("target", ["/%ff", "a", "", "*"])
    def test_rejections(self, target: str) -> None:
        """Reject bad encodings and non-origin targets."""
        with pytest.raises(HttpParseError) as info:
            split_target(target)
        assert info.value.status == BAD_REQUEST


class TestKeepAlive:
    """Test wants_keep_alive."""

    @pytest.mark.parametrize(
        ("version", "headers", "expected"),
        [
            ("HTTP/1.1", [], True),
            ("HTTP/1.1", [("Connection", "close")], False),
            ("HTTP/1.1", [("connection", "Keep-Alive, CLOSE")], False),
            ("HTTP/1.1", [("Connection", "keep-alive")], True),
            ("HTTP/1.0", [], False),
            ("HTTP/1.0", [("Connection", "keep-alive")], True),
            ("HTTP/1.0", [("Connection", "Upgrade, Keep-Alive")], True),
            ("HTTP/1.0", [("Connection", "close")], False),
            # Only spaces and tabs are padding, as in Content-Length.
            ("HTTP/1.0", [("Connection", "keep-alive\x0b")], False),
        ],
    )
    def test_table(self, version: str, headers: list[tuple[str, str]], expected: bool) -> None:
        """Decide persistence by version and Connection tokens."""
        assert wants_keep_alive(head(headers, version)) is expected


class TestEncoding:
    """Test response encoding helpers."""

    def test_chunk(self) -> None:
        """Frame a chunk."""
        assert encode_chunk(b"hi") == b"2\r\nhi\r\n"

    def test_final_chunk(self) -> None:
        """Frame the terminating chunk."""
        assert encode_chunk(b"") == b"0\r\n\r\n"

    def test_large_chunk_hex(self) -> None:
        """Use hexadecimal sizes."""
        assert encode_chunk(b"x" * 255).startswith(b"ff\r\n")

    def test_response_head(self) -> None:
        """Encode status line and headers."""
        data = encode_response_head(200, "OK", [("Content-Length", "2")])
        assert data == b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\n"

    @pytest.mark.parametrize(
        ("reason", "headers"),
        [
            ("OK\r\nX-Evil: 1", []),
            ("OK", [("X-A", "one\r\nX-Evil: 1")]),
            ("OK", [("X-A", "one\ntwo")]),
            ("OK", [("X-A", "one\x00two")]),
            ("OK", [("X-A\r\nX-Evil", "1")]),
        ],
    )
    def test_response_head_refuses_splitting(
        self, reason: str, headers: list[tuple[str, str]]
    ) -> None:
        """Refuse CR, LF and NUL anywhere in the head (response splitting)."""
        with pytest.raises(ValueError, match="CR, LF"):
            encode_response_head(OK, reason, headers)

    @pytest.mark.parametrize("status", [99, 600, -1])
    def test_response_head_refuses_odd_status(self, status: int) -> None:
        """Refuse a status that is not three digits from 100 to 599."""
        with pytest.raises(ValueError, match="status"):
            encode_response_head(status, "Odd", [])

    def test_status_reasons(self) -> None:
        """Cover every framework status."""
        needed = {200, 204, 301, 302, 303, 304, 400, 401, 403, 404, 405, 408, 411}
        needed |= {413, 415, 429, 431, 500, 501, 503, 505}
        assert needed <= set(STATUS_REASONS)
        assert STATUS_REASONS[404] == "Not Found"


class TestContentLength:
    """Test content_length, the one plain-digit rule for Content-Length."""

    def test_absent_is_none(self) -> None:
        """Return None when there is no Content-Length."""
        assert content_length([]) is None

    def test_eighteen_digits_and_comma_list(self) -> None:
        """Accept a comma list and repeats that agree."""
        assert content_length(["5, 5", "5"]) == FIVE

    @pytest.mark.parametrize(
        "values", [["1" * 19], ["+3"], ["1_0"], ["\u00b2"], ["0\x0b"], ["5", "6"], ["5, 6"]]
    )
    def test_refused_with_400(self, values: list[str]) -> None:
        """Refuse values that are not plain digits or that disagree."""
        with pytest.raises(HttpParseError) as info:
            content_length(values)
        assert info.value.status == BAD_REQUEST


def test_http_parse_error_is_an_http_error() -> None:
    """Make HttpParseError an HTTPError that carries a status."""
    assert issubclass(HttpParseError, HTTPError)
    assert HttpParseError(BAD_REQUEST, "x").status == BAD_REQUEST


def test_status_reasons_cover_the_series() -> None:
    """Hold the reasons the client, the handshake and PyWeb all need."""
    assert STATUS_REASONS[101] == "Switching Protocols"
    assert STATUS_REASONS[201] == "Created"
    assert STATUS_REASONS[413] == "Content Too Large"
    assert STATUS_REASONS[502] == "Bad Gateway"


def test_header_values_ignores_case() -> None:
    """Find every value of a header whatever the case of its name."""
    assert header_values([("X-A", "1"), ("x-a", "2"), ("B", "3")], "x-A") == ["1", "2"]


class TestParseResponseHead:
    """Test parse_response_head."""

    def test_valid(self) -> None:
        """Parse a status line and trim only spaces and tabs from values."""
        assert parse_response_head(b"HTTP/1.1 404 Not Found\r\nX-A:  b ") == ResponseHead(
            "HTTP/1.1", NOT_FOUND, "Not Found", [("X-A", "b")]
        )

    def test_reason_may_be_missing(self) -> None:
        """Accept a status line with no reason phrase."""
        assert parse_response_head(b"HTTP/1.1 204").reason == ""

    def test_reason_may_hold_spaces_and_be_empty(self) -> None:
        """Keep every word of the reason, and allow an empty one after the space."""
        assert parse_response_head(b"HTTP/1.0 200 All  Good").reason == "All  Good"
        assert parse_response_head(b"HTTP/1.1 200 ").reason == ""

    def test_too_many_headers(self) -> None:
        """Refuse more headers than allowed with 502."""
        lines = [b"HTTP/1.1 200 OK"] + [b"X-%d: v" % i for i in range(TOO_MANY)]
        with pytest.raises(HttpParseError, match="too many headers") as info:
            parse_response_head(b"\r\n".join(lines))
        assert info.value.status == BAD_GATEWAY

    @pytest.mark.parametrize(
        "raw",
        [
            b"HTTP/1.1 200 OK\nX: a",
            b"HTTP/1.1 200 OK\r\n folded",
            b"HTTP/1.1 200 OK\r\nBad Name: x",
            b"HTTP/1.1 20 OK",
            b"HTTP/1.1 2000 OK",
            b"HTTP/1.1 099 OK",
            b"HTTP/1.1 600 OK",
            b"HTTP/1.1 +20 OK",
            b"HTTP/1.1 abc OK",
            b"HTTP/2.0 200 OK",
            b"GARBAGE",
            b"",
            b"HTTP/1.1 200 OK\r\nX: a\x00b",
        ],
    )
    def test_refused_with_502(self, raw: bytes) -> None:
        """Refuse every malformed response head with 502."""
        with pytest.raises(HttpParseError) as info:
            parse_response_head(raw)
        assert info.value.status == BAD_GATEWAY


def response(status: int, headers: list[tuple[str, str]]) -> ResponseHead:
    """Build a response head with the given status and headers."""
    return ResponseHead("HTTP/1.1", status, "", headers)


class TestResponseFraming:
    """Test response_body_framing."""

    @pytest.mark.parametrize(
        ("status", "headers", "method", "expected"),
        [
            (OK, [("Content-Length", "5")], "GET", Length(FIVE)),
            (OK, [("Transfer-Encoding", "Chunked")], "GET", Chunked()),
            (OK, [], "GET", UntilClose()),
            (OK, [("Content-Length", "5")], "HEAD", Length(0)),
            (NO_CONTENT, [("Content-Length", "5")], "GET", Length(0)),
            (NOT_MODIFIED, [("Content-Length", "5")], "GET", Length(0)),
            (SWITCHING, [], "GET", Length(0)),
        ],
    )
    def test_table(
        self,
        status: int,
        headers: list[tuple[str, str]],
        method: str,
        expected: Length | Chunked | UntilClose,
    ) -> None:
        """Pick the framing from the status, the headers and the request method."""
        assert response_body_framing(response(status, headers), request_method=method) == expected

    @pytest.mark.parametrize(
        "headers",
        [
            [("Content-Length", "5"), ("Transfer-Encoding", "chunked")],
            [("Transfer-Encoding", "gzip, chunked")],
            [("Content-Length", "5, 6")],
            [("Content-Length", "-1")],
        ],
    )
    def test_refused_with_502(self, headers: list[tuple[str, str]]) -> None:
        """Refuse ambiguous or unsupported framing with 502."""
        with pytest.raises(HttpParseError) as info:
            response_body_framing(response(OK, headers), request_method="GET")
        assert info.value.status == BAD_GATEWAY


class TestDecodeChunked:
    """Test parse_chunk_size and decode_chunked."""

    def test_extensions_upper_hex_and_trailers(self) -> None:
        """Ignore extensions and trailers and read upper-case hex."""
        body = b"5;n=v\r\nhello\r\nA\r\n0123456789\r\n0\r\nX-T: a\r\n\r\n"
        assert decode_chunked(body) == b"hello0123456789"

    def test_chunk_size(self) -> None:
        """Read a size padded before its extension."""
        assert parse_chunk_size(b"a ;x=y") == TEN
        assert parse_chunk_size(b"a\t") == TEN

    @pytest.mark.parametrize(
        "body",
        [
            b"zz\r\nhi\r\n0\r\n\r\n",
            b"-6\r\n",
            b"0x3\r\nabc\r\n0\r\n\r\n",
            b"5\r\nhel",
            b"2\r\nhiXX0\r\n\r\n",
            b"2\r\nhi\r\n",
            b"1" * 17 + b"\r\n",
            b"5;\nx\r\nhello\r\n0\r\n\r\n",
            b"5;a\rb\r\nhello\r\n0\r\n\r\n",
            b"5;\x00\r\nhello\r\n0\r\n\r\n",
            b" 5\r\nhello\r\n0\r\n\r\n",
            b"5\r\nhello\r\n0\r\nX: a\nY: b\r\n\r\n",
            b"5\r\nhello\r\n0\r\nX: a\rb\r\n\r\n",
            b"5\r\nhello\r\n0\r\nX: \x00\r\n\r\n",
        ],
    )
    def test_refused_with_502(self, body: bytes) -> None:
        """Refuse bad sizes, truncated chunks and a missing final chunk."""
        with pytest.raises(HttpParseError, match="chunk") as info:
            decode_chunked(body)
        assert info.value.status == BAD_GATEWAY


class TestEncodeRequestHead:
    """Test encode_request_head."""

    def test_bytes(self) -> None:
        """Write the request line, the headers and the blank line."""
        assert (
            encode_request_head("GET", "/a?b=1", [("Host", "x")])
            == b"GET /a?b=1 HTTP/1.1\r\nHost: x\r\n\r\n"
        )

    @pytest.mark.parametrize(
        ("method", "target", "headers"),
        [
            ("GET", "/a b", []),
            ("GET", "", []),
            ("G ET", "/", []),
            ("GET", "/\r\n", []),
            ("GET", "/", [("X", "a\r\nEvil: 1")]),
            ("GET", "/", [("X\n", "a")]),
            ("GET", "/", [("X", "a\x00")]),
            ("GET", "/", [("Bad Name", "x")]),
            ("GET", "/", [("Host: evil", "x")]),
            ("GET", "/", [("Content-Length ", "5")]),
            ("GET", "/", [("", "x")]),
            ("GET", "/a\tb", []),
            ("GET", "/a\x01b", []),
            ("GET", "/a\x7fb", []),
        ],
    )
    def test_refuses_splitting(
        self, method: str, target: str, headers: list[tuple[str, str]]
    ) -> None:
        """Refuse anything that could split one request into two."""
        with pytest.raises(ValueError, match=r"\S"):
            encode_request_head(method, target, headers)

    @pytest.mark.parametrize("version", ["", "HTTP/1.1 X", "HTTP/2.0", "http/1.1"])
    def test_refuses_odd_versions(self, version: str) -> None:
        """Refuse a version that is not HTTP/1.0 or HTTP/1.1."""
        with pytest.raises(ValueError, match="version"):
            encode_request_head("GET", "/", [], version=version)

    def test_http_10(self) -> None:
        """Write an HTTP/1.0 request line when asked."""
        assert encode_request_head("GET", "/", [], version="HTTP/1.0") == b"GET / HTTP/1.0\r\n\r\n"


@pytest.mark.parametrize("name", ["Bad Name", "Host: evil", "Content-Length ", ""])
def test_response_head_refuses_odd_header_names(name: str) -> None:
    """Refuse a header name our own parser would refuse."""
    with pytest.raises(ValueError, match="header name"):
        encode_response_head(OK, "OK", [(name, "x")])
