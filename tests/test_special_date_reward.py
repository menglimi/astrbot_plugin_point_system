# -*- coding: utf-8 -*-
import asyncio
import datetime
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from main import PointSystemPlugin


class FakeEvent:
    def __init__(
        self,
        message_str="生日快乐",
        group_id="100",
        sender_id="12345",
        sender_name="测试群友",
        self_id="99999",
    ):
        self.message_str = message_str
        self._group_id = group_id
        self._sender_id = sender_id
        self._sender_name = sender_name
        self.message_obj = SimpleNamespace(message=[], self_id=self_id)
        self.unified_msg_origin = f"test:GroupMessage:{group_id}" if group_id else ""

    def get_group_id(self):
        return self._group_id

    def get_sender_id(self):
        return self._sender_id

    def get_sender_name(self):
        return self._sender_name

    def get_self_id(self):
        return self.message_obj.self_id


def build_plugin(entries=None, templates=None):
    plugin = object.__new__(PointSystemPlugin)
    plugin.config = {
        "points_name": "积分",
        "special_date_reward_entries": entries or [],
        "message_templates": templates or {},
    }
    plugin.data = {
        "version": 13,
        "users": {},
        "groups": {},
    }
    plugin._data_lock = asyncio.Lock()
    plugin._save_data_locked = AsyncMock(return_value=True)
    return plugin


class SpecialDateRewardFormattingTests(unittest.TestCase):
    def setUp(self):
        self.plugin = build_plugin()

    def test_format_special_reward_message_default_template_with_entry_kwarg(self):
        entry = {"name": "生日祝福", "reply_template": ""}

        result = self.plugin._format_special_reward_message(
            entry,
            user="小明",
            entry=entry["name"],
            points=50,
            total=150,
            date="2026-11-30",
            name="积分",
        )

        self.assertEqual(
            result,
            "小明触发了活动词条【生日祝福】，获得 50 积分，当前共有 150 积分。",
        )

    def test_format_special_reward_message_defaults_entry_and_name_when_omitted(self):
        entry = {"name": "周年庆", "reply_template": ""}

        result = self.plugin._format_special_reward_message(
            entry,
            user="小红",
            points=20,
            total=80,
        )

        self.assertEqual(
            result,
            "小红触发了活动词条【周年庆】，获得 20 积分，当前共有 80 积分。",
        )

    def test_format_special_reward_message_custom_template_with_entry_placeholder(self):
        entry = {
            "name": "生日口令",
            "reply_template": "🎉 {user} 在 {date} 触发了【{entry}】\n奖励 +{points} {name}（总计 {total}）",
        }

        result = self.plugin._format_special_reward_message(
            entry,
            user="小明",
            entry=entry["name"],
            points=66,
            total=166,
            date="2026-11-30",
            name="积分",
        )

        self.assertEqual(
            result,
            "🎉 小明 在 2026-11-30 触发了【生日口令】 奖励 +66 积分（总计 166）。",
        )

    def test_format_special_reward_message_malformed_template_falls_back_safely(self):
        for bad_template in ("{user} {missing_key}", "{entry未闭合", "{0}"):
            with self.subTest(template=bad_template):
                entry = {"name": "异常模板词条", "reply_template": bad_template}

                result = self.plugin._format_special_reward_message(
                    entry,
                    user="小明",
                    entry=entry["name"],
                    points=10,
                    total=110,
                    name="积分",
                )

                self.assertEqual(
                    result,
                    "小明触发了活动词条【异常模板词条】，获得 10 积分，当前共有 110 积分。",
                )

    def test_format_msg_allows_template_key_in_kwargs(self):
        plugin = build_plugin(
            templates={"query_points": "{user} 模板键={template_key} 当前 {total} {name}"}
        )

        result = plugin._format_msg(
            "query_points",
            user="小明",
            total=42,
            streak=1,
            total_sign_in_days=1,
            sign_in_status="今日已签到",
            template_key="custom-value",
        )

        self.assertEqual(result, "小明 模板键=custom-value 当前 42 积分。")


