from importlib.metadata import distribution

import reporting_system_production_analyst


def test_distribution_includes_importable_package() -> None:
    package = distribution("reporting-system-production-analyst")

    assert package.metadata["Name"] == "reporting-system-production-analyst"
    assert reporting_system_production_analyst.__spec__ is not None
