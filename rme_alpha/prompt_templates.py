# rme_alpha/prompt_templates.py
# Plantillas reverse-prompting para RME-DSL-1.0
#
# Genera el texto de usuario (prompt) que se enviaría al chat del AI Agent
# a partir de los metadatos de un chunk extraído de SQLite.
# Soporta plantillas dinámicas (gratuitas) y enriquecimiento opcional con Ollama.

from __future__ import annotations

from typing import Optional, Dict, Any, List
import random


# ---------------------------------------------------------------------------
# Plantillas dinámicas por bioma
# ---------------------------------------------------------------------------

BIOME_TEMPLATES: Dict[str, List[str]] = {
    'swamp_dark': [
        "Crea un chunk de bioma {biome} con {primary_brush}, agua estancada y vegetación densa.",
        "Genera un pantano oscuro con {primary_brush}, árboles muertos y barro.",
        "Diseña un área de {biome} con {primary_brush} y sombras profundas.",
    ],
    'venore_swamp': [
        "Crea un chunk de bioma {biome} con {primary_brush} y plantas de pantano.",
        "Genera un terreno pantanoso de Venore con {primary_brush} y vegetación húmeda.",
    ],
    'grass': [
        "Crea un chunk de bioma {biome} con {primary_brush} y hierba alta.",
        "Genera un prado de {biome} con {primary_brush} y flores silvestres.",
    ],
    'desert': [
        "Crea un chunk de bioma {biome} con {primary_brush} y arena fina.",
        "Genera un desierto de {biome} con {primary_brush} y cactus dispersos.",
    ],
    'forest': [
        "Crea un chunk de bioma {biome} con {primary_brush} y árboles frondosos.",
        "Genera un bosque de {biome} con {primary_brush} y sombra densa.",
    ],
    'default': [
        "Crea un chunk de bioma {biome} con {primary_brush}.",
        "Genera un área de {biome} con suelo de {primary_brush}.",
        "Diseña un chunk de {biome} usando {primary_brush} como suelo principal.",
    ],
}


# ---------------------------------------------------------------------------
# Plantillas por elemento del DSL
# ---------------------------------------------------------------------------

STRUCTURE_TEMPLATES = [
    "con una casa de {house_name}",
    "con una estructura de {house_name} y alquiler de {rent}",
]

NATURE_TEMPLATES = [
    "con {nature_brush} a una densidad de {density}",
    "con vegetación de {nature_brush}",
]

SPAWN_TEMPLATES = [
    "con criaturas de nivel {level_min} a {level_max}",
    "con spawns de {creatures} en rango {level_min}-{level_max}",
]

RAW_ACCENT_TEMPLATES = [
    "con accentos de {item_name} del tileset {tileset}",
    "con {count} unidades de {item_name} ({tileset})",
]


# ---------------------------------------------------------------------------
# Generador de prompts
# ---------------------------------------------------------------------------


class PromptTemplates:
    """Genera prompts de usuario a partir de metadatos de chunk."""

    def __init__(self, seed: Optional[int] = None):
        self._rng = random.Random(seed)

    def _pick(self, options: List[str]) -> str:
        return self._rng.choice(options)

    def _fill(self, template: str, ctx: Dict[str, Any]) -> str:
        """Rellena placeholders {clave} con valores del contexto."""
        result = template
        for key, value in ctx.items():
            result = result.replace('{' + key + '}', str(value))
        return result

    def generate(
        self,
        biome: str,
        primary_brush: str,
        style_profile: str = 'classic_tibia',
        secondary_brushes: Optional[List[Dict[str, Any]]] = None,
        structures: Optional[List[Dict[str, Any]]] = None,
        nature_and_doodads: Optional[List[Dict[str, Any]]] = None,
        raw_accents: Optional[List[Dict[str, Any]]] = None,
        spawns: Optional[Dict[str, Any]] = None,
        templates_override: Optional[Dict[str, List[str]]] = None,
    ) -> str:
        """Genera un prompt de usuario a partir de los metadatos del chunk.

        Combina plantillas dinámicas según los elementos presentes en el DSL.
        """
        ctx: Dict[str, Any] = {
            'biome': biome,
            'primary_brush': primary_brush,
            'style_profile': style_profile,
        }

        # Seleccionar plantilla base por bioma
        biome_templates = templates_override.get('biome', BIOME_TEMPLATES) if templates_override else BIOME_TEMPLATES
        available = biome_templates.get(biome, biome_templates['default'])
        prompt = self._fill(self._pick(available), ctx)

        # Añadir secundarios de suelo
        if secondary_brushes:
            for sb in secondary_brushes:
                brush_name = sb.get('brush', 'desconocido')
                coverage = sb.get('coverage', 0)
                prompt += f", con {brush_name} cubriendo {int(coverage * 100)}%"

        # Añadir estructuras
        if structures:
            for st in structures:
                if st.get('type') == 'house':
                    house = st.get('house', {})
                    name = house.get('name', 'casa')
                    rent = house.get('rent', '')
                    tpl = self._pick(STRUCTURE_TEMPLATES)
                    if rent:
                        tpl = tpl.replace('{rent}', str(rent))
                    prompt += f", {tpl.format(house_name=name, rent=rent)}"

        # Añadir naturaleza/doodads
        if nature_and_doodads:
            for nd in nature_and_doodads:
                brush_name = nd.get('brush', 'desconocido')
                density = nd.get('density', 0)
                prompt += f", con {brush_name} a densidad {density}"

        # Añadir accentos RAW
        if raw_accents:
            for ra in raw_accents:
                item_name = ra.get('item_name', 'desconocido')
                tileset = ra.get('tileset', 'desconocido')
                count = ra.get('count', 1)
                prompt += f", con {count} unidades de {item_name} ({tileset})"

        # Añadir spawns
        if spawns:
            profile = spawns.get('profile', 'balanced')
            level_range = spawns.get('level_range', [1, 10])
            creatures = spawns.get('creatures', [])
            creatures_str = ', '.join(creatures) if creatures else 'criaturas variadas'
            prompt += f", perfil de spawn {profile}, nivel {level_range[0]}-{level_range[1]}, criaturas: {creatures_str}"

        return prompt

    def generate_variants(
        self,
        biome: str,
        primary_brush: str,
        count: int = 3,
        **kwargs: Any,
    ) -> List[str]:
        """Genera `count` variantes del prompt para el mismo chunk."""
        return [self.generate(biome, primary_brush, **kwargs) for _ in range(count)]


