from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tools"))
from semantic_extraction import partition, align, group_codes


class ProjectionTests(unittest.TestCase):
    def slots(self, body):
        return [f[a:b] for _, f, _, spans in partition(body, "Test") for a, b, _ in spans]

    def test_link_destinations_and_writes(self):
        self.assertEqual(self.slots('[[Enter|Park][$x to "key"]]'), ["Enter"])
        self.assertEqual(self.slots('[[Park]]'), [])
        self.assertEqual(self.slots('<<button "Open" "Park">><<set _x to "key">>'), ["Open"])
        self.assertEqual(self.slots('<<link [[Go|Park]]>><<run go()>><</link>>'), ["Go"])
        self.assertEqual(self.slots('<<print either("Go","Stay")>>'), ["Go", "Stay"])

    def test_opaque_and_multiline(self):
        self.assertEqual(self.slots('<!--\nHello\n-->\n<<script>>\nhello();\n<</script>>'), [])
        self.assertEqual(self.slots('<<set $x to [\n"inside"\n]>>\nOutside'), ["Outside"])
        self.assertEqual(self.slots('<<bad><<set $x to 2>>\nUnavailable'), [])
        tag = """<a onclick="run(' title=hello')" title="Open">Read</a>"""
        self.assertEqual(self.slots(tag), ["Open", "Read"])

    def test_binding_preserves_non_display_bytes(self):
        f = '<<if $x>>Wait<<else>>Stop<</if>>'
        slots = next(partition(f, "Test"))[3]
        t = '<<if $x>>等待<<else>>停止<</if>>'
        self.assertEqual(align(f, t, "Test", slots), ["等待", "停止"])
        for bad in (t.replace("$x", "$y"), t.replace("等待", "<<he>>等待"), t.replace("停止", "")):
            self.assertIsNone(align(f, bad, "Test", slots))

    def test_no_cross_target_groups(self):
        a = ["v", "code_candidate", "Door", 1, "id", "<<run go()>>", "key"]
        b = list(a)
        b[3] = 11
        self.assertEqual(list(group_codes([a,b]))[0][1], 2)
        b[4] = "uncertain-id"
        self.assertEqual(list(group_codes([a,b], {"uncertain-id"}))[0][-1], "check_context")
        b[2] = "Shop"
        with self.assertRaises(ValueError):
            list(group_codes([a,b]))
