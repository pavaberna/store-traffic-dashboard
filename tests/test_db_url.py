"""Az adatbázis-cím egységesítésének egységtesztje (a felhős szolgáltatók más előtagot adnak)."""

import pytest

from backend.db.session import normalize_url


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("postgresql://u:p@host:5432/db", "postgresql+psycopg://u:p@host:5432/db"),
        ("postgres://u:p@host/db", "postgresql+psycopg://u:p@host/db"),
        (
            "postgresql+psycopg://u:p@localhost:5433/db",
            "postgresql+psycopg://u:p@localhost:5433/db",
        ),
        ("sqlite:///:memory:", "sqlite:///:memory:"),
    ],
)
def test_normalize_url(raw: str, expected: str) -> None:
    """A Render-féle címből psycopg 3-as cím lesz; a már helyes cím nem változik."""
    assert normalize_url(raw) == expected
