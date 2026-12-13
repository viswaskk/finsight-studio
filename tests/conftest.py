import os
import sys
from collections.abc import Callable
from pathlib import Path

os.environ.setdefault("FINSIGHT_DISABLE_DOTENV", "1")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))


class FakePdfPage:
    """Test double for pypdf PageObject supporting both plain text and visitor callbacks."""

    def __init__(self, text: str = "", visitor_tokens: list[str] | None = None) -> None:
        self._text = text
        self._visitor_tokens = visitor_tokens if visitor_tokens is not None else text.splitlines()

    def extract_text(self, visitor_text: Callable | None = None, **_kwargs) -> str:
        if visitor_text is not None:
            for token in self._visitor_tokens:
                visitor_text(token, None, None, None, None)
        return self._text


class FakePdfReader:
    """Test double for pypdf.PdfReader supporting encryption and password checks."""

    def __init__(
        self,
        pages: list[FakePdfPage],
        encrypted: bool = False,
        valid_passwords: list[str] | None = None,
    ) -> None:
        self.pages = pages
        self.is_encrypted = encrypted
        self._valid_passwords = set(valid_passwords or [])

    def decrypt(self, password: str) -> int:
        if not self.is_encrypted or password in self._valid_passwords:
            return 1
        return 0
