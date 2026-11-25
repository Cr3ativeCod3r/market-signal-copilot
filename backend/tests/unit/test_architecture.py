"""Architecture rules (import-linter contracts in pyproject.toml).

The first test checks the real code base. The second proves the
contracts have teeth: the same contracts, pointed at a throwaway package
that breaks each rule, must fail.
"""

import sys
import tomllib
from pathlib import Path

import pytest
from importlinter.cli import lint_imports

PYPROJECT = Path(__file__).parents[2] / "pyproject.toml"

PROBE_MODULES = {
    "repositories/prices.py": "from probe.infra import tables\n",
    "infra/tables.py": "",
    "features/clean.py": "from probe.repositories import prices\n",  # indirect leak
    "pipelines/features.py": "from probe.infra.tables import price_bars\n",
}
VIOLATIONS = {
    "pure-core": "features/clean.py",
    "features-read-as-of": "pipelines/features.py",
}


def test_codebase_honours_architecture_contracts() -> None:
    assert lint_imports(config_filename=str(PYPROJECT), no_cache=True) == 0


@pytest.mark.parametrize("contract", sorted(VIOLATIONS))
def test_contracts_fail_on_a_violation(
    contract: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    package = tmp_path / "probe"
    config = PYPROJECT.read_text().replace('"copilot', '"probe')
    contracts = tomllib.loads(config)["tool"]["importlinter"]["contracts"]
    named = {
        m
        for c in contracts
        for m in c["source_modules"] + c["forbidden_modules"]
        if m.startswith("probe.")
    }
    files = {"probe." + p.removesuffix(".py").replace("/", ".") for p in PROBE_MODULES}
    for module_name in named - files:  # every package a contract names must exist
        folder = tmp_path.joinpath(*module_name.split("."))
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "__init__.py").touch()
    for path, source in PROBE_MODULES.items():
        module = package / path
        module.parent.mkdir(parents=True, exist_ok=True)
        (module.parent / "__init__.py").touch()
        module.write_text(source)
    (package / "__init__.py").touch()
    (tmp_path / "pyproject.toml").write_text(config)
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.delitem(sys.modules, "probe", raising=False)

    def lint() -> int:
        return lint_imports(
            config_filename=str(tmp_path / "pyproject.toml"),
            limit_to_contracts=(contract,),
            no_cache=True,
            no_logo=True,
        )

    assert lint() == 1, f"{contract} missed {PROBE_MODULES[VIOLATIONS[contract]]!r}"
    (package / VIOLATIONS[contract]).write_text("")
    assert lint() == 0  # and passes once the offending import is gone
