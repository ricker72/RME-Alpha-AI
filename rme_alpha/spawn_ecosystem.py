# rme_alpha/spawn_ecosystem.py
# Ecosistema de spawns con dificultad para RME-DSL-1.0
#
# Define spawns de criaturas por bioma, nivel y dificultad.
# Incluye perfiles easy/balanced/hard/raid, rangos de nivel,
# densidades por 100 tiles y facciones para coherencia temática.

from __future__ import annotations

from typing import Optional, Dict, Any, List
import random


# ---------------------------------------------------------------------------
# Tabla de spawns por bioma y perfil de dificultad
# ---------------------------------------------------------------------------

SPAWN_TABLE: Dict[str, Dict[str, List[Dict[str, Any]]]] = {
    'swamp': {
        'easy': [
            {'creature': 'Giant Spider', 'level_range': [5, 12], 'density': 0.05, 'faction': 'beast'},
            {'creature': 'Swamp Troll', 'level_range': [20, 35], 'density': 0.02, 'faction': 'troll'},
        ],
        'balanced': [
            {'creature': 'Swamp Troll', 'level_range': [20, 35], 'density': 0.04, 'faction': 'troll'},
            {'creature': 'Bog Raider', 'level_range': [40, 60], 'density': 0.03, 'faction': 'undead'},
            {'creature': 'Giant Spider', 'level_range': [5, 12], 'density': 0.03, 'faction': 'beast'},
        ],
        'hard': [
            {'creature': 'Bog Raider', 'level_range': [40, 60], 'density': 0.05, 'faction': 'undead'},
            {'creature': 'Dragon Lord', 'level_range': [100, 150], 'density': 0.01, 'faction': 'dragon'},
            {'creature': 'Swamp Troll', 'level_range': [20, 35], 'density': 0.03, 'faction': 'troll'},
        ],
        'raid': [
            {'creature': 'Dragon Lord', 'level_range': [100, 150], 'density': 0.02, 'faction': 'dragon'},
            {'creature': 'Demon', 'level_range': [200, 300], 'density': 0.01, 'faction': 'demon'},
        ],
    },
    'swamp_dark': {
        'easy': [
            {'creature': 'Giant Spider', 'level_range': [10, 18], 'density': 0.06, 'faction': 'beast'},
        ],
        'balanced': [
            {'creature': 'Swamp Troll', 'level_range': [25, 40], 'density': 0.05, 'faction': 'troll'},
            {'creature': 'Bog Raider', 'level_range': [45, 65], 'density': 0.04, 'faction': 'undead'},
            {'creature': 'Giant Spider', 'level_range': [10, 18], 'density': 0.03, 'faction': 'beast'},
        ],
        'hard': [
            {'creature': 'Bog Raider', 'level_range': [45, 65], 'density': 0.06, 'faction': 'undead'},
            {'creature': 'Dragon Lord', 'level_range': [110, 160], 'density': 0.015, 'faction': 'dragon'},
        ],
        'raid': [
            {'creature': 'Dragon Lord', 'level_range': [110, 160], 'density': 0.025, 'faction': 'dragon'},
            {'creature': 'Demon', 'level_range': [250, 350], 'density': 0.01, 'faction': 'demon'},
        ],
    },
    'venore_swamp': {
        'easy': [
            {'creature': 'Giant Spider', 'level_range': [8, 15], 'density': 0.04, 'faction': 'beast'},
        ],
        'balanced': [
            {'creature': 'Swamp Troll', 'level_range': [22, 38], 'density': 0.04, 'faction': 'troll'},
            {'creature': 'Bog Raider', 'level_range': [42, 62], 'density': 0.03, 'faction': 'undead'},
        ],
        'hard': [
            {'creature': 'Bog Raider', 'level_range': [42, 62], 'density': 0.05, 'faction': 'undead'},
            {'creature': 'Dragon Lord', 'level_range': [105, 155], 'density': 0.01, 'faction': 'dragon'},
        ],
        'raid': [
            {'creature': 'Dragon Lord', 'level_range': [105, 155], 'density': 0.02, 'faction': 'dragon'},
        ],
    },
    'grass': {
        'easy': [
            {'creature': 'Rat', 'level_range': [1, 5], 'density': 0.08, 'faction': 'beast'},
            {'creature': 'Rotworm', 'level_range': [3, 8], 'density': 0.06, 'faction': 'beast'},
        ],
        'balanced': [
            {'creature': 'Rotworm', 'level_range': [3, 8], 'density': 0.05, 'faction': 'beast'},
            {'creature': 'Cave Rat', 'level_range': [10, 15], 'density': 0.04, 'faction': 'beast'},
            {'creature': 'Orc', 'level_range': [15, 25], 'density': 0.03, 'faction': 'humanoid'},
        ],
        'hard': [
            {'creature': 'Orc', 'level_range': [15, 25], 'density': 0.06, 'faction': 'humanoid'},
            {'creature': 'Orc Warrior', 'level_range': [30, 45], 'density': 0.04, 'faction': 'humanoid'},
            {'creature': 'Dragon', 'level_range': [80, 120], 'density': 0.01, 'faction': 'dragon'},
        ],
        'raid': [
            {'creature': 'Dragon', 'level_range': [80, 120], 'density': 0.02, 'faction': 'dragon'},
            {'creature': 'Dragon Lord', 'level_range': [120, 180], 'density': 0.01, 'faction': 'dragon'},
        ],
    },
    'forest': {
        'easy': [
            {'creature': 'Wolf', 'level_range': [5, 10], 'density': 0.05, 'faction': 'beast'},
        ],
        'balanced': [
            {'creature': 'Wolf', 'level_range': [5, 10], 'density': 0.04, 'faction': 'beast'},
            {'creature': 'Elf Archer', 'level_range': [20, 30], 'density': 0.03, 'faction': 'humanoid'},
            {'creature': 'Bear', 'level_range': [15, 25], 'density': 0.03, 'faction': 'beast'},
        ],
        'hard': [
            {'creature': 'Elf Archer', 'level_range': [20, 30], 'density': 0.05, 'faction': 'humanoid'},
            {'creature': 'Dragon', 'level_range': [90, 140], 'density': 0.01, 'faction': 'dragon'},
        ],
        'raid': [
            {'creature': 'Dragon', 'level_range': [90, 140], 'density': 0.02, 'faction': 'dragon'},
        ],
    },
    'desert': {
        'easy': [
            {'creature': 'Scarab', 'level_range': [8, 15], 'density': 0.04, 'faction': 'beast'},
        ],
        'balanced': [
            {'creature': 'Scarab', 'level_range': [8, 15], 'density': 0.05, 'faction': 'beast'},
            {'creature': 'Cobra', 'level_range': [20, 30], 'density': 0.03, 'faction': 'beast'},
        ],
        'hard': [
            {'creature': 'Cobra', 'level_range': [20, 30], 'density': 0.05, 'faction': 'beast'},
            {'creature': 'Dragon', 'level_range': [100, 150], 'density': 0.01, 'faction': 'dragon'},
        ],
        'raid': [
            {'creature': 'Dragon', 'level_range': [100, 150], 'density': 0.02, 'faction': 'dragon'},
        ],
    },
    'city': {
        'easy': [
            {'creature': 'Cat', 'level_range': [1, 3], 'density': 0.02, 'faction': 'beast'},
        ],
        'balanced': [
            {'creature': 'Cat', 'level_range': [1, 3], 'density': 0.01, 'faction': 'beast'},
            {'creature': 'Guard', 'level_range': [20, 30], 'density': 0.03, 'faction': 'humanoid'},
        ],
        'hard': [
            {'creature': 'Guard', 'level_range': [20, 30], 'density': 0.05, 'faction': 'humanoid'},
        ],
        'raid': [],
    },
    'dungeon': {
        'easy': [
            {'creature': 'Skeleton', 'level_range': [10, 20], 'density': 0.06, 'faction': 'undead'},
        ],
        'balanced': [
            {'creature': 'Skeleton', 'level_range': [10, 20], 'density': 0.05, 'faction': 'undead'},
            {'creature': 'Ghoul', 'level_range': [25, 40], 'density': 0.04, 'faction': 'undead'},
            {'creature': 'Demon Skeleton', 'level_range': [50, 70], 'density': 0.02, 'faction': 'undead'},
        ],
        'hard': [
            {'creature': 'Demon Skeleton', 'level_range': [50, 70], 'density': 0.05, 'faction': 'undead'},
            {'creature': 'Lich', 'level_range': [100, 140], 'density': 0.02, 'faction': 'undead'},
        ],
        'raid': [
            {'creature': 'Lich', 'level_range': [100, 140], 'density': 0.03, 'faction': 'undead'},
            {'creature': 'Demon', 'level_range': [200, 300], 'density': 0.01, 'faction': 'demon'},
        ],
    },
    'temple': {
        'easy': [],
        'balanced': [
            {'creature': 'Priest', 'level_range': [30, 50], 'density': 0.02, 'faction': 'humanoid'},
        ],
        'hard': [
            {'creature': 'Priest', 'level_range': [30, 50], 'density': 0.04, 'faction': 'humanoid'},
            {'creature': 'Demon', 'level_range': [150, 250], 'density': 0.01, 'faction': 'demon'},
        ],
        'raid': [
            {'creature': 'Demon', 'level_range': [150, 250], 'density': 0.02, 'faction': 'demon'},
        ],
    },
}

