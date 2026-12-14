import unittest

from mcp_client_protocol_wrap import resolve_skill_uri


class SkillUriTests(unittest.TestCase):
    def test_resolve_files_under_the_entry_root(self):
        entry = "github://Org/repo/review/SKILL.md"
        self.assertEqual(
            resolve_skill_uri(entry, "./references/a.md#example"),
            "github://Org/repo/review/references/a.md",
        )
        self.assertEqual(
            resolve_skill_uri("skill://example/review/SKILL.md", "a b.md"),
            "skill://example/review/a%20b.md",
        )
        with self.assertRaises(ValueError):
            resolve_skill_uri(entry, "../outside")
