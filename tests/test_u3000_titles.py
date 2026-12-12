"""Exercise real plugin methods offline, without AstrBot startup or network calls."""
import ast
import asyncio
import json
import logging
import re
import tempfile
import types
import unittest
from pathlib import Path

from bs4 import BeautifulSoup

from alias_command_parser import parse_alias_command, song_title_candidates
from alias_manager import AliasError, AliasManager, alias_key, song_title_key, strip_title_input
import test_constant_table_refresh as refresh_tests


class _ClientSession:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False


class U3000Tests(unittest.TestCase):
    def setUp(self):
        refresh_tests.ConstantTableRefreshTests.setUp(self)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.aliases = AliasManager(Path(self.temp.name))
        self.manager = self.manager_type(alias_manager=self.aliases)
        asyncio.run(self.manager.refresh(refresh_tests._Session(json.dumps([
            {"title": "\u3000", "version": "25000", "dx_lev_mas_i": "14.5"},
            {"title": "ABC", "version": "25000"},
            {"title": "abc", "version": "25000"},
        ]))))
        # Compile actual handler bodies; skip framework decorators and constructor.
        source = Path(__file__).resolve().parents[1] / "main.py"
        tree = ast.parse(source.read_text())
        plugin = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "MaiPlugin")
        methods = {
            "_normalize_whitespace", "_parse_achievement_text", "_extract_icon_names",
            "_parse_friend_entries_from_html", "_resolve_alias_target", "mai_search",
            "_attach_constant_table_data", "_select_best_constant_match", "_title_command_arguments", "mai_alias",
        }
        plugin.body = [n for n in plugin.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name in methods]
        plugin.bases = []
        for method in plugin.body:
            method.decorator_list = []
        class Plain:
            def __init__(self, text):
                self.text = text
        self.plain_type = Plain
        scope = dict(
            Comp=types.SimpleNamespace(Plain=Plain),
            re=re, BeautifulSoup=BeautifulSoup, logger=logging.getLogger(__name__),
            AliasError=AliasError, strip_title_input=strip_title_input,
            parse_alias_command=parse_alias_command, alias_key=alias_key,
            song_title_candidates=song_title_candidates,
            aiohttp=types.SimpleNamespace(ClientSession=_ClientSession),
            DIFF_LABELS={3: "MASTER"}, DIFF_CLASS_NAMES={3: "MASTER"},
            DIFF_CONSTANT_SUFFIX={3: "mas"},
        )
        module = ast.Module(body=[ast.ImportFrom(module="__future__", names=[ast.alias(name="annotations")], level=0), plugin], type_ignores=[])
        exec(compile(ast.fix_missing_locations(module), str(source), "exec"), scope)
        self.plugin = scope["MaiPlugin"]()
        self.plugin.alias_manager = self.aliases
        self.plugin.constant_table_manager = self.manager
        self.plugin.constant_table_selection = "INT"
        async def ensure_loaded(_session):
            pass
        self.plugin._ensure_constant_table_loaded = ensure_loaded

    def test_validation_and_keys_remain_separate(self):
        self.assertEqual(alias_key("\u3000"), "")
        self.assertEqual(song_title_key("\u3000"), "\u3000")
        self.assertNotEqual(song_title_key("ABC"), song_title_key("abc"))
        for blank in ("", " ", "\t", "\n", "\u3000\u3000", " \u3000 "):
            with self.subTest(blank=repr(blank)):
                with self.assertRaises(AliasError):
                    self.aliases.add("blank", blank)
        for blank_alias in ("\u3000", " ", "✪"):
            with self.assertRaises(AliasError):
                self.aliases.add(blank_alias, "\u3000")

    def test_add_reload_submit_approve_and_delete(self):
        self.aliases.add("U+3000", "\u3000")
        reloaded = AliasManager(Path(self.temp.name))
        self.assertEqual(reloaded.get_title("u+3000"), "\u3000")
        request = reloaded.submit("如月车站", "\u3000", "test", "test")
        reloaded = AliasManager(Path(self.temp.name))
        self.assertEqual(reloaded.approve(request)["title"], "\u3000")
        self.assertEqual(AliasManager(Path(self.temp.name)).get_title("如月车站"), "\u3000")
        self.assertEqual(reloaded.delete("U+3000"), "\u3000")

    def test_parser_preserves_literal_and_quoted_target(self):
        for action in ("add", "submit"):
            for alias in ("kisaragi", '"kisaragi eki"'):
                for title in ("\u3000", '"\u3000"', "'\u3000'"):
                    parsed = parse_alias_command(f"{action} {alias} {title} \t")
                    self.assertEqual(parsed, (action, alias.strip('"'), title))
                    resolved = asyncio.run(self.plugin._resolve_alias_target(parsed[2]))
                    self.assertEqual(resolved, "\u3000")
        with self.assertRaises(AliasError):
            asyncio.run(self.plugin._resolve_alias_target(" \t"))

    def test_title_indexes_and_aliases(self):
        self.aliases.add("U+3000", "\u3000")
        expected = self.manager.find_by_title("\u3000")
        self.assertEqual(len(expected), 1)
        self.assertEqual(self.manager.find_by_title("u+3000"), expected)
        self.assertEqual(self.manager.find_by_title(""), [])
        self.assertEqual(self.manager.find_by_title(" "), [])
        self.assertEqual(self.manager.find_by_title("ＡＢＣ")[0]["title"], "ABC")
        self.assertEqual(self.manager.find_by_title("abc")[0]["title"], "abc")
        self.assertEqual(self.manager.find_by_title("Abc"), [])

    def test_scores_keep_u3000_and_attach_constants_but_drop_blank(self):
        def card(title):
            return f'''<div class="music_score_back"><div class="music_name_block">{title}</div>
            <div class="music_lv_block">14+</div><table><tr>
            <td class="score_label">0</td><td class="score_label">100.0000%</td>
            </tr><tr><td></td><td></td></tr></table>
            <img class="music_kind_icon" src="music_dx.png"></div>'''
        html = card("\u3000") + card("\n \u3000\t") + card(" ") + card("\u3000\u3000")
        with self.assertLogs(level="WARNING"):
            entries = self.plugin._parse_friend_entries_from_html(html, 3)
        self.assertEqual([e["title"] for e in entries], ["\u3000", "\u3000"])
        attached = self.plugin._attach_constant_table_data(entries)
        self.assertTrue(all(e["constant_table"]["dx_lev_mas_i"] == "14.5" for e in attached))

    def test_framework_normalized_arguments_recover_from_original_message(self):
        for subcommand in ("alias", "别名"):
            raw = f'/mai {subcommand} add kisaragi "\u3000"'
            event = types.SimpleNamespace(
                get_messages=lambda: [self.plain_type(raw)],
                get_message_str=lambda: re.sub(r"\s+", " ", raw.strip()),
            )
            arguments = self.plugin._title_command_arguments(event, ("alias", "别名"), 'add kisaragi " "')
            parsed = parse_alias_command(arguments)
            self.assertEqual(asyncio.run(self.plugin._resolve_alias_target(parsed[2])), "\u3000")
        for subcommand in ("search", "搜索"):
            raw = f'/mai {subcommand} \u3000'
            event = types.SimpleNamespace(
                get_messages=lambda: [self.plain_type(raw)],
                get_message_str=lambda: raw.strip(), plain_result=lambda text: text,
            )
            async def run():
                return [r async for r in self.plugin.mai_search(event, "")]
            self.assertIn("找到 1 首歌曲", asyncio.run(run())[0])

    def test_command_add_submit_and_approve_with_framework_normalized_input(self):
        async def invoke(raw, arguments, admin=True):
            event = types.SimpleNamespace(
                get_messages=lambda: [self.plain_type(raw)],
                get_message_str=lambda: raw.strip(), plain_result=lambda text: text,
                is_admin=lambda: admin, get_platform_name=lambda: "test",
                get_sender_id=lambda: "test",
            )
            return [r async for r in self.plugin.mai_alias(event, arguments)]
        denied = asyncio.run(invoke('/mai alias add denied "\u3000"', 'add denied " "', False))
        self.assertIn("管理员权限", denied[0])
        self.assertIsNone(self.aliases.get_title("denied"))
        added = asyncio.run(invoke('/mai alias add kisaragi \u3000', 'add kisaragi'))
        self.assertIn("已添加别名", added[0])
        self.assertEqual(self.aliases.get_title("kisaragi"), "\u3000")
        submitted = asyncio.run(invoke('/mai alias submit station "\u3000"', 'submit station " "', False))
        self.assertIn("已提交", submitted[0])
        approved = asyncio.run(invoke('/mai alias approve 1', 'approve 1'))
        self.assertIn("已通过", approved[0])
        self.assertEqual(AliasManager(Path(self.temp.name)).get_title("station"), "\u3000")

    def test_search_direct_title_and_alias_without_changing_display(self):
        self.aliases.add("如月车站", "\u3000")
        event = types.SimpleNamespace(plain_result=lambda text: text, get_messages=lambda: [], get_message_str=lambda: "")
        async def search(keyword):
            return [r async for r in self.plugin.mai_search(event, keyword)]
        for keyword in ("\u3000", "如月车站"):
            results = asyncio.run(search(keyword))
            self.assertIn("找到 1 首歌曲", results[0])
            self.assertIn("\u3000 (v25000)", results[0])
        self.assertIn("请输入搜索关键词", asyncio.run(search(" "))[0])


if __name__ == "__main__":
    unittest.main()
