# -*- coding: utf-8 -*-
import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from astrbot.api.message_components import At, Plain

from main import PointSystemPlugin


class FakeContext:
    def __init__(self, send_result=True):
        self.send_result = send_result
        self.sent = []

    async def send_message(self, target, chain):
        self.sent.append((target, chain))
        if isinstance(self.send_result, BaseException):
            raise self.send_result
        return self.send_result


class FakeResult:
    def __init__(self, text):
        self.text = text
        self.stopped = False

    def stop_event(self):
        self.stopped = True
        return self


class FakeGroupEvent:
    def __init__(
        self,
        message_str="圣诞快乐！",
        *,
        group_id="10086",
        sender_id="100001",
        sender_name="星野",
        self_id="200001",
        is_at_or_wake_command=False,
        unified_msg_origin=None,
        segments=None,
    ):
        self.message_str = message_str
        self._group_id = group_id
        self._sender_id = sender_id
        self._sender_name = sender_name
        self.is_at_or_wake_command = is_at_or_wake_command
        self._has_send_oper = False
        self.response_handled = False
        self._result = None
        self._stopped = False
        self.send_called = False
        self.plain_result_calls = []
        if unified_msg_origin is None:
            self.unified_msg_origin = (
                f"aiocqhttp:GroupMessage:{group_id}" if group_id else ""
            )
        else:
            self.unified_msg_origin = unified_msg_origin
        if segments is None:
            segments = (
                [At(qq=self_id), Plain(f" {message_str}")]
                if is_at_or_wake_command
                else [Plain(message_str)]
            )
        self.message_obj = SimpleNamespace(
            message=segments,
            message_str=message_str,
            self_id=self_id,
        )

    def get_group_id(self):
        return self._group_id

    def get_sender_id(self):
        return self._sender_id

    def get_sender_name(self):
        return self._sender_name

    def get_self_id(self):
        return self.message_obj.self_id

    def is_stopped(self):
        return self._stopped

    def stop_event(self):
        self._stopped = True

    async def send(self, message):
        self.send_called = True
        self._has_send_oper = True
        self.response_handled = True

    def plain_result(self, text):
        self.plain_result_calls.append(text)
        return FakeResult(text)


def build_plugin(send_result=True, config=None):
    plugin = object.__new__(PointSystemPlugin)
    plugin.context = FakeContext(send_result=send_result)
    plugin.config = config if config is not None else {"points_name": "积分"}
    plugin.data = {
        "version": 13,
        "users": {},
        "groups": {},
    }
    plugin._data_lock = asyncio.Lock()
    plugin._save_data_locked = AsyncMock(return_value=True)
    plugin._schedule_deferred_save = lambda: None
    return plugin


