"""A szolgáltatási réteg saját hibatípusai."""


class NotFoundError(Exception):
    """A kért erőforrás nem létezik (API: 404)."""


class CounterUnavailableError(Exception):
    """A kamerarendszer nem érhető el vagy hibás választ adott (API: 502)."""
