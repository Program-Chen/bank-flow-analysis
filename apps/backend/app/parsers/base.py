from abc import ABC, abstractmethod
from pathlib import Path


class ParseResult(dict):
    pass


class BaseParser(ABC):
    @abstractmethod
    def parse(self, path: Path, *, project_id: str, source_file_id: str) -> ParseResult:
        raise NotImplementedError

