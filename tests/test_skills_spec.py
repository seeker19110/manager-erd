"""Kiểm mọi skill theo giới hạn Agent Skills (XC-DOCAI-009) bằng stdlib, không cần `skills-ref`: tên 1-64 ký tự đúng mẫu
và trùng thư mục, mô tả 1-1024, thân dưới 500 dòng, khoá frontmatter thuộc sáu trường chuẩn hoặc danh sách mở rộng Claude
Code khai dưới đây; gương `.agents/skills` giống hệt `.claude/skills` (T-5113)."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL_DIRS = (ROOT / ".claude" / "skills", ROOT / ".agents" / "skills")
SPEC_KEYS = frozenset({"name", "description", "license", "compatibility", "metadata", "allowed-tools"})
# Mở rộng của Claude Code ngoài spec (https://code.claude.com/docs/en/skills); thêm khoá mới thì khai ở đây.
CLAUDE_KEYS = frozenset({"argument-hint"})
NAME_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
KEY_RE = re.compile(r"([A-Za-z0-9_-]+):[ \t]*(.*)")
MAX_NAME, MAX_DESC, MAX_LINES = 64, 1024, 500


def parse_skill(text: str) -> tuple[dict[str, str], list[str]] | None:
    """Tách frontmatter (khoá cấp một → giá trị thô) và thân; None nếu không có khối `---` mở/đóng."""
    lines = text.split("\n")
    if lines[0].rstrip() != "---":
        return None
    for end in range(1, len(lines)):
        if lines[end].rstrip() == "---":
            break
    else:
        return None
    keys: dict[str, str] = {}
    for line in lines[1:end]:
        m = KEY_RE.fullmatch(line)
        if m:
            keys[m.group(1)] = m.group(2).strip()
    return keys, lines[end + 1 :]


def unquote(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def check_skill(directory: str, text: str) -> list[str]:
    """Danh sách lỗi của một SKILL.md (rỗng = hợp lệ)."""
    parsed = parse_skill(text)
    if parsed is None:
        return ["thiếu frontmatter"]
    keys, body = parsed
    errors = [f"khoá lạ: {k}" for k in sorted(keys.keys() - SPEC_KEYS - CLAUDE_KEYS)]
    name = unquote(keys.get("name", ""))
    if not 1 <= len(name) <= MAX_NAME or not NAME_RE.fullmatch(name):
        errors.append(f"name sai mẫu/độ dài: {name!r}")
    elif name != directory:
        errors.append(f"name {name!r} khác thư mục {directory!r}")
    if not 1 <= len(unquote(keys.get("description", ""))) <= MAX_DESC:
        errors.append("description phải 1-1024 ký tự")
    if len(text.split("\n")) >= MAX_LINES:
        errors.append(f"SKILL.md từ {MAX_LINES} dòng trở lên")
    if not any(line.strip() for line in body):
        errors.append("thân rỗng")
    return errors


class RepoSkillsTest(unittest.TestCase):
    def test_every_skill_is_valid(self) -> None:
        for base in SKILL_DIRS:
            dirs = sorted(p for p in base.iterdir() if p.is_dir())
            self.assertGreaterEqual(len(dirs), 5, base)
            for d in dirs:
                with self.subTest(skill=str(d.relative_to(ROOT))):
                    self.assertEqual(check_skill(d.name, (d / "SKILL.md").read_text(encoding="utf-8")), [])

    def test_mirror_matches_claude_skills(self) -> None:
        def tree(base: Path) -> dict[str, bytes]:
            return {str(p.relative_to(base)): p.read_bytes() for p in sorted(base.rglob("*")) if p.is_file()}

        self.assertEqual(tree(SKILL_DIRS[0]), tree(SKILL_DIRS[1]))


class CheckSkillTest(unittest.TestCase):
    GOOD = '---\nname: abc-1\ndescription: Dùng khi cần việc.\nargument-hint: "<x>"\n---\n\n# Thân\n'

    def test_good(self) -> None:
        self.assertEqual(check_skill("abc-1", self.GOOD), [])
        self.assertEqual(check_skill("abc", "---\nname: 'abc'\ndescription: \"x\"\n---\nthân\n"), [])

    def test_no_frontmatter(self) -> None:
        self.assertEqual(check_skill("a", "# không có"), ["thiếu frontmatter"])
        self.assertEqual(check_skill("a", "---\nname: a\n"), ["thiếu frontmatter"])
        self.assertEqual(check_skill("a", ""), ["thiếu frontmatter"])

    def test_name_rules(self) -> None:
        def errs(name: str, directory: str = "x") -> list[str]:
            return check_skill(directory, f"---\nname: {name}\ndescription: d\n---\nb\n")

        for bad in ("", "-a", "a-", "a--b", "A", "a_b", "tên", "a" * 65):
            self.assertTrue(any("sai mẫu" in e for e in errs(bad, bad)), bad)
        self.assertEqual(errs("a" * 64, "a" * 64), [])
        self.assertTrue(any("khác thư mục" in e for e in errs("a", "b")))

    def test_description_rules(self) -> None:
        def errs(desc: str) -> list[str]:
            return check_skill("a", f"---\nname: a\ndescription: {desc}\n---\nb\n")

        self.assertEqual(errs("d" * 1024), [])
        self.assertEqual(errs("đ" * 1024), [])
        self.assertTrue(errs(""))
        self.assertTrue(errs("d" * 1025))
        self.assertTrue(check_skill("a", "---\nname: a\n---\nb\n"))

    def test_length_body_and_keys(self) -> None:
        head = "---\nname: a\ndescription: d\n---\n"
        self.assertEqual(check_skill("a", head + "x\n" * 400), [])
        self.assertTrue(any("500" in e for e in check_skill("a", head + "x\n" * 500)))
        self.assertIn("thân rỗng", check_skill("a", head + "\n  \n"))
        self.assertEqual(check_skill("a", "---\nname: a\ndescription: d\nmodel: x\n---\nb\n"), ["khoá lạ: model"])
        for key in SPEC_KEYS - {"name", "description"}:
            self.assertEqual(check_skill("a", f"---\nname: a\ndescription: d\n{key}: v\n---\nb\n"), [])

    def test_parse_ignores_nested_lines(self) -> None:
        parsed = parse_skill("---\nname: a\nmetadata:\n  author: x\n  version: 1\n---\nb")
        assert parsed is not None
        self.assertEqual(set(parsed[0]), {"name", "metadata"})

    def test_unquote(self) -> None:
        self.assertEqual(unquote('"a"'), "a")
        self.assertEqual(unquote("'"), "'")
        self.assertEqual(unquote("a'"), "a'")


if __name__ == "__main__":
    unittest.main()
