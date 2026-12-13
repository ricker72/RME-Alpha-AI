"""Optional cached TibiaWiki/TibiaData knowledge bridge; never resolves client IDs."""

from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path
from typing import Any

import requests


class TibiaExternalKnowledge:
    def __init__(self, root: str | Path = ".") -> None:
        self.root = Path(root).resolve()
        self.cache_path = self.root / "exports" / "tibia_external_cache.json"
        self.wiki_url = os.environ.get("RME_TIBIAWIKI_API_URL", "").rstrip("/")
        self.tibiadata_url = os.environ.get("RME_TIBIADATA_API_URL", "https://api.tibiadata.com/v4").rstrip("/")

    def query(self, term: str, *, limit: int = 8) -> dict[str, Any]:
        cached = self._load_cache()
        key = " ".join(str(term).casefold().split())
        if key in cached:
            return cached[key]
        result = {"term": term, "status": "NOT_CONFIGURED", "sources": [], "records": []}
        if self.wiki_url:
            result["sources"].append("tibiawiki")
            result["records"].extend(self._get_json(f"{self.wiki_url}/api/search", {"q": term, "limit": limit}))
        result["policy"] = "lore and gameplay evidence only; no client item IDs"
        cached[key] = result
        self._save_cache(cached)
        return result

    def _get_json(self, url: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        try:
            response = requests.get(url, params=params, timeout=8)
            response.raise_for_status()
            payload = response.json()
            return payload if isinstance(payload, list) else [payload]
        except (requests.RequestException, ValueError):
            return []

    def _load_cache(self) -> dict[str, Any]:
        try:
            return json.loads(self.cache_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _save_cache(self, value: dict[str, Any]) -> None:
        try:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            self.cache_path.write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
