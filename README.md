# reporting-system-production-analyst

Production workbook analysis for the board reporting supervisor. Version 0.2.0 implements the RS-01 `ProductionInput` and `ProductionOutput` contracts.

## Calling the analyst

```python
from reporting_system_production_analyst import analyze

# read_blob(blob_name, version_id) returns bytes for that exact version.
result = analyze(request, read_blob)
finance_input = result.handoff
product_month_details = result.product_months
```

Pass the period, comparator, run ID and pinned workbook and product references in the request. The analyst requires one closed departmental workbook for every month in the union of both periods. An empty closed month reconciles to zero. A missing month raises `WorkbookError`. Money is calculated with Decimal before converting the handoff to JSON numbers. Evidence records carry the blob name, version, sheet and original posting ID.

Production costs comprise materials, labor and assigned overhead. Divide their sum by total good units for the month, rounded half-up to grosze. Zero output gives an undefined unit cost. Plant investments are aggregated separately and product-specific investments remain attributable to their product.

## Development

Use Python 3.14 and uv. Obtain the same immutable reporting fixtures used by CI. When a supervisor checkout is already available, set `RS_CONTRACT_DIR` to its `contracts/v1` directory.

```sh
git clone https://github.com/MichalBoczula/reporting-system-supervisor.git .reference
git -C .reference checkout 845251ac867ca2cd02ab1c433988dc9b43e48bee
uv sync --locked
uv run --locked ruff format --check src tests
uv run --locked ruff check src tests
uv run --locked pytest
uv build
```

CI smoke-tests the installed wheel and publishes the versioned artifact. See [distribution](docs/distribution.md).