class SpecialRewardNonBlockingTests(unittest.IsolatedAsyncioTestCase):
    async def test_at_bot_special_reward_uses_sideband_and_never_blocks_event(self):
        plugin = build_plugin(send_result=True)
        reward_text = "【圣诞节】…星野获得 25 积分！\n当前共有 882 积分"
        plugin._try_special_date_reward = AsyncMock(return_value=reward_text)
        event = FakeGroupEvent(
            message_str="圣诞快乐！\n新的一年也请多多关照",
            is_at_or_wake_command=True,
        )

        yielded = [
            item async for item in plugin.on_group_message_gain_points(event)
        ]

        self.assertEqual(yielded, [])
        self.assertFalse(event.send_called)
        self.assertEqual(event.plain_result_calls, [])
        self.assertFalse(event._has_send_oper)
        self.assertFalse(event.response_handled)
        self.assertIsNone(event._result)
        self.assertFalse(event.is_stopped())

        self.assertEqual(len(plugin.context.sent), 1)
        target, chain = plugin.context.sent[0]
        self.assertEqual(target, "aiocqhttp:GroupMessage:10086")
        sent_text = "".join(
            getattr(component, "text", "") for component in chain.chain
        )
        self.assertEqual(
            sent_text,
            "【圣诞节】…星野获得 25 积分，当前共有 882 积分。",
        )

    async def test_unwoken_special_reward_also_uses_sideband_on_active_platform(self):
        plugin = build_plugin(send_result=True)
        reward_text = "【圣诞节】…如果风吹过夏夜，云朵就会慢慢散开获得 25 积分，当前共有 92 积分。"
        plugin._try_special_date_reward = AsyncMock(return_value=reward_text)
        event = FakeGroupEvent(
            message_str="圣诞快乐大家",
            sender_name="如果风吹过夏夜，云朵就会慢慢散开",
            is_at_or_wake_command=False,
        )

        yielded = [
            item async for item in plugin.on_group_message_gain_points(event)
        ]

        self.assertEqual(yielded, [])
        self.assertFalse(event._has_send_oper)
        self.assertFalse(event.response_handled)
        self.assertFalse(event.is_stopped())
        self.assertEqual(len(plugin.context.sent), 1)

    async def test_passive_only_fallback_yields_when_not_woken_and_send_returns_false(
        self,
    ):
        plugin = build_plugin(send_result=False)
        reward_text = "【圣诞节】星野获得 25 积分，当前共有 882 积分"
        plugin._try_special_date_reward = AsyncMock(return_value=reward_text)
        event = FakeGroupEvent(
            message_str="圣诞快乐哦",
            is_at_or_wake_command=False,
        )

        yielded = [
            item async for item in plugin.on_group_message_gain_points(event)
        ]

        self.assertEqual(len(plugin.context.sent), 1)
        self.assertEqual(len(yielded), 1)
        self.assertEqual(
            yielded[0].text,
            "【圣诞节】星野获得 25 积分，当前共有 882 积分。",
        )
        self.assertFalse(event.is_stopped())

    async def test_passive_only_fallback_yields_when_not_woken_and_send_raises(self):
        plugin = build_plugin(
            send_result=RuntimeError("qq_official does not support send_message")
        )
        reward_text = "【圣诞节】星野获得 25 积分"
        plugin._try_special_date_reward = AsyncMock(return_value=reward_text)
        event = FakeGroupEvent(
            message_str="圣诞快乐",
            is_at_or_wake_command=False,
        )

        yielded = [
            item async for item in plugin.on_group_message_gain_points(event)
        ]

        self.assertEqual(len(plugin.context.sent), 1)
        self.assertEqual(len(yielded), 1)
        self.assertEqual(yielded[0].text, "【圣诞节】星野获得 25 积分。")
        self.assertFalse(event.is_stopped())

    async def test_passive_only_never_swallows_wake_command_when_send_fails_or_raises(
        self,
    ):
        for send_result in (False, RuntimeError("transport unavailable")):
            with self.subTest(send_result=type(send_result).__name__):
                plugin = build_plugin(send_result=send_result)
                plugin._try_special_date_reward = AsyncMock(
                    return_value="【圣诞节】星野获得 25 积分"
                )
                event = FakeGroupEvent(
                    message_str="圣诞快乐！",
                    is_at_or_wake_command=True,
                )

                yielded = [
                    item async for item in plugin.on_group_message_gain_points(event)
                ]

                self.assertEqual(yielded, [])
                self.assertEqual(event.plain_result_calls, [])
                self.assertFalse(event.send_called)
                self.assertFalse(event._has_send_oper)
                self.assertFalse(event.response_handled)
                self.assertIsNone(event._result)
                self.assertFalse(event.is_stopped())

    async def test_empty_target_skips_send_message_and_respects_wake_guard(self):
        plugin = build_plugin(send_result=True)
        plugin._try_special_date_reward = AsyncMock(
            return_value="【圣诞节】星野获得 25 积分"
        )

        unwoken_event = FakeGroupEvent(
            message_str="圣诞快乐",
            is_at_or_wake_command=False,
            unified_msg_origin="   ",
        )
        unwoken_yielded = [
            item async for item in plugin.on_group_message_gain_points(unwoken_event)
        ]
        self.assertEqual(plugin.context.sent, [])
        self.assertEqual(len(unwoken_yielded), 1)
        self.assertEqual(unwoken_yielded[0].text, "【圣诞节】星野获得 25 积分。")

        woken_event = FakeGroupEvent(
            message_str="圣诞快乐",
            is_at_or_wake_command=True,
            unified_msg_origin="",
        )
        woken_yielded = [
            item async for item in plugin.on_group_message_gain_points(woken_event)
        ]
        self.assertEqual(plugin.context.sent, [])
        self.assertEqual(woken_yielded, [])
        self.assertFalse(woken_event._has_send_oper)
        self.assertFalse(woken_event.response_handled)
        self.assertFalse(woken_event.is_stopped())

    async def test_silent_special_reward_emits_nothing(self):
        plugin = build_plugin(send_result=True)
        plugin._try_special_date_reward = AsyncMock(return_value="")
        event = FakeGroupEvent(message_str="圣诞快乐", is_at_or_wake_command=False)

        yielded = [
            item async for item in plugin.on_group_message_gain_points(event)
        ]

        self.assertEqual(yielded, [])
        self.assertEqual(plugin.context.sent, [])
        self.assertFalse(event.is_stopped())

    async def test_send_passive_group_notice_handles_missing_context_and_empty_text(
        self,
    ):
        plugin = build_plugin(send_result=True)
        event = FakeGroupEvent(message_str="圣诞快乐")

        self.assertFalse(await plugin._send_passive_group_notice(event, "   "))
        self.assertEqual(plugin.context.sent, [])

        plugin.context = None
        self.assertFalse(
            await plugin._send_passive_group_notice(event, "【圣诞节】获得 25 积分")
        )

    async def test_exact_match_sign_in_quick_action_still_stops_and_yields(self):
        plugin = build_plugin(
            send_result=True,
            config={
                "points_name": "积分",
                "sign_in_settings": {"triggers": ["签到"]},
            },
        )

        async def fake_sign_in(ev):
            yield ev.plain_result("签到成功")

        plugin._handle_sign_in = fake_sign_in
        event = FakeGroupEvent(message_str="签到", is_at_or_wake_command=False)

        yielded = [
            item async for item in plugin.on_group_message_gain_points(event)
        ]

        self.assertTrue(event.is_stopped())
        self.assertEqual(len(yielded), 1)
        self.assertTrue(yielded[0].stopped)
        self.assertEqual(yielded[0].text, "签到成功")
        self.assertEqual(plugin.context.sent, [])

    async def test_exact_match_birthday_sign_in_still_stops_and_yields(self):
        plugin = build_plugin(send_result=True)
        plugin._try_birthday_sign_in = AsyncMock(return_value="生日快乐，奖励已到账")
        event = FakeGroupEvent(message_str="生日签到", is_at_or_wake_command=False)

        yielded = [
            item async for item in plugin.on_group_message_gain_points(event)
        ]

        self.assertTrue(event.is_stopped())
        self.assertEqual(len(yielded), 1)
        self.assertTrue(yielded[0].stopped)
        self.assertEqual(yielded[0].text, "生日快乐，奖励已到账。")
        self.assertEqual(plugin.context.sent, [])


