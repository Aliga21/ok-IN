import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from src.tasks.MaterialEscalation import (
    FILTER, PIECES, PRODUCT, PRODUCTS, WEIGHT, MaterialRule, escalate_remaining,
    finish_escalation, first_abundant, material_counts,
)


class MaterialSelectionTests(unittest.TestCase):
    def select(self, rule, *labels):
        task = Mock()
        task.ocr.return_value = [SimpleNamespace(name=s, x=i * 100, y=10) for i, s in enumerate(labels)]
        result = first_abundant(material_counts(task), rule)
        return result[1].name if result else None

    def test_count_inclusive_without_weight(self):
        rule = MaterialRule('只用计件材料')
        self.assertEqual(self.select(rule, '1100kg', '999', '1000', '1556'), '1000')
        self.assertIsNone(self.select(rule, '1000.1', '1000 kg', '998'))

    def test_weight_inclusive_without_pieces(self):
        rule = MaterialRule('只用称重材料')
        self.assertEqual(self.select(rule, '1556', '99.9kg', '100 KG', '125.5kg'), '100 KG')
        self.assertIsNone(self.select(rule, '1556', '99.9kg', '125.5', '持有：343.9kg'))

    def test_either_uses_independent_custom_thresholds(self):
        rule = MaterialRule('件数或重量达标', pieces=1200, weight=125)
        self.assertEqual(self.select(rule, '117.1kg', '1000', '125.5kg', '1200'), '125.5kg')
        self.assertEqual(self.select(rule, '1200', '125kg'), '1200')
        self.assertIsNone(self.select(rule, '117.1kg', '1199'))

    def test_existing_settings_still_require_over_500(self):
        self.assertEqual(self.select(MaterialRule(), '500', '500kg', '500.1kg'), '500.1kg')

    def test_strict_threshold(self):
        box = SimpleNamespace(x=1, y=1)
        self.assertIsNone(first_abundant([(499, box), (500, box)]))
        self.assertEqual(first_abundant([(501, box)]), (501, box))

    def test_first_in_grid_not_largest(self):
        first = SimpleNamespace(x=10, y=10)
        later = SimpleNamespace(x=100, y=10)
        self.assertEqual(first_abundant([(1500, later), (600, first)]), (600, first))

    def test_empty_list(self):
        self.assertIsNone(first_abundant([]))

    def test_invalid_filter_cannot_fall_back_to_spending(self):
        for config in ({FILTER: 'unknown'}, {PIECES: 0}, {WEIGHT: -1}, {PRODUCT: 'unknown'}):
            with self.subTest(config=config):
                task = Mock(config=config)
                self.assertFalse(escalate_remaining(task))
                task.ocr.assert_not_called()
                task._activity_click.assert_not_called()

    def test_no_eligible_material_leaves_without_spending(self):
        task = Mock(config={FILTER: '只用称重材料', WEIGHT: 150})
        task.wait_ocr.side_effect = [True, True, [SimpleNamespace(name='70/350')], True]
        stock = [SimpleNamespace(x=30, y=20, name='125.5kg')]
        task.ocr.side_effect = [True, True, stock, True, stock, True, True, True]
        self.assertFalse(escalate_remaining(task))
        task.info_set.assert_called_once_with('素材激化', '未找到库存≥ 150 kg的材料，已跳过')
        task.click_box.assert_not_called()
        task.click_relative.assert_not_called()
        self.assertEqual([c.args[0] for c in task.send_key.call_args_list], ['esc', 'backspace'])
        task._activity_click.assert_called_once_with((.25,.4,.8,.85), ['确认', '确定'])

    def test_product_mismatch_never_selects_material(self):
        task = Mock(config={PRODUCT: '闪亮泡泡'})
        task.ocr.side_effect = [True, True, False]
        task.wait_ocr.side_effect = [True, False, True]
        self.assertFalse(escalate_remaining(task))
        task.click_box.assert_not_called()
        task._activity_click.assert_not_called()

    def test_product_and_weight_filter_reach_confirmation(self):
        for product in PRODUCTS:
            with self.subTest(product=product), patch('src.tasks.MaterialEscalation.finish_escalation',
                                                       return_value=True) as finish:
                task = Mock(config={PRODUCT: product, FILTER: '只用称重材料', WEIGHT: 120})
                piece = SimpleNamespace(x=10, y=10, name='120')
                weight = SimpleNamespace(x=10, y=10, name='120kg')
                task.ocr.side_effect = [False, True, False, True, [piece], True, [weight],
                                        [SimpleNamespace(name='60')]]
                task.wait_ocr.side_effect = [True, True, True, True, [SimpleNamespace(name='70/350')], True]
                self.assertTrue(escalate_remaining(task))
                self.assertEqual(task._activity_click.call_args_list[0].args[1], [product])
                self.assertEqual(task.wait_ocr.call_args_list[3].kwargs['match'], [product])
                task.click_box.assert_called_once_with(weight, after_sleep=.8)
                finish.assert_called_once_with(task, product, 60)

    def test_unconfirmed_reward_never_retries_spending(self):
        task = Mock()
        task.wait_ocr.return_value = []
        self.assertFalse(finish_escalation(task, '噗灵', 60))
        self.assertEqual(task.wait_ocr.call_args.kwargs['time_out'], 35)
        task.send_key.assert_not_called()
        task._activity_click.assert_not_called()

    def test_reward_requires_return_to_world(self):
        task = Mock()
        task.wait_ocr.side_effect = [True, True, False]
        task.ocr.side_effect = [True, True, True]
        self.assertFalse(finish_escalation(task, '噗灵', 60))
        self.assertEqual([c.args[0] for c in task.send_key.call_args_list],
                         ['f', 'esc', 'backspace'])

if __name__ == '__main__':
    unittest.main()