DEFAULT_SPAWN = {
    'easy': [{'creature': 'Rat', 'level_range': [1, 5], 'density': 0.05, 'faction': 'beast'}],
    'balanced': [{'creature': 'Orc', 'level_range': [15, 25], 'density': 0.03, 'faction': 'humanoid'}],
    'hard': [{'creature': 'Dragon', 'level_range': [80, 120], 'density': 0.01, 'faction': 'dragon'}],
    'raid': [{'creature': 'Dragon Lord', 'level_range': [120, 180], 'density': 0.01, 'faction': 'dragon'}],
}

VALID_SPAWN_PROFILES = {'easy', 'balanced', 'hard', 'raid'}
VALID_FACTIONS = {'beast', 'undead', 'dragon', 'demon', 'humanoid', 'troll'}


# ---------------------------------------------------------------------------
# Clase principal
# ---------------------------------------------------------------------------

class SpawnEcosystem:
    """Gestiona spawns de criaturas por bioma, perfil de dificultad y nivel."""

    def __init__(self, seed: Optional[int] = None):
        self._rng = random.Random(seed)
        self._spawn_table = SPAWN_TABLE

    def get_spawns_for_biome(self, biome: str, profile: str = 'balanced') -> List[Dict[str, Any]]:
        """Devuelve la lista de spawns para un bioma y perfil dados."""
        biome_spawns = self._spawn_table.get(biome)
        if biome_spawns is None:
            # Bioma no conocido: usar tabla por defecto
            biome_spawns = DEFAULT_SPAWN
        profile_spawns = biome_spawns.get(profile)
        if profile_spawns is None:
            # Perfil no válido: usar balanced
            profile_spawns = biome_spawns.get('balanced', DEFAULT_SPAWN['balanced'])
        return list(profile_spawns)

    def get_spawn_for_level(self, biome: str, level: int,
                            profile: str = 'balanced') -> Optional[Dict[str, Any]]:
        """Devuelve un spawn apropiado para un nivel dado, o None si no hay."""
        candidates = self.get_spawns_for_biome(biome, profile)
        valid = [s for s in candidates
                 if s['level_range'][0] <= level <= s['level_range'][1]]
        if not valid:
            return None
        # Seleccionar ponderado por densidad (mayor densidad = más probable)
        weights = [s.get('density', 0.1) for s in valid]
        total = sum(weights)
        if total <= 0:
            return self._rng.choice(valid)
        r = self._rng.random() * total
        cumulative = 0
        for s, w in zip(valid, weights):
            cumulative += w
            if r <= cumulative:
                return s
        return valid[-1]

    def generate_spawn_layer(self, biome: str, profile: str = 'balanced',
                             chunk_width: int = 16, chunk_height: int = 16) -> List[Dict[str, Any]]:
        """Genera una lista de spawns para un chunk completo.

        Devuelve lista de {creature, x, y, level, faction, density}.
        """
        spawns = self.get_spawns_for_biome(biome, profile)
        total_tiles = chunk_width * chunk_height
        result = []

        for spawn_def in spawns:
            density = spawn_def.get('density', 0.05)
            count = max(1, int(total_tiles * density / 100))
            level_min, level_max = spawn_def['level_range']

            for _ in range(count):
                x = self._rng.randint(0, chunk_width - 1)
                y = self._rng.randint(0, chunk_height - 1)
                level = self._rng.randint(level_min, level_max)
                result.append({
                    'creature': spawn_def['creature'],
                    'x': x,
                    'y': y,
                    'level': level,
                    'faction': spawn_def.get('faction', 'beast'),
                    'density': density,
                })

        return result

    def to_dsl_spawns(self, biome: str, profile: str = 'balanced') -> Dict[str, Any]:
        """Convierte los spawns a formato layers.spawns de DSL RME-DSL-1.0."""
        spawns = self.get_spawns_for_biome(biome, profile)
        creatures = [s['creature'] for s in spawns]

        # Calcular rango de nivel global
        all_levels = []
        for s in spawns:
            all_levels.extend(s['level_range'])
        level_range = [min(all_levels), max(all_levels)] if all_levels else [1, 10]

        return {
            'profile': profile,
            'level_range': level_range,
            'creatures': creatures,
            'density_per_100_tiles': sum(s.get('density', 0.05) for s in spawns),
            'factions': list(set(s.get('faction', 'beast') for s in spawns)),
            'spawn_details': spawns,
        }


