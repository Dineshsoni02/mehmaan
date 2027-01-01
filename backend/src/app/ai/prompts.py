"""Prompts are files with a version, so that every answer can be tied to its wording."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

FOLDER = Path(__file__).resolve().parent.parent / "prompts"


@dataclass(frozen=True)
class Prompt:
    name: str
    version: int
    text: str

    def __str__(self) -> str:
        return f"{self.name}@{self.version}"


@lru_cache
def prompt(name: str) -> Prompt:
    head, text = (FOLDER / f"{name}.md").read_text(encoding="utf-8").split("\n---\n", 1)
    return Prompt(name, int(head.removeprefix("version:")), text.strip())