class SafeReplyNameTests(unittest.TestCase):
    def setUp(self):
        self.plugin = object.__new__(PointSystemPlugin)

    def test_empty_or_invalid_names_return_default(self):
        for raw_name in (None, "", "   ", "未知用户", "unknown"):
            with self.subTest(raw_name=raw_name):
                self.assertEqual(self.plugin._safe_reply_name(raw_name), "你")

    def test_preserves_13_to_24_char_nicknames_without_mid_word_truncation(self):
        cases = [
            "青岚旅行者-星尘Echo!",  # 13 chars
            "如果风吹过夏夜，云朵就会慢慢散开",  # 16 chars
            "⭐星光漫游者⭐（夜航）回应了你的消息:✨",  # 20 chars
            "一二三四五六七八九十1234567890ABCD",  # 24 chars (exact boundary)
        ]
        for nickname in cases:
            with self.subTest(nickname=nickname):
                self.assertEqual(self.plugin._safe_reply_name(nickname), nickname)

    def test_truncates_over_24_chars_with_ellipsis_matching_display_name(self):
        nickname_25 = "一二三四五六七八九十1234567890ABCDE"
        expected = f"{nickname_25[:21]}..."

        reply_name = self.plugin._safe_reply_name(nickname_25)
        display_name = self.plugin._safe_display_name(nickname_25, "123456")

        self.assertEqual(reply_name, expected)
        self.assertEqual(len(reply_name), 24)
        self.assertEqual(reply_name, display_name)

    def test_sender_reply_name_preserves_full_nickname_up_to_24_chars(self):
        nickname = "如果风吹过夏夜，云朵就会慢慢散开"
        event = FakeGroupEvent(sender_name=nickname)

        self.assertEqual(self.plugin._get_sender_reply_name(event), nickname)


if __name__ == "__main__":
    unittest.main()
