from __future__ import annotations

from .appearance_provider import Appearance, AppearanceProvider


class AppearanceResolver:
    def __init__(self, provider: AppearanceProvider) -> None:
        self.provider = provider
        self._diagnostics: list[str] = []

    def resolve(self, item_id: int | None) -> Appearance | None:
        return self.resolve_category(item_id, 1)

    def resolve_category(self, appearance_id: int | None, category: int = 1) -> Appearance | None:
        """Resolve one appearance from an explicit Canary category.

        Object/item IDs live in category 1; outfit lookTypes in category 2
        (effects 3, missiles 4). The namespaces are independent, so a lookType
        must never be resolved as an object ID.
        """
        if appearance_id is None:
            self._diagnostics.append("missing item id for appearance resolution")
            return None
        appearance = self.provider.get(appearance_id, category)
        if appearance is None:
            self._diagnostics.append(f"missing appearance: category={category} id={appearance_id}")
        return appearance

    def diagnostics(self) -> tuple[str, ...]:
        return tuple(self._diagnostics) + self.provider.diagnostics()
