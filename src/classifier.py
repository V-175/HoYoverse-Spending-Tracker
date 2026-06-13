"""Attribute purchases to a game using item-name matching with a self-learning
UID fallback.

Priority:
  1. Item name matches one of the per-game known-item lists.
  2. UID has been seen before with an unambiguous item -> inherit that game.
  3. Mark as 'Unknown' and log a warning.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

log = logging.getLogger(__name__)

Game = Literal["genshin", "hsr", "zzz", "Unknown"]
AttributionSource = Literal["item", "uid_learned", "unknown"]

# Strip quantity suffixes like "x6480", "×1990", "*8080".
_QUANTITY_RE = re.compile(r"[x×*]\s*\d[\d,]*\s*$", re.IGNORECASE)


@dataclass
class ItemMapping:
    games: dict[str, list[str]]
    aliases: dict[str, str]

    @classmethod
    def load(cls, path: str | Path) -> "ItemMapping":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        games = {
            g: [s.lower() for s in items]
            for g, items in data.items()
            if g in {"genshin", "hsr", "zzz"}
        }
        aliases = {k.lower(): v for k, v in data.get("aliases", {}).items()}
        return cls(games=games, aliases=aliases)


def _normalize(item: str) -> str:
    stripped = _QUANTITY_RE.sub("", item).strip()
    return re.sub(r"\s+", " ", stripped).lower()


def classify_by_item(item: str, mapping: ItemMapping) -> Game | None:
    """Return the game whose known-item list contains the item, or None."""
    normalized = _normalize(item)
    if normalized in mapping.aliases:
        return mapping.aliases[normalized]  # type: ignore[return-value]

    # Score by longest matching known item to disambiguate overlaps like
    # "Battle Pass" vs "Sojourner's Battle Pass".
    best: tuple[int, Game] | None = None
    for game, known_items in mapping.games.items():
        for known in known_items:
            if known in normalized:
                score = len(known)
                if best is None or score > best[0]:
                    best = (score, game)  # type: ignore[assignment]
    return best[1] if best else None


def classify(
    item: str,
    uid: str,
    receipt_id: str,
    mapping: ItemMapping,
    *,
    get_uid_game,
    set_uid_game,
) -> tuple[Game, AttributionSource]:
    """Classify a single purchase.

    The two callables are injected so the classifier doesn't have to import the
    Database type directly — keeps tests easy.
    """
    by_item = classify_by_item(item, mapping)
    if by_item:
        # Lock this UID to the matched game (no-op if already locked).
        set_uid_game(uid, by_item, receipt_id)
        return by_item, "item"

    learned = get_uid_game(uid)
    if learned:
        return learned, "uid_learned"

    log.warning(
        "Unable to classify purchase: item=%r uid=%s receipt_id=%s — add the item "
        "to config/item_mapping.json and run --reclassify",
        item,
        uid,
        receipt_id,
    )
    return "Unknown", "unknown"


GAME_DISPLAY_NAMES = {
    "genshin": "Genshin Impact",
    "hsr": "Honkai: Star Rail",
    "zzz": "Zenless Zone Zero",
    "Unknown": "Unknown",
}


def display_name(game: str) -> str:
    return GAME_DISPLAY_NAMES.get(game, game)
