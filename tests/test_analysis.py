"""Contract and failure cases using real, version-pinned Excel workbooks."""

import json
import os
import unittest
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from jsonschema import Draft202012Validator
from openpyxl import load_workbook

from reporting_system_production_analyst import WorkbookError, analyze

DEPARTMENT = "Production"
REFERENCE = Path(os.environ.get("RS_CONTRACT_DIR", ".reference/contracts/v1"))


class WorkbookAnalysisTest(unittest.TestCase):
    def setUp(self):
        with ZipFile(REFERENCE / "fixtures/h1-reference.zip") as archive:
            manifest = json.loads(archive.read("manifests/complete.json"))
            paths = [p for p in manifest["workbooks"] if p.startswith(DEPARTMENT + "/")]
            self.blobs = {(p, "fixture-r1"): archive.read(p) for p in [manifest["products"], *paths]}
        self.request = {
            "run_id": "test-run",
            "department": DEPARTMENT,
            "period": {"from_month": "2026-01", "through_month": "2026-06"},
            "comparison": {"from_month": "2025-01", "through_month": "2025-06"},
            "products": {"blob": manifest["products"], "version_id": "fixture-r1"},
            "workbooks": [{"blob": p, "version_id": "fixture-r1"} for p in paths],
        }

    def run_analysis(self):
        return analyze(self.request, lambda name, version: self.blobs[name, version])

    def edit(self, month, change):
        key = (f"{DEPARTMENT}/{DEPARTMENT}_{month}.xlsx", "fixture-r1")
        book = load_workbook(BytesIO(self.blobs[key]))
        change(book)
        result = BytesIO()
        book.save(result)
        book.close()
        self.blobs[key] = result.getvalue()

    def set_cell(self, sheet, cell, value):
        def change(book):
            book[sheet][cell] = value

        self.edit("2026-06", change)

    def test_handoff_matches_canonical_schema(self):
        result = self.run_analysis()
        schema = json.loads((REFERENCE / "handoffs.schema.json").read_text())
        Draft202012Validator({**schema, "$ref": "#/$defs/" + DEPARTMENT + "Output"}).validate(result.handoff)
        self.assertEqual(result.handoff["run_id"], "test-run")
        self.assertFalse(any(row["month"].endswith("-02") for row in result.handoff["rows"]))
        for row in result.handoff["rows"]:
            for evidence in row["evidence"]:
                self.assertIn((evidence["blob"], evidence["version_id"]), self.blobs)

    def test_missing_month_is_distinct_from_closed_zero(self):
        self.request["workbooks"].pop()
        with self.assertRaisesRegex(WorkbookError, "Missing " + DEPARTMENT + " months: 2026-06"):
            self.run_analysis()

    def test_rejects_duplicate_revision_and_draft(self):
        self.request["workbooks"].append(self.request["workbooks"][0])
        with self.assertRaisesRegex(WorkbookError, "duplicate or unexpected month"):
            self.run_analysis()
        self.request["workbooks"].pop()
        self.set_cell("Submission", "E2", "Draft")
        with self.assertRaisesRegex(WorkbookError, "closed"):
            self.run_analysis()

    def test_rejects_mismatched_controls(self):
        self.set_cell("ControlTotals", "A2", 999)
        with self.assertRaisesRegex(WorkbookError, "ControlTotals"):
            self.run_analysis()

    def test_reference_costs_and_investments(self):
        result = self.run_analysis()
        june = next(r for r in result.product_months if r["month"] == "2026-06")
        self.assertEqual((june["good_units"], june["scrap_units"]), (150, 5))
        self.assertEqual((june["production_cost_pln"], june["cost_per_good_unit_pln"]), (14500, 96.67))
        self.assertEqual(june["materials_pln"] + june["labor_pln"] + june["overhead_pln"], 14500)
        self.assertEqual(june["direct_investment_pln"], 18000)
        (plant,) = result.handoff["plant_investments"]
        self.assertEqual(plant["amount_pln"], 65000)
        self.assertEqual([e["row_id"] for e in plant["evidence"]], ["CAP-002"])
        self.assertNotIn("CAP-002", [e["row_id"] for r in result.handoff["rows"] for e in r["evidence"]])
        costs = sum(r["production_cost_pln"] for r in result.product_months if r["month"][:4] == "2026")
        self.assertEqual(costs, 18620)

    def test_zero_output_with_cost(self):
        def add_batch(book):
            book["ProductionBatches"].append(["B-zero", "2026-02-01", "P-1001", 0, 2, 1.15, 0, 0])
            book["ControlTotals"]["B2"] = 1.15

        self.edit("2026-02", add_batch)
        feb = next(r for r in self.run_analysis().product_months if r["month"] == "2026-02")
        self.assertEqual(feb["production_cost_pln"], 1.15)
        self.assertIsNone(feb["cost_per_good_unit_pln"])

    def test_rejects_negative_scrap_duplicate_posting_and_plant_with_product(self):
        cases = (("ProductionBatches", "E2", -1), ("Investments", "A3", "CAP-001"), ("Investments", "E3", "P-1001"))
        for sheet, cell, value in cases:
            with self.subTest(cell=cell):
                original = self.blobs.copy()
                self.set_cell(sheet, cell, value)
                with self.assertRaises(WorkbookError):
                    self.run_analysis()
                self.blobs = original
