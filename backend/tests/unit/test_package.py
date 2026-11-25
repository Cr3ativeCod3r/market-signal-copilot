import copilot


def test_package_exposes_version() -> None:
    assert copilot.__version__ == "0.1.0"