def validate_spawn_profile(profile: str) -> bool:
    """Devuelve True si el perfil de spawn es válido."""
    return profile in VALID_SPAWN_PROFILES


def validate_faction(faction: str) -> bool:
    """Devuelve True si la facción es válida."""
    return faction in VALID_FACTIONS


if __name__ == '__main__':
    eco = SpawnEcosystem(seed=42)

    # Test: spawns para pantano oscuro, perfil balanced
    spawns = eco.get_spawns_for_biome('swamp_dark', 'balanced')
    print(f"Spawns swamp_dark/balanced: {len(spawns)}")
    for s in spawns:
        print(f"  - {s['creature']}: nivel {s['level_range']}, densidad {s['density']}, facción {s['faction']}")

    # Test: spawn para nivel específico
    spawn = eco.get_spawn_for_level('swamp_dark', 30, 'balanced')
    print(f"Spawn para nivel 30: {spawn['creature'] if spawn else 'ninguno'}")

    # Test: generar layer de spawns para un chunk
    layer = eco.generate_spawn_layer('swamp_dark', 'balanced', 16, 16)
    print(f"Spawns en chunk 16x16: {len(layer)}")
    for s in layer[:5]:
        print(f"  - {s['creature']} en ({s['x']},{s['y']}) nivel {s['level']}")

    # Test: convertir a DSL spawns
    dsl_spawns = eco.to_dsl_spawns('swamp_dark', 'balanced')
    print(f"DSL spawns: {dsl_spawns}")

    # Test: validación
    print(f"perfil \'balanced\' válido: {validate_spawn_profile('balanced')}")
    print(f"perfil 'imposible' válido: {validate_spawn_profile('imposible')}")
    print(f"facción 'undead' válida: {validate_faction('undead')}")
    print(f"facción 'alien' válida: {validate_faction('alien')}")
