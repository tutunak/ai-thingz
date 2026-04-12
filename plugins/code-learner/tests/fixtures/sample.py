"""Sample Python fixture for construct detection tests."""

import asyncio


def greet(name: str) -> str:
    """Return a greeting string."""
    return f"Hello, {name}!"


async def fetch_data(url: str) -> bytes:
    """Async function that simulates fetching data."""
    await asyncio.sleep(0)
    return b"data"


class DataProcessor:
    """A simple data processor class."""

    def __init__(self, data: bytes) -> None:
        self.data = data

    def process(self) -> str:
        return self.data.decode("utf-8")