class SpecialDateRewardEndToEndTests(unittest.IsolatedAsyncioTestCase):
    async def test_try_special_date_reward_end_to_end_default_template(self):
        today = datetime.date.today()
        plugin = build_plugin(
            entries=[
                {
                    "name": "生日特别活动",
                    "enabled": True,
                    "dates": [today.strftime("%m-%d")],
                    "keywords": ["生日快乐"],
                    "exact_match": False,
                    "reward_points": 88,
                    "daily_limit_per_user": 1,
                    "probability": 1.0,
                    "announce": True,
                    "reply_template": "",
                    "scope": [],
                }
            ]
        )
        event = FakeEvent(message_str="大家生日快乐呀")

        reply = await plugin._try_special_date_reward(event, event.message_str)

        self.assertEqual(
            reply,
            "测试群友触发了活动词条【生日特别活动】，获得 88 积分，当前共有 88 积分。",
        )
        user_record = plugin.data["users"]["12345"]
        self.assertEqual(user_record["points"], 88)
        self.assertEqual(
            user_record["special_reward_claims"]["生日特别活动"],
            {"date": today.isoformat(), "count": 1},
        )
        plugin._save_data_locked.assert_awaited()

        # Second trigger on the same day respects daily_limit_per_user=1.
        second_reply = await plugin._try_special_date_reward(event, event.message_str)
        self.assertIsNone(second_reply)
        self.assertEqual(plugin.data["users"]["12345"]["points"], 88)

    async def test_try_special_date_reward_end_to_end_custom_and_invalid_template(self):
        today = datetime.date.today()
        today_iso = today.isoformat()
        plugin = build_plugin(
            entries=[
                {
                    "name": "自定义模板词条",
                    "enabled": True,
                    "dates": ["*"],
                    "keywords": ["口令A"],
                    "exact_match": True,
                    "reward_points": 30,
                    "daily_limit_per_user": 1,
                    "probability": 1.0,
                    "announce": True,
                    "reply_template": "{user} 于 {date} 命中【{entry}】，+{points}{name}，余额{total}",
                    "scope": [],
                },
                {
                    "name": "回退模板词条",
                    "enabled": True,
                    "dates": ["*"],
                    "keywords": ["口令B"],
                    "exact_match": True,
                    "reward_points": 15,
                    "daily_limit_per_user": 1,
                    "probability": 1.0,
                    "announce": True,
                    "reply_template": "{user} {nonexistent}",
                    "scope": [],
                },
            ]
        )
        event = FakeEvent()

        custom_reply = await plugin._try_special_date_reward(event, "口令A")
        self.assertEqual(
            custom_reply,
            f"测试群友 于 {today_iso} 命中【自定义模板词条】，+30积分，余额30。",
        )

        fallback_reply = await plugin._try_special_date_reward(event, "口令B")
        self.assertEqual(
            fallback_reply,
            "测试群友触发了活动词条【回退模板词条】，获得 15 积分，当前共有 45 积分。",
        )

    async def test_try_special_date_reward_silent_announce_false(self):
        plugin = build_plugin(
            entries=[
                {
                    "name": "静默奖励",
                    "enabled": True,
                    "dates": ["*"],
                    "keywords": ["悄悄话"],
                    "exact_match": True,
                    "reward_points": 10,
                    "daily_limit_per_user": 1,
                    "probability": 1.0,
                    "announce": False,
                    "reply_template": "",
                    "scope": [],
                }
            ]
        )
        event = FakeEvent(message_str="悄悄话")

        reply = await plugin._try_special_date_reward(event, "悄悄话")

        self.assertEqual(reply, "")
        self.assertEqual(plugin.data["users"]["12345"]["points"], 10)


if __name__ == "__main__":
    unittest.main()
