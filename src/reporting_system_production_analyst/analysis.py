"""Reconcile production and investment postings and construct the Finance handoff."""

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from .workbooks import CENT, BlobReader, money, reconcile, records, submissions


@dataclass
class ProductionTotals:
    good: int = 0
    scrap: int = 0
    materials: Decimal = Decimal(0)
    labor: Decimal = Decimal(0)
    overhead: Decimal = Decimal(0)
    investment: Decimal = Decimal(0)
    evidence: list[dict] = field(default_factory=list)

    @property
    def cost(self):
        return self.materials + self.labor + self.overhead


@dataclass
class Investment:
    amount: Decimal = Decimal(0)
    evidence: list[dict] = field(default_factory=list)


@dataclass
class ProductionAnalysis:
    handoff: dict
    product_months: list[dict]


def analyze(request: dict, read_blob: BlobReader) -> ProductionAnalysis:
    """Resolve immutable blob versions through read_blob(name, version_id)."""
    buckets = defaultdict(ProductionTotals)
    plant = defaultdict(Investment)
    for ref, book, month, products, seen in submissions(request, read_blob, "Production"):
        totals = Counter()
        for row in records(book, "ProductionBatches", "batch_id", "completion_date", month, products, seen):
            group = buckets[month, row["product_id"]]
            group.good += row["good_units"]
            group.scrap += row["scrap_units"]
            group.materials += row["materials_pln"]
            group.labor += row["labor_pln"]
            group.overhead += row["overhead_pln"]
            group.evidence.append({**ref, "sheet": "ProductionBatches", "row_id": row["batch_id"]})
            totals["good_units"] += row["good_units"]
            totals["production_cost_pln"] += row["materials_pln"] + row["labor_pln"] + row["overhead_pln"]
        for row in records(book, "Investments", "posting_id", "posting_date", month, products, seen):
            evidence = {**ref, "sheet": "Investments", "row_id": row["posting_id"]}
            if row["scope"] == "Plant":
                plant[month].amount += row["amount_pln"]
                plant[month].evidence.append(evidence)
            else:
                group = buckets[month, row["product_id"]]
                group.investment += row["amount_pln"]
                group.evidence.append(evidence)
            totals["investment_pln"] += row["amount_pln"]
        reconcile(book, "Production", totals)

    rows = []
    details = []
    for (month, product), group in sorted(buckets.items()):
        row = {
            "month": month,
            "product_id": product,
            "good_units": group.good,
            "production_cost_pln": money(group.cost),
            "direct_investment_pln": money(group.investment),
            "evidence": group.evidence,
        }
        rows.append(row)
        unit_cost = (group.cost / group.good).quantize(CENT, rounding=ROUND_HALF_UP) if group.good else None
        details.append(
            {
                **row,
                "scrap_units": group.scrap,
                "materials_pln": money(group.materials),
                "labor_pln": money(group.labor),
                "overhead_pln": money(group.overhead),
                "cost_per_good_unit_pln": None if unit_cost is None else money(unit_cost),
            }
        )
    investments = [
        {"month": month, "amount_pln": money(group.amount), "evidence": group.evidence}
        for month, group in sorted(plant.items())
    ]
    return ProductionAnalysis({"run_id": request["run_id"], "rows": rows, "plant_investments": investments}, details)
