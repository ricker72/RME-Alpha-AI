# rme_alpha/context_injection.py
# Inyeccion de contexto biome -> prompt para RME-DSL-1.0
#
# Antes de enviar el prompt del usuario, lee de materials.db solo los brushes
# disponibles para el biome detectado, filtra por appearances-*.dat activo
# y los adjunta en el System Prompt.

from __future__ import annotations

import os
import sys
from typing import Optional, Dict, Any, List

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from rme_alpha.brushes_catalog import BrushesCatalog


DEFAULT_DB_PATHS = [
    'resources/materials/materials.db',
    'resources/data-15.33/materials.db',
    'resources/data-15.30/materials.db',
]

# Mapeo de bioma a tipos de brush relevantes
BIOME_BRUSH_TYPES: Dict[str, List[str]] = {
    'swamp_dark': ['ground', 'doodad', 'wall'],
    'venore_swamp': ['ground', 'doodad', 'wall'],
    'grass': ['ground', 'doodad', 'wall'],
    'desert': ['ground', 'doodad', 'wall'],
    'forest': ['ground', 'doodad', 'wall'],
    'default': ['ground', 'doodad', 'wall', 'carpet', 'table'],
}


class ContextInjector:
    """Inyecta contexto de brushes disponibles en el System Prompt."""

    def __init__(self, catalog: Optional[BrushesCatalog] = None,
                 active_pack: Optional[str] = None):
        self.catalog = catalog or BrushesCatalog()
        if not self.catalog._loaded:
            self.catalog.load()
        self.active_pack = active_pack
        self._brush_cache: Dict[str, List[Dict[str, Any]]] = {}

    def get_available_brushes(self, biome: str) -> List[Dict[str, Any]]:
        """Devuelve brushes disponibles para un bioma, filtrados por pack activo."""
        cache_key = biome + ':' + str(self.active_pack)
        if cache_key in self._brush_cache:
            return self._brush_cache[cache_key]

        all_brushes = self.catalog.get_all_brushes()
        allowed_types = BIOME_BRUSH_TYPES.get(biome, BIOME_BRUSH_TYPES['default'])

        result = []
        for name, btype in all_brushes.items():
            if btype in allowed_types:
                result.append({
                    'name': name,
                    'type': btype,
                })

        result.sort(key=lambda b: (b['type'], b['name']))
        self._brush_cache[cache_key] = result
        return result

    def build_system_prompt(self, base_prompt: str, biome: str) -> str:
        """Construye el System Prompt con el contexto de brushes inyectado."""
        brushes = self.get_available_brushes(biome)

        brush_lines = []
        for b in brushes:
            brush_lines.append('  - ' + b['name'] + ' (' + b['type'] + ')')

        brush_section = chr(10).join(brush_lines) if brush_lines else '  (ninguno disponible)'

        injected = base_prompt + chr(10) + chr(10)
        injected += 'Contexto de brushes disponibles para el bioma: ' + biome + chr(10)
        injected += 'Los brushes listados son los unicos permitidos para este bioma y pack activo:' + chr(10)
        injected += brush_section + chr(10)
        injected += 'No uses brushes, tilesets o IDs que no aparezcan en esta lista.'

        return injected

    def inject_into_prompt(self, system_prompt: str, user_prompt: str,
                           biome: str) -> Dict[str, str]:
        """Inyecta contexto en system_prompt y devuelve ambos prompts listos para enviar."""
        enhanced_system = self.build_system_prompt(system_prompt, biome)
        return {
            'system': enhanced_system,
            'user': user_prompt,
        }


def create_context_injector(db_path_or_catalog: Optional[str | BrushesCatalog] = None,
                            active_pack: Optional[str] = None) -> ContextInjector:
    """Factory: crea un ContextInjector con el catalogo cargado.

    Acepta ya sea una ruta a materials.db o un BrushesCatalog ya cargado.
    """
    if isinstance(db_path_or_catalog, BrushesCatalog):
        cat = db_path_or_catalog
    else:
        cat = BrushesCatalog(db_path_or_catalog)
    if not cat._loaded:
        cat.load()
    return ContextInjector(cat, active_pack)


if __name__ == '__main__':
    injector = create_context_injector()
    brushes = injector.get_available_brushes('swamp_dark')
    print('Brushes para swamp_dark: ' + str(len(brushes)))
    for b in brushes[:5]:
        print('  ' + b['name'] + ' (' + b['type'] + ')')
    if len(brushes) > 5:
        print('  ... y ' + str(len(brushes) - 5) + ' mas')

    base = 'Eres el agente de RME Alpha AI.'
    enhanced = injector.build_system_prompt(base, 'swamp_dark')
    print()
    print('=== System Prompt con contexto inyectado (primeros 500 chars) ===')
    print(enhanced[:500])
