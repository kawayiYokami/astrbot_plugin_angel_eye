"""Synthetic regressions; no QQ sends, downloads, providers or real messages."""

import sys
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[1]
package = ModuleType("_angel_eye_under_test")
package.__path__ = [str(ROOT)]
package.__package__ = "_angel_eye_under_test"
sys.modules[package.__name__] = package

import json
import unittest

from _angel_eye_under_test.core.formatter import format_unified_message
from _angel_eye_under_test.core.rich_message import extract_json_card, extract_rich_segments, extract_xml_card, format_rich_segment, public_url
from _angel_eye_under_test.services.history_repository import HistoryRepository
from _angel_eye_under_test.services.rich_content_service import RichContentResolver


def card():
    return {"app": "com.tencent.miniapp.lua", "prompt": "[分享]空间说说", "meta": {"miniapp": {
        "title": "测试卡片标题", "source": "空间", "preview": "https://cdn.example.org/p.png?signature=keep&n=1",
        "legacyUrl": "https://example.org/story?id=7", "pcJumpUrl": "https://example.org/story?id=7",
        "jumpUrl": "mqqapi://private-launch", "sourcelogo": "https://example.org/logo.png"}},
        "config": {"token": "PRIVATE_CONFIG_SECRET"}, "extra": {"password": "PRIVATE_EXTRA_SECRET"}}


def segment(kind, **data):
    return {"type": kind, "data": data}


class FakeBot:
    def __init__(self, fail=False):
        self.api = self
        self.calls = []
        self.fail = fail

    async def call_action(self, action, **params):
        self.calls.append((action, params))
        if self.fail:
            raise RuntimeError("synthetic unavailable")
        return {"messages": [{"message": [segment("text", text="转发里的真实文字"), segment("json", data=json.dumps(card()))]}]}


class RenderingTests(unittest.TestCase):
    def test_miniapp_preserves_shared_content_and_queries(self):
        text = extract_json_card(card())
        for expected in ("测试卡片标题", "https://example.org/story?id=7", "https://cdn.example.org/p.png?n=1"):
            self.assertIn(expected, text)
        self.assertEqual(text.count("https://example.org/story?id=7"), 1)
        for secret in ("PRIVATE_CONFIG_SECRET", "PRIVATE_EXTRA_SECRET", "mqqapi://", "logo.png"):
            self.assertNotIn(secret, text)

    def test_json_string_and_wrapper(self):
        self.assertIn("测试卡片标题", extract_json_card({"data": json.dumps(card())}))

    def test_malformed_and_oversized_cards_are_explicit(self):
        self.assertIn("格式无效", extract_json_card("not JSON"))
        self.assertIn("过长", extract_json_card("x" * 140000))
        self.assertLess(len(extract_json_card({"text": "x" * 100000})), 13000)

    def test_news_and_detail_cards(self):
        for meta in ({"news": [{"title": "新闻标题", "desc": "新闻内容", "url": "https://example.org/news"}]}, {"detail_1": {"title": "新闻标题", "qqdocurl": "https://example.org/news"}}):
            self.assertIn("新闻标题", extract_json_card({"meta": meta}))

    def test_nonpublic_urls_and_paths_are_not_exposed(self):
        for value in ("file:///etc/passwd", "http://127.0.0.1/x", "http://[::1]/x", "http://10.0.0.1/x", "http://localhost/x", "http://service.internal/x", "https://user:pass@example.org/x", "http://2130706433/x", "javascript:alert(1)", "https://example.org/\nattack"):
            self.assertEqual(public_url(value), "", value)
        self.assertEqual(public_url("https://example.org/i?a=1&amp;b=2"), "https://example.org/i?a=1&b=2")

    def test_xml_title_links_and_no_entities(self):
        text = extract_xml_card({'data': '<msg url="https://example.org/page"><item><title>XML标题</title><summary>摘要</summary><picture cover="https://example.org/p.png"/></item></msg>'})
        self.assertIn("XML标题", text)
        self.assertIn("https://example.org/p.png", text)
        text = extract_xml_card('<!DOCTYPE foo [<!ENTITY x SYSTEM "file:///etc/passwd">]><msg>&x;</msg>')
        self.assertIn("未解析", text)
        self.assertNotIn("file:///", text)

    def test_markdown_content_shapes(self):
        for data in ({"content": "**标题** 正文"}, {"markdown": "**标题** 正文"}, {"markdown": {"content": "**标题** 正文"}}):
            self.assertIn("正文", format_rich_segment({"type": "markdown", "data": data}))

    def test_file_name_size_and_reference(self):
        text = format_rich_segment(segment("file", name="notes.pdf", size="1234", url="https://example.org/notes.pdf"))
        for expected in ("notes.pdf", "1234", "https://example.org/notes.pdf"):
            self.assertIn(expected, text)
        self.assertNotIn("/etc/", format_rich_segment(segment("file", file="/etc/passwd", url="file:///etc/passwd")))

    def test_media_resources_do_not_fabricate_transcripts(self):
        for kind in ("image", "record", "video"):
            text = format_rich_segment(segment(kind, url="https://example.org/media", duration=3, summary="附带摘要"))
            self.assertIn("https://example.org/media", text)
            self.assertNotIn("识别结果", text)
        self.assertIn("未提供", format_rich_segment(segment("record", file="/private/local.amr")))

    def test_inline_forward_nodes_and_depth_limit(self):
        node = segment("node", content=[segment("text", text="转发正文")])
        text = format_rich_segment(segment("forward", content=[node]))
        self.assertIn("转发正文", text)
        deep = segment("forward", content=[node])
        for _ in range(7):
            deep = segment("forward", content=[{"message": [deep]}])
        self.assertIn("深度上限", format_rich_segment(deep))

    def test_unknown_type_preserves_explicit_text_only(self):
        text = format_rich_segment(segment("custom", text="可读文字", token="PRIVATE_CONFIG_SECRET"))
        self.assertIn("可读文字", text)
        self.assertNotIn("PRIVATE_CONFIG_SECRET", text)

    def test_formatter_shows_card_without_message_id(self):
        msg = {"sender": {"user_id": 42, "nickname": "测试"}, "message_id": -77, "message": [segment("json", data=json.dumps(card()))]}
        text = format_unified_message(msg)
        self.assertIn("测试卡片标题", text)
        self.assertNotIn("消息ID:-77", text)
        self.assertNotIn("[json]", text)

    def test_search_index_includes_card_and_complete_plain_text(self):
        text = "正文" * 8000
        msg = {"message": [segment("text", text=text), segment("json", data=card())]}
        search = HistoryRepository._build_search_text(msg)
        self.assertIn(text, search)
        self.assertIn("测试卡片标题", search)
        self.assertNotIn("PRIVATE_CONFIG_SECRET", search)


