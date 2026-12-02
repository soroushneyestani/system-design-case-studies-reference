from copy import deepcopy
from fractions import Fraction
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from studies.documents import CASES, ROOT
from studies.sizing import calculate, load


def fixture(name):
    return load(ROOT / "scenarios" / f"{name}.json")


def unit_model(formula="payload * rate", unit="MB/s", expected="4"):
    return {
        "id": "test",
        "title": "Small unit model",
        "inputs": {
            "payload": {"value": 500, "unit": "kB", "meaning": "bytes per request"},
            "rate": {"value": 8, "unit": "1/s", "meaning": "requests per second"},
        },
        "calculations": [{"id": "result", "formula": formula, "unit": unit, "expected": expected}],
        "constraints": [{"formula": "rate > 0", "reason": "Positive work rate required"}],
    }


class ArithmeticTests(unittest.TestCase):
    def test_decimal_units_and_exact_product(self):
        self.assertEqual(calculate(unit_model()), {"result": Fraction(4)})

    def test_rational_and_rounding(self):
        model = unit_model("ceil(3 / 2)", "count", 2)
        model["calculations"].append({"id": "share", "formula": "result / 3",
                                      "unit": "ratio", "expected": "2/3"})
        self.assertEqual(calculate(model)["share"], Fraction(2, 3))

    def test_percentage_and_mixed_byte_units(self):
        model = unit_model("payload + other * hit", "kB", 625)
        model["inputs"].update(other={"value": 1, "unit": "MB", "meaning": "another payload"},
                               hit={"value": "12.5", "unit": "%", "meaning": "hit ratio"})
        self.assertEqual(calculate(model)["result"], 625)

    def test_literal_zero_can_clamp_dimensioned_values(self):
        model = unit_model("max(0, -payload)", "bytes", 0)
        self.assertEqual(calculate(model)["result"], 0)

    def test_cost_dimension(self):
        model = unit_model("payload * price", "USD", "1/40000")
        model["inputs"]["price"] = {"value": "0.05", "unit": "USD/GB", "meaning": "unit price"}
        self.assertEqual(calculate(model)["result"], Fraction(1, 40000))

    def test_unit_mismatch_in_result_or_addition(self):
        for model in (unit_model(unit="GB"),
                      unit_model("payload + rate", "bytes"),
                      unit_model("payload + 1", "bytes")):
            with self.subTest(model=model["calculations"]):
                with self.assertRaisesRegex(ValueError, "unit"):
                    calculate(model)

    def test_unit_mismatch_in_constraint(self):
        model = unit_model()
        model["constraints"][0]["formula"] = "rate > payload"
        with self.assertRaisesRegex(ValueError, "Incompatible units"):
            calculate(model)

    def test_wrong_expected_result_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Expected result mismatch"):
            calculate(unit_model(expected=5))

    def test_invalid_units_and_values(self):
        for value, unit in ((True, "s"), (1.5, "s"), (2, "KiB"), ("1/0", "s"),
                            (-1, "count"), (101, "%"), ("1e3", "s")):
            with self.subTest(value=value, unit=unit):
                model = unit_model()
                model["inputs"]["payload"].update(value=value, unit=unit)
                with self.assertRaises(ValueError):
                    calculate(model)

    def test_invalid_formula_syntax_and_unsupported_operations(self):
        for formula in ("payload[0]", "payload.__class__", "pow(2, 8)", "2 ** 8",
                        "payload /", "1.25", "ceil(payload)"):
            with self.subTest(formula=formula):
                with self.assertRaises(ValueError):
                    calculate(unit_model(formula, "bytes", 0))

    def test_duplicate_and_forward_variables(self):
        with self.assertRaisesRegex(ValueError, "forward-referenced"):
            calculate(unit_model("later / rate", "MB/s"))
        with self.assertRaisesRegex(ValueError, "Duplicate variable"):
            model = unit_model()
            model["calculations"][0]["id"] = "payload"
            calculate(model)

    def test_zero_denominator_and_input_constraint_messages(self):
        with self.assertRaisesRegex(ValueError, "Division by zero"):
            calculate(unit_model("payload / 0", "bytes", 0))
        model = unit_model()
        model["inputs"]["rate"]["value"] = 0
        with self.assertRaisesRegex(ValueError, "Positive work rate"):
            calculate(model)

    def test_schema_rejects_duplicate_fields(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "duplicate.json"
            path.write_text('{"inputs": {}, "inputs": {}}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Duplicate JSON field"):
                load(path)


class ScenarioTests(unittest.TestCase):
    def test_all_five_models_match_their_declared_results(self):
        for name in CASES:
            with self.subTest(case=name):
                model = fixture(name)
                self.assertEqual(model["id"], name)
                self.assertEqual(len(calculate(model)), len(model["calculations"]))

    def test_feed_requests_storage_and_cache_breakpoint(self):
        row = calculate(fixture("feed"))
        self.assertEqual(row["read_peak"], 400)
        self.assertEqual(row["peak_origin_assemblies"], 80)
        self.assertEqual(row["peak_origin_headroom"], 120)
        self.assertIn(Fraction("46.656"), row.values())

    def test_feed_cannot_admit_work_above_origin_capacity(self):
        model = fixture("feed")
        model["inputs"]["origin_budget"]["value"] = 100
        with self.assertRaisesRegex(ValueError, "Candidate assembly demand"):
            calculate(model, verify_expected=False)

    def test_feed_result_is_monotone_with_payload_size(self):
        baseline = fixture("feed")
        edited = deepcopy(baseline)
        row = edited["inputs"]["page_payload_size"]
        row["value"] = str(Fraction(row["value"]) * 2)
        results = calculate(baseline)
        bigger = calculate(edited, verify_expected=False)
        volume_id = next(item["id"] for item in baseline["calculations"]
                         if item["unit"] == "GB" and results[item["id"]] == Fraction("69.12"))
        self.assertEqual(bigger[volume_id], 2 * results[volume_id])
        self.assertEqual(bigger["read_peak"], results["read_peak"])

    def test_storage_needs_a_nonzero_fill_target(self):
        model = fixture("storage")
        model["inputs"]["target_fill"]["value"] = 0
        with self.assertRaisesRegex(ValueError, "Constraint failed"):
            calculate(model)

    def test_queue_rejects_sustained_saturation(self):
        model = fixture("queue")
        model["inputs"]["steady_jobs"]["value"] = 150
        with self.assertRaisesRegex(ValueError, "Constraint failed"):
            calculate(model)

    def test_authentication_idle_timeout_must_be_less_than_absolute(self):
        model = fixture("authentication")
        model["inputs"]["idle_session_ttl"]["value"] = 28800
        with self.assertRaisesRegex(ValueError, "idle timeout"):
            calculate(model)

    def test_rate_limit_fallback_must_fit_spare_capacity(self):
        model = fixture("rate-limiting")
        model["inputs"]["cache_spare_rate"]["value"] = 1599
        with self.assertRaisesRegex(ValueError, "reserved cache capacity"):
            calculate(model)

    def test_cli_executes_exact_feed_model(self):
        result = subprocess.run([sys.executable, "-B", "-m", "studies", "calculate", "feed", "--json"],
                                cwd=ROOT, capture_output=True, check=True, encoding="utf-8")
        rows = {row["id"]: row for row in json.loads(result.stdout)["results"]}
        self.assertEqual(rows["peak_origin_assemblies"]["value"], "80")
        self.assertEqual(rows["peak_origin_assemblies"]["unit"], "1/s")

    def test_cli_rejects_edited_impossible_model(self):
        model = fixture("feed")
        model["inputs"]["origin_budget"]["value"] = 100
        with TemporaryDirectory() as directory:
            path = Path(directory) / "proposal.json"
            path.write_text(json.dumps(model), encoding="utf-8")
            result = subprocess.run([sys.executable, "-B", "-m", "studies", "calculate",
                                     "--file", str(path)], cwd=ROOT, capture_output=True,
                                    check=False, encoding="utf-8")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn("Candidate assembly demand", result.stderr)
