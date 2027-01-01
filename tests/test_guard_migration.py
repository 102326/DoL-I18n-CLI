import unittest

from tools.guard_migration import actor_trace, order_conflict, pattern_field, upper_offset


class MigrationGuard(unittest.TestCase):
    def test_upper_only_shop_and_utf16(self):
        a = '🧥\n\t\t\tshop: ["clothing", "adult"],\nname_cap: "A",'
        b = a.replace('"clothing", "adult"', '"baitShop"')
        move = upper_offset(a, b)
        self.assertEqual(move(2), 2)
        self.assertEqual(move(a.index('name_cap') + 1), b.index('name_cap') + 1)
        with self.assertRaises(ValueError):
            move(3)
        with self.assertRaises(ValueError):
            upper_offset(a, b.replace('"A"', '"B"'))

    def test_patterns(self):
        start = 'pattern_options: ['
        body = start + '\n"plain","stars",\n],'
        result = pattern_field(body, start, 'pattern_options_cn_name:["素色","星星"],' + start)
        self.assertIn('pattern_options_cn_keys:["plain", "stars"]', result)
        self.assertTrue(result.endswith(start))
        for labels in ('["星星"]', '["星星","星星"]', '[" ","星星"]', '["随机","星星"]'):
            self.assertIsNone(pattern_field(body, start, 'pattern_options_cn_name:' + labels + ',' + start))

    def test_order(self):
        src = '<<He>> A <<person3>><<persons>>'
        self.assertFalse(order_conflict(src, src.replace('A', '甲')))
        for bad in ('<<person3>><<persons>><<He>>', '<<person3>><<persons>>',
                    src.replace('person3', 'person2'), src.replace('He', 'he')):
            self.assertTrue(order_conflict(src, bad))
        self.assertTrue(order_conflict('<<personselect 1>>', '<<personselect 2>>'))
        self.assertTrue(order_conflict('<<He>><<his>><<He>>', '<<his>><<He>><<He>>'))
        self.assertTrue(order_conflict('<<if $a>><<person3>><</if>>', '<<person3>><<if $a>><</if>>'))

    def test_order_alone_does_not_protect_introduction(self):
        self.assertFalse(order_conflict('<<He>> speaks', '说话'))
        self.assertNotEqual(actor_trace('<<He>> speaks'), actor_trace('说话'))
