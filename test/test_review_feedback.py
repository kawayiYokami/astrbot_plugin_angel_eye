"""Synthetic PR feedback regressions; no providers, QQ or remote resources."""

from __future__ import annotations

import copy
import json

import pytest

from astrbot_plugin_angel_eye.core.rich_message import (
    extract_json_card,
    extract_xml_card,
    format_reply_segment,
)
from astrbot_plugin_angel_eye.services.history_repository import HistoryRepository


@pytest.mark.parametrize("value", ["000123", "-000123"])
def test_reply_target_keeps_validated_original_digits(value):
    assert format_reply_segment({"id": value}) == f"[回复消息ID:{value}]"


@pytest.mark.parametrize("query", [
    "id=7&token=SYNTHETIC_SECRET&n=2",
    "id=7&%74oken=SYNTHETIC_SECRET&n=2",
    "id=7&X-Amz-Signature=SYNTHETIC_SECRET&n=2",
    "id=7&api_key=SYNTHETIC_SECRET&n=2",
    "id=7&jwt=SYNTHETIC_SECRET&n=2",
    "id=7&access_key=SYNTHETIC_SECRET&n=2",
    "id=7&%6aWt=SYNTHETIC_SECRET&n=2",
    "id=7&Access-Key=SYNTHETIC_SECRET&n=2",
    "id=7;rkey=SYNTHETIC_SECRET;n=2",
])
def test_json_and_xml_card_links_drop_credential_fields_only(query):
    url = "https://example.org/story?" + query
    card = {"url": url}
    original = copy.deepcopy(card)
    json_text = extract_json_card(card)
    xml_text = extract_xml_card('<msg url="' + url.replace("&", "&amp;") + '"/>')
    for text in (json_text, xml_text):
        assert "SYNTHETIC_SECRET" not in text
        assert "https://example.org/story?" + ("id=7;n=2" if ";" in query else "id=7&n=2") in text
    assert card == original


@pytest.mark.parametrize("fragment,expected", [
    ("token=SYNTHETIC_SECRET&tab=2", "tab=2"),
    ("jwt=SYNTHETIC_SECRET&tab=2", "tab=2"),
    ("/view?access_key=SYNTHETIC_SECRET&tab=2", "/view?tab=2"),
    ("/view?signature=SYNTHETIC_SECRET&tab=2", "/view?tab=2"),
    ("/view?tab=2", "/view?tab=2"),
])
def test_card_fragment_credentials_are_not_sent_as_metadata(fragment, expected):
    text = extract_json_card({"url": "https://example.org/story#" + fragment})
    assert "SYNTHETIC_SECRET" not in text
    assert "https://example.org/story#" + expected in text


@pytest.mark.parametrize("credential_key", ["token", "jwt", "access_key"])
def test_credential_values_are_absent_from_new_keyword_index(tmp_path, credential_key):
    card = {"title": "synthetic card", "url": f"https://example.org/story?id=7&{credential_key}=SYNTHETIC_SECRET"}
    message = {
        "message_id": "101", "time": 100,
        "sender": {"user_id": "200", "nickname": "member"},
        "message": [{"type": "json", "data": {"data": json.dumps(card)}}],
    }
    original = copy.deepcopy(message)
    repo = HistoryRepository(db_path=tmp_path / "synthetic.db")
    try:
        repo.insert_messages("100", [message])
        assert repo.query_messages("100", 90, 110, ["SYNTHETIC_SECRET"], None, 10) == []
        assert len(repo.query_messages("100", 90, 110, ["id=7"], None, 10)) == 1
        assert repo.query_messages("100", 90, 110, None, None, 10) == [original]
    finally:
        repo.close()


@pytest.mark.parametrize("url", [
    "https://example.org/story?x=a;b&n=2",
    "https://example.org/story?x=a;b=2",
    "https://example.org/story#/view?x=a;b",
    "https://example.org/story?x=a%3Bb&n=2",
])
def test_card_links_preserve_noncredential_separators_and_encoding(url):
    assert url in extract_json_card({"url": url})
