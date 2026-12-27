from __future__ import annotations

import json
from pathlib import Path

from fooddb.normalization.text import normalize_uk_search_text


class SynonymDictionary:
    """Bidirectional Ukrainian food synonym & colloquialism lookup."""

    def __init__(self, groups: list[list[str]] | None = None) -> None:
        self._groups: list[list[str]] = []
        self._term_to_group_ids: dict[str, set[int]] = {}
        if groups:
            for grp in groups:
                self.add_group(grp)

    def add_group(self, terms: list[str]) -> None:
        cleaned = [normalize_uk_search_text(t) for t in terms if t and normalize_uk_search_text(t)]
        if not cleaned:
            return
        gid = len(self._groups)
        self._groups.append(cleaned)
        for term in cleaned:
            self._term_to_group_ids.setdefault(term, set()).add(gid)

    @classmethod
    def from_json_file(cls, path: Path) -> "SynonymDictionary":
        data = json.loads(path.read_text(encoding="utf-8"))
        groups = data.get("groups", []) if isinstance(data, dict) else data
        return cls(groups=groups)

    def expand_text(self, text: str) -> list[str]:
        """Return matching synonyms for indexing alongside a product's names."""
        norm = normalize_uk_search_text(text)
        if not norm:
            return []
        found: set[str] = set()
        # Check exact phrase and individual words
        candidates = {norm}
        tokens = norm.split()
        candidates.update(tokens)
        for i in range(len(tokens) - 1):
            candidates.add(f"{tokens[i]} {tokens[i + 1]}")

        for cand in candidates:
            for gid in self._term_to_group_ids.get(cand, ()):
                for syn in self._groups[gid]:
                    if syn != cand:
                        found.add(syn)
        return sorted(found)

    def expand_query_term(self, term: str) -> list[str]:
        norm = normalize_uk_search_text(term)
        if not norm:
            return []
        out = [norm]
        for gid in self._term_to_group_ids.get(norm, ()):
            for syn in self._groups[gid]:
                if syn not in out:
                    out.append(syn)
        return out