# ---------------------------------------------------------------------------
# Enriquecimiento opcional con Ollama
# ---------------------------------------------------------------------------


def enrich_with_ollama(
    dsl_json: str,
    ollama_url: str = 'http://localhost:11434',
    model: str = 'llama3.2',
    num_variants: int = 2,
) -> List[str]:
    """Envía el JSON DSL a Ollama para generar variantes de prompt.

    Esta función es opcional y requiere Ollama instalado y ejecutándose.
    Devuelve una lista de prompts en lenguaje natural.
    """
    try:
        import urllib.request
        import json

        prompt = (
            "Dado el siguiente DSL de RME-DSL-1.0, genera "
            + str(num_variants) + " formas distintas de pedir este mismo mapa "
            + "en lenguaje natural (una técnica y otra casual). "
            + "Responde SOLO con una lista JSON de strings.\n\n"
            + dsl_json
        )

        payload = json.dumps({
            'model': model,
            'prompt': prompt,
            'stream': False,
            'format': 'json',
        }).encode('utf-8')

        req = urllib.request.Request(
            ollama_url + '/api/generate',
            data=payload,
            headers={'Content-Type': 'application/json'},
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode('utf-8'))
            response_text = data.get('response', '[]')
            try:
                variants = json.loads(response_text)
                if isinstance(variants, list):
                    return [str(v) for v in variants]
            except (json.JSONDecodeError, ValueError):
                pass
            return [response_text]
    except Exception:
        # Si Ollama no está disponible, devolver lista vacía (fallback silencioso)
        return []


def generate_prompt_from_chunk(
    chunk_meta: Dict[str, Any],
    chunk_layers: Dict[str, Any],
    seed: Optional[int] = None,
    use_ollama: bool = False,
) -> str:
    """Función de conveniencia: genera un prompt a partir de meta y layers de un chunk.

    Esta es la entrada principal para el paso 2 (reverse-prompt).
    """
    pt = PromptTemplates(seed=seed)

    biome = chunk_meta.get('biome', 'desconocido')
    primary_brush = chunk_layers.get('ground', {}).get('primary_brush', 'desconocido')
    style_profile = chunk_meta.get('style_profile', 'classic_tibia')

    prompt = pt.generate(
        biome=biome,
        primary_brush=primary_brush,
        style_profile=style_profile,
        secondary_brushes=chunk_layers.get('ground', {}).get('secondary_brushes'),
        structures=chunk_layers.get('structures'),
        nature_and_doodads=chunk_layers.get('nature_and_doodads'),
        raw_accents=chunk_layers.get('raw_accents'),
        spawns=chunk_layers.get('spawns'),
    )

    if use_ollama:
        import json
        dsl_json = json.dumps({'dsl': 'RME-DSL-1.0', 'meta': chunk_meta, 'layers': chunk_layers}, ensure_ascii=False)
        variants = enrich_with_ollama(dsl_json)
        if variants:
            prompt += ' | Variantes Ollama: ' + ' || '.join(variants)

    return prompt
