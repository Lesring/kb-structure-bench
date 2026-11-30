"""Offline token counts from the DeepSeek API tokenizer zip.

The API usage field is the source of truth when a response includes it.
This tokenizer is only for counts the API did not return, and for sizing
the pre-experiment budget before any paid call. Do not average the two.
"""

from __future__ import annotations

import hashlib
import zipfile
from pathlib import Path

TOKENIZER_ZIP_URL = "https://cdn.deepseek.com/api-docs/deepseek_v4_tokenizer.zip"
TOKENIZER_ZIP_SHA256 = "e7310d1dafe0a86d8a5629fe78a7c763760f651db9b8682718a1781dcd6fe495"
TOKENIZER_ZIP_BYTES = 1911504
TOKENIZER_DIR_NAME = "deepseek_v4_tokenizer"


class TokenizerUnavailable(FileNotFoundError):
    pass


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def default_tokenizer_dir(root: Path | None = None) -> Path:
    base = root or Path("data") / "tokenizers"
    return Path(base) / TOKENIZER_DIR_NAME


def install_tokenizer_zip(zip_path: Path, dest_parent: Path) -> Path:
    """Unpack a zip already checked against ``TOKENIZER_ZIP_SHA256``."""
    digest = sha256_file(zip_path)
    if digest != TOKENIZER_ZIP_SHA256:
        raise ValueError(
            f"tokenizer zip sha256 {digest} != {TOKENIZER_ZIP_SHA256}"
        )
    dest_parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as archive:
        names = archive.namelist()
        if not any(name.endswith("tokenizer.json") for name in names):
            raise ValueError("tokenizer zip has no tokenizer.json")
        archive.extractall(dest_parent)
    dest = dest_parent / TOKENIZER_DIR_NAME
    if not (dest / "tokenizer.json").is_file():
        raise ValueError(f"unpacked tokenizer is missing {dest / 'tokenizer.json'}")
    return dest


def fetch_tokenizer(dest_parent: Path, *, url: str = TOKENIZER_ZIP_URL) -> Path:
    """Download the official zip. This is not a chat-completions call."""
    import urllib.request

    dest_parent.mkdir(parents=True, exist_ok=True)
    blob_path = dest_parent / "deepseek_v4_tokenizer.zip"
    request = urllib.request.Request(url, headers={"User-Agent": "kb-structure-bench"})
    with urllib.request.urlopen(request, timeout=120) as response:
        blob_path.write_bytes(response.read())
    return install_tokenizer_zip(blob_path, dest_parent)


class OfficialTokenizer:
    """``tokenizer.json`` from the API docs zip, with no BOS or EOS added.

    ``tokenizer_config.json`` in that zip sets ``add_bos_token`` and
    ``add_eos_token`` to false. Counts use ``tokenizers.Tokenizer.from_file``
    on ``tokenizer.json`` and do not call the chat template.
    """

    name = "deepseek_v4_tokenizer"
    source = "official_tokenizer"

    def __init__(self, directory: Path):
        path = Path(directory) / "tokenizer.json"
        if not path.is_file():
            raise TokenizerUnavailable(
                f"official tokenizer not found at {path}. "
                "Run: python3 -m kbbench fetch-tokenizer"
            )
        from tokenizers import Tokenizer

        self._tok = Tokenizer.from_file(str(path))
        self._tok.no_truncation()
        self.path = path

    def count(self, text: str) -> int:
        if not text:
            return 0
        return len(self._tok.encode(text).ids)

    def truncate(self, text: str, max_tokens: int) -> str:
        """Return a prefix whose token count is at most ``max_tokens``."""
        if max_tokens < 1 or not text:
            return ""
        enc = self._tok.encode(text)
        if len(enc.ids) <= max_tokens:
            return text
        end = enc.offsets[max_tokens - 1][1]
        prefix = text[:end]
        while prefix and self.count(prefix) > max_tokens:
            prefix = prefix[:-1]
        return prefix
