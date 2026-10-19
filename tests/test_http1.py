"""Tests for the hardened HTTP/1.1 message format in ``pynet.http1``."""

import pytest

from pynet.errors import HTTPError
from pynet.http1 import (
    KNOWN_METHODS,
    STATUS_REASONS,
    HttpParseError,
    RequestHead,
    content_length,
    encode_chunk,
    encode_response_head,
    header_values,
    parse_request_head,
    request_body_length,
    split_target,
    wants_keep_alive,
)

OK = 200
BAD_REQUEST = 400
LENGTH_REQUIRED = 411
HEADER_TOO_LARGE = 431
NOT_IMPLEMENTED = 501
BAD_VERSION = 505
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
