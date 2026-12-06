import unittest
from gas_item_trials import validate_release, validate_internals, validate_retention


class GasCriteriaTests(unittest.TestCase):
    def test_flag_alone_does_not_prove_gas_release(self):
        with self.assertRaises(ValueError):
            validate_release(10, 10, 100, 100, empty=False)

    def test_lost_tank_gas_must_reach_the_chamber(self):
        with self.assertRaises(ValueError):
            validate_release(10, 9, 100, 100, empty=False)
        validate_release(10, 9, 100, 100.9, empty=False)

    def test_empty_tank_is_a_distinct_negative_case(self):
        validate_release(0, 0, 100, 100, empty=True)
        with self.assertRaises(ValueError):
            validate_release(10, 9, 100, 101, empty=True)

    def test_internals_require_both_endpoints_and_actual_consumption(self):
        validate_internals('10', '20', 10, 20, 4, 3.9)
        for user, tank, after in ((None, 20, 3.9), (10, None, 3.9), (10, 20, 4)):
            with self.subTest(user=user, tank=tank, after=after), self.assertRaises(ValueError):
                validate_internals('10', '20', user, tank, 4, after)

    def test_zero_remaining_gas_cannot_prove_a_filled_tank_retains_gas(self):
        with self.assertRaises(ValueError):
            validate_retention(0, 0, empty=False)
        with self.assertRaises(ValueError):
            validate_retention(.2, .1, empty=False)
        validate_retention(.2, .2, empty=False)
        validate_retention(0, 0, empty=True)


if __name__ == '__main__':
    unittest.main()
