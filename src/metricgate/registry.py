"""Registry: load, validate, and look up MetricSpecs from a directory of YAML files."""

from __future__ import annotations

import difflib
from pathlib import Path
from typing import Iterator, Optional, Union

import yaml

from .spec import MetricSpec


class RegistryError(ValueError):
    pass


class Registry:
    def __init__(self, specs: list[MetricSpec]):
        self._by_name: dict[str, MetricSpec] = {}
        self._by_alias: dict[str, str] = {}  # alias (lowercased) -> canonical name
        for spec in specs:
            if spec.name in self._by_name:
                raise RegistryError(f"duplicate metric name: {spec.name!r}")
            self._by_name[spec.name] = spec
        for spec in specs:
            for alias in spec.aliases:
                key = alias.lower()
                owner = self._by_alias.get(key)
                if owner is not None and owner != spec.name:
                    raise RegistryError(
                        f"alias {alias!r} claimed by both {owner!r} and {spec.name!r}"
                    )
                if key in self._by_name and key != spec.name:
                    raise RegistryError(
                        f"alias {alias!r} on {spec.name!r} collides with metric name {key!r}"
                    )
                self._by_alias[key] = spec.name
        # Deprecated metrics must point at a real successor, if they point at all.
        for spec in specs:
            if spec.successor and spec.successor not in self._by_name:
                raise RegistryError(
                    f"metric {spec.name!r}: successor {spec.successor!r} not in registry"
                )

    @classmethod
    def from_dir(cls, path: Union[str, Path]) -> "Registry":
        root = Path(path)
        if not root.is_dir():
            raise RegistryError(f"not a directory: {root}")
        specs: list[MetricSpec] = []
        files = sorted([*root.rglob("*.yaml"), *root.rglob("*.yml")])
        if not files:
            raise RegistryError(f"no metric YAML files under {root}")
        for f in files:
            try:
                doc = yaml.safe_load(f.read_text())
                specs.append(MetricSpec.model_validate(doc))
            except Exception as e:  # surface the offending file, not just the field
                raise RegistryError(f"{f}: {e}") from e
        return cls(specs)

    def get(self, name: str) -> Optional[MetricSpec]:
        """Look up by canonical name, then by alias (case-insensitive)."""
        spec = self._by_name.get(name)
        if spec is not None:
            return spec
        canonical = self._by_alias.get(name.lower())
        return self._by_name[canonical] if canonical else None

    def suggest(self, query: str, n: int = 3) -> list[str]:
        """Nearest governed metrics for a failed lookup — fuel for structured refusals."""
        universe = list(self._by_name) + list(self._by_alias)
        hits = difflib.get_close_matches(query.lower(), [u.lower() for u in universe], n=n, cutoff=0.4)
        out: list[str] = []
        for h in hits:
            canonical = self._by_alias.get(h, h)
            if canonical in self._by_name and canonical not in out:
                out.append(canonical)
        # Substring fallback: "revenue" should still suggest revenue_confirmed.
        if len(out) < n:
            q = query.lower()
            for name in self._by_name:
                if len(out) >= n:
                    break
                if (q in name.lower() or name.lower() in q) and name not in out:
                    out.append(name)
        return out[:n]

    def __iter__(self) -> Iterator[MetricSpec]:
        return iter(self._by_name.values())

    def __len__(self) -> int:
        return len(self._by_name)
