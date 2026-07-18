from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_legacy_editable_install_has_nuc_router_setup_py_shim() -> None:
    setup_py = ROOT / "setup.py"

    assert setup_py.exists()
    content = setup_py.read_text(encoding="utf-8")
    assert 'name="nuc-router-lab"' in content
    assert 'version="0.1.0"' in content
    assert "nuc-router=nuc_router.cli:main" in content
    assert "portfolio" not in content


def test_project_metadata_matches_nuc_router_product() -> None:
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")

    assert 'name = "nuc-router-lab"' in pyproject
    assert 'version = "0.1.0"' in pyproject
    assert 'nuc-router = "nuc_router.cli:main"' in pyproject
    assert "portfolio" not in pyproject


def test_legacy_package_is_absent() -> None:
    assert not (ROOT / "src" / "portfolio_agent").exists()
