"""Tests for the string-aware JSONC parser.

The headline test is :func:`test_url_with_double_slash_is_preserved`, which is a
direct regression for the legacy ``re.sub(r"//.*$", ...)`` bug that corrupted any
value containing ``//`` (URLs, UNC paths).
"""

import json

import pytest

from backend.core import jsonc


def test_line_comment_removed():
    text = '{\n  "a": 1, // this is a comment\n  "b": 2\n}'
    assert jsonc.loads(text) == {"a": 1, "b": 2}


def test_block_comment_removed():
    text = '{ "a": 1, /* block\n comment */ "b": 2 }'
    assert jsonc.loads(text) == {"a": 1, "b": 2}


def test_url_with_double_slash_is_preserved():
    """Regression: a // inside a string must NOT be treated as a comment."""
    text = '{ "url": "https://example.com/path", "x": 1 }'
    result = jsonc.loads(text)
    assert result["url"] == "https://example.com/path"
    assert result["x"] == 1


def test_url_followed_by_real_comment():
    text = '{ "url": "https://example.com", // trailing comment\n "x": 1 }'
    result = jsonc.loads(text)
    assert result["url"] == "https://example.com"
    assert result["x"] == 1


def test_windows_unc_path_preserved():
    # Backslashes must survive; the //server style also must not be eaten.
    text = r'{ "path": "\\\\server\\share\\data", "url": "file://host/x" }'
    result = jsonc.loads(text)
    assert result["path"] == r"\\server\share\data"
    assert result["url"] == "file://host/x"


def test_block_comment_marker_inside_string_preserved():
    text = '{ "note": "a /* not a comment */ b" }'
    assert jsonc.loads(text)["note"] == "a /* not a comment */ b"


def test_escaped_quote_inside_string():
    text = '{ "q": "she said \\"hi\\" // ok" }'
    assert jsonc.loads(text)["q"] == 'she said "hi" // ok'


def test_trailing_comma_object():
    text = '{ "a": 1, "b": 2, }'
    assert jsonc.loads(text) == {"a": 1, "b": 2}


def test_trailing_comma_array():
    text = '{ "a": [1, 2, 3,] }'
    assert jsonc.loads(text) == {"a": [1, 2, 3]}


def test_trailing_comma_with_comment_between():
    text = '{ "a": [1, 2, // last\n ] }'
    assert jsonc.loads(text) == {"a": [1, 2]}


def test_no_comments_is_plain_json():
    text = '{"a": 1, "b": [1,2,3], "c": {"d": true}}'
    assert jsonc.loads(text) == json.loads(text)


def test_comma_inside_string_not_touched():
    text = '{ "a": "1, 2, 3", "b": 2 }'
    assert jsonc.loads(text) == {"a": "1, 2, 3", "b": 2}


def test_invalid_json_raises():
    with pytest.raises(json.JSONDecodeError):
        jsonc.loads('{ "a": }')
