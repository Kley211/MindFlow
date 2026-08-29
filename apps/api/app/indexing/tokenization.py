from typing import Protocol

import tiktoken


class TokenCounter(Protocol):
    def count(self, text: str) -> int: ...


class TiktokenTokenCounter:
    def __init__(self, encoding_name: str) -> None:
        self.encoding = tiktoken.get_encoding(encoding_name)

    def count(self, text: str) -> int:
        return len(self.encoding.encode(text, disallowed_special=()))