class AsyncTests(unittest.IsolatedAsyncioTestCase):
    async def test_forward_resolves_and_caches_read_only_action(self):
        resolver, bot = RichContentResolver(), FakeBot()
        chain = [segment("forward", id="sample-resource")]
        result = await resolver.enrich_chain(bot, chain, scope="A")
        self.assertIn("转发里的真实文字", extract_rich_segments(result))
        self.assertNotIn("content", chain[0]["data"])
        await resolver.enrich_chain(bot, chain, scope="A")
        self.assertEqual(len(bot.calls), 1)
        self.assertEqual(bot.calls[0][0], "get_forward_msg")

    async def test_forward_cache_does_not_cross_scopes_or_clients(self):
        resolver, bot = RichContentResolver(), FakeBot()
        chain = [segment("forward", id="sample-resource")]
        await resolver.enrich_chain(bot, chain, scope="A")
        await resolver.enrich_chain(bot, chain, scope="B")
        other = FakeBot()
        await resolver.enrich_chain(other, chain, scope="A")
        self.assertEqual((len(bot.calls), len(other.calls)), (2, 1))

    async def test_forward_call_budget_and_explicit_failures(self):
        bot, resolver = FakeBot(fail=True), RichContentResolver()
        result = await resolver.enrich_chain(bot, [segment("forward", id=str(i)) for i in range(7)], scope="A")
        self.assertEqual(len(bot.calls), 3)
        text = extract_rich_segments(result)
        self.assertIn("读取失败", text)
        self.assertIn("读取上限", text)

    async def test_resolver_retains_ordinary_segments_after_budget_window(self):
        chain = [segment("text", text=str(i)) for i in range(100)]
        result = await RichContentResolver().enrich_chain(FakeBot(), chain, scope="A")
        self.assertEqual(result, chain)

    async def test_malformed_forward_payload_does_not_crash(self):
        result = await RichContentResolver().enrich_chain(FakeBot(), [{"type": "forward", "data": "bad"}], scope="A")
        self.assertEqual(len(result), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
