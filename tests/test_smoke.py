"""Gate 1 check: the package imports. Replaced by real tests as each module lands."""

import windfc
import windfc.agent


def test_package_imports() -> None:
    assert windfc.__version__
