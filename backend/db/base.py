"""Az ORM-modellek közös ősosztálya."""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Minden táblamodell ebből származik; a metaadatai alapján jön létre a séma."""
