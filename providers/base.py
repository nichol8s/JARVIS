from collections.abc import Iterator
from typing import Protocol

Message = dict[str, str]


class ProviderError(Exception):
    """Safe diagnostic for presentation to the user."""


class Provider(Protocol):
    def health_check(self) -> None: ...
    def stream(self, messages: list[Message]) -> Iterator[str]: ...
