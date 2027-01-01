"""Sentence vectors from a small multilingual model on this machine's CPU.

Nothing leaves the machine and no key is needed. The files are about 135 MB and are not in
git: `make search-model` fetches them, pinned to one commit and checked by hash. Without
them menu search uses keywords only.
"""

from __future__ import annotations

import asyncio
import hashlib
import os
import sys
import urllib.request
from pathlib import Path
from typing import Any, Protocol

import numpy as np

REPO = "intfloat/multilingual-e5-small"  # MIT licence
COMMIT = "614241f622f53c4eeff9890bdc4f31cfecc418b3"
NAME = f"{REPO}@{COMMIT[:8]}:int8"  # kept beside each vector
SIZE = 384
FILES = {
    "onnx/model_qint8_avx512_vnni.onnx": (
        "model.onnx",
        "dd476dd0c2514e9b9be83aeb3853fac0763e0bdf4a71645407587d77c48a2d88",
    ),
    "onnx/tokenizer.json": (
        "tokenizer.json",
        "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39",
    ),
}
MAX_TOKENS = 128


class Embedder(Protocol):
    name: str
    size: int

    async def query(self, text: str) -> list[float]: ...

    async def passages(self, texts: list[str]) -> list[list[float]]: ...


class LocalEmbedder:
    name = NAME
    size = SIZE

    def __init__(self, folder: Path) -> None:
        import onnxruntime
        from tokenizers import Tokenizer, Truncation

        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = 2  # the API and the database share this CPU
        self._session: Any = onnxruntime.InferenceSession(
            str(folder / "model.onnx"), options, providers=["CPUExecutionProvider"]
        )
        self._inputs = {i.name for i in self._session.get_inputs()}
        tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
        tokenizer.truncation = Truncation(max_length=MAX_TOKENS)
        self._tokenizer = tokenizer.compile()

    def _embed(self, text: str) -> list[float]:
        """One text at a time. The model's 8-bit numbers are scaled by what is in the batch,
        so in a batch the vector of a dish would depend on its neighbours."""
        ids = np.array([self._tokenizer.encode(text).ids], dtype=np.int64)
        feed = {
            "input_ids": ids,
            "attention_mask": np.ones_like(ids),
            "token_type_ids": np.zeros_like(ids),
        }
        hidden = self._session.run(None, {k: v for k, v in feed.items() if k in self._inputs})[0]
        # The model card's recipe: mean over the tokens, then length 1.
        mean = hidden[0].mean(axis=0)
        mean /= np.linalg.norm(mean)
        result: list[float] = mean.astype(float).tolist()
        return result

    # The model was trained with these two prefixes and is worse without them.
    async def query(self, text: str) -> list[float]:
        return await asyncio.to_thread(self._embed, f"query: {text}")

    async def passages(self, texts: list[str]) -> list[list[float]]:
        return [await asyncio.to_thread(self._embed, f"passage: {t}") for t in texts]


def load(folder: str) -> LocalEmbedder | None:
    path = Path(folder)
    if not folder or not all((path / name).exists() for name, _ in FILES.values()):
        return None
    return LocalEmbedder(path)


def fetch(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for remote, (name, expected) in FILES.items():
        target = folder / name
        if target.exists() and _sha256(target) == expected:
            continue
        partial = target.with_suffix(".part")
        url = f"https://huggingface.co/{REPO}/resolve/{COMMIT}/{remote}"
        with urllib.request.urlopen(url, timeout=60) as source, partial.open("wb") as out:
            while chunk := source.read(1 << 20):
                out.write(chunk)
        if _sha256(partial) != expected:
            partial.unlink()
            raise SystemExit(f"{name}: the download does not match its known hash")
        partial.replace(target)
    print(f"search model ready in {folder}")


def _sha256(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


if __name__ == "__main__":
    fetch(Path(sys.argv[1] if len(sys.argv) > 1 else os.environ["SEARCH_MODEL_DIR"]))
