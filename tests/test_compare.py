import copy
import importlib.util
import unittest
from decimal import Decimal
from pathlib import Path

spec = importlib.util.spec_from_file_location("compare", Path(__file__).resolve().parents[1] / "scripts" / "compare.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def option(**kwargs):
    value = {"name": "A", "comparison_group": "咖啡", "amount": "100", "unit": "g",
             "packs": 1, "price": "20", "direct_discount": "0", "shipping": "0", "coupons": []}
    value.update(kwargs)
    return value


def cash(**kwargs):
    value = {"name": "券", "kind": "cash", "amount": "5", "min_spend": "20", "eligible": True}
    value.update(kwargs)
    return value


def calculate(*options, as_of="2026-11-24T15:00:00+08:00"):
    return module.compare({"as_of": as_of, "options": list(options)})


class PriceTests(unittest.TestCase):
    def test_mass_conversion(self):
        _, rows = calculate(option(amount="0.5", unit="kg", price="30"))
        self.assertEqual(rows[0]["quantity"], Decimal(500))
        self.assertEqual(rows[0]["unit_price"], Decimal(6))

    def test_volume_conversion(self):
        _, rows = calculate(option(amount="0.5", unit="l", price="30"))
        self.assertEqual(rows[0]["label"], "100ml")
        self.assertEqual(rows[0]["unit_price"], Decimal(6))

    def test_threshold_equal(self):
        _, rows = calculate(option(coupons=[cash()]))
        self.assertEqual(rows[0]["total"], Decimal(15))

    def test_threshold_no_padding(self):
        _, rows = calculate(option(price="19.90", coupons=[cash()]))
        self.assertEqual(rows[0]["total"], Decimal("19.90"))
        self.assertIn("0.10", rows[0]["notes"][0])

    def test_shipping_not_threshold(self):
        _, rows = calculate(option(price="19", shipping="8", coupons=[cash()]))
        self.assertEqual(rows[0]["total"], Decimal(27))
        self.assertEqual(rows[0]["discount"], 0)

    def test_direct_discount_before_threshold(self):
        _, rows = calculate(option(direct_discount="1", coupons=[cash()]))
        self.assertEqual(rows[0]["total"], Decimal(19))

    def test_exclusive_best_coupon(self):
        _, rows = calculate(option(coupons=[cash(), cash(name="大券", amount="8")]))
        self.assertEqual(rows[0]["total"], Decimal(12))
        self.assertEqual(rows[0]["coupon"], "大券")

    def test_discount_cap(self):
        coupon = {"name": "五折", "kind": "rate", "pay_rate": "0.5", "min_spend": "0", "max_discount": "3", "eligible": True}
        _, rows = calculate(option(coupons=[coupon]))
        self.assertEqual(rows[0]["total"], Decimal(17))

    def test_discount_does_not_cover_shipping(self):
        _, rows = calculate(option(shipping="5", coupons=[cash(amount="100")]))
        self.assertEqual(rows[0]["total"], Decimal(5))

    def test_date_end_inclusive(self):
        _, rows = calculate(option(coupons=[cash(end="2026-11-24")]))
        self.assertEqual(rows[0]["total"], Decimal(15))

    def test_expired_and_future(self):
        _, rows = calculate(option(coupons=[cash(end="2026-11-23"), cash(name="未来", start="2026-11-25")]))
        self.assertEqual(rows[0]["total"], Decimal(20))
        self.assertEqual(len(rows[0]["notes"]), 2)

    def test_exact_expiry_timezone(self):
        _, rows = calculate(option(coupons=[cash(expires_at="2026-11-24T07:00:00Z")]))
        self.assertEqual(rows[0]["discount"], 0)

    def test_ineligible(self):
        _, rows = calculate(option(coupons=[cash(eligible=False)]))
        self.assertEqual(rows[0]["total"], Decimal(20))

    def test_round_half_up(self):
        coupon = {"name": "九折", "kind": "rate", "pay_rate": "0.9", "min_spend": "0", "eligible": True}
        _, rows = calculate(option(price="10.05", coupons=[coupon]))
        self.assertEqual(rows[0]["discount"], Decimal("1.01"))
        self.assertEqual(rows[0]["total"], Decimal("9.04"))

    def test_distinct_dimensions(self):
        _, rows = calculate(option(), option(name="B", unit="ml"))
        self.assertEqual(len({row["dimension"] for row in rows}), 2)

    def test_minimum_total_differs_unit_price(self):
        now, rows = calculate(option(), option(name="B", amount="1000", price="50"))
        self.assertEqual(rows[0]["name"], "B")
        self.assertIn("最低总支出：A，¥20.00", module.report(now, rows))

    def test_pack_multiplier(self):
        _, rows = calculate(option(packs=2, amount="250", price="18"))
        self.assertEqual(rows[0]["subtotal"], Decimal(36))
        self.assertEqual(rows[0]["quantity"], Decimal(500))

    def test_zero_price(self):
        _, rows = calculate(option(price="0"))
        self.assertEqual(rows[0]["unit_price"], 0)

    def test_bad_numbers(self):
        for changes in ({"price": "NaN"}, {"amount": "0"}, {"shipping": "-1"}, {"packs": 1.5}, {"price": True}, {"direct_discount": "100"}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                calculate(option(**changes))

    def test_missing_shipping_not_assumed_free(self):
        value = option()
        del value["shipping"]
        with self.assertRaises(KeyError):
            calculate(value)

    def test_no_timezone(self):
        with self.assertRaises(ValueError):
            calculate(option(), as_of="2026-11-24T15:00:00")

    def test_duplicate_names(self):
        with self.assertRaises(ValueError):
            calculate(option(), option())

    def test_package_warning(self):
        _, rows = calculate(option(unit="瓶", amount="1"))
        self.assertIn("净含量", rows[0]["notes"][0])

    def test_escape_untrusted_text(self):
        now, rows = calculate(option(name="<script>alert(1)</script>|x"))
        output = module.report(now, rows)
        self.assertNotIn("<script>", output)
        self.assertIn("&#124;", output)

    def test_input_not_mutated(self):
        data = {"as_of": "2026-11-24T15:00:00+08:00", "options": [option(coupons=[cash()])]}
        before = copy.deepcopy(data)
        module.compare(data)
        self.assertEqual(data, before)

    def test_invalid_coupon(self):
        for coupon in (cash(kind="stack"), cash(eligible="yes"), cash(start="2026-12-01", end="2026-11-01")):
            with self.subTest(coupon=coupon), self.assertRaises(ValueError):
                calculate(option(coupons=[coupon]))


if __name__ == "__main__":
    unittest.main()
