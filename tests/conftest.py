import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from fixtures.make_pdfs import EXPECTED, build_all  # noqa: E402


@pytest.fixture(scope="session")
def pdfs(tmp_path_factory) -> dict[str, Path]:
    return build_all(tmp_path_factory.mktemp("pdfs"))


@pytest.fixture(scope="session")
def expected():
    return EXPECTED
