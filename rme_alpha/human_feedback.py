# rme_alpha/human_feedback.py
# Bucle de retroalimentación humana para RME-DSL-1.0
#
# Recopila calificaciones (1-5 estrellas), comentarios y tags de usuarios
# sobre mapas generados, y usa ese feedback para ajustar parámetros de
# generación futura (densidades, niveles de criatura, preferencias de brushes).
# Los resultados se almacenan siguiendo el patrón de tabla learned_rules.

from __future__ import annotations

import json
import os
import sqlite3
import sys
import uuid
from datetime import datetime
from typing import Optional, Dict, Any, List, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


DEFAULT_DB_PATH = 'dist_current/RME_Alpha_AI/_internal/exports/planner_knowledge/RME_PLANNER_EXPERIENCE.sqlite3'


class HumanFeedbackEntry:
    """Una entrada de feedback de usuario sobre un mapa generado."""

    def __init__(self, feedback_id: str, map_id: str, user_rating: int,
                 comment: Optional[str], tags: List[str],
                 dsl_snapshot: Dict[str, Any],
                 biome: str, profile: str,
                 created_at: Optional[str] = None):
        self.feedback_id = feedback_id
        self.map_id = map_id
        self.user_rating = user_rating  # 1-5
        self.comment = comment
        self.tags = tags
        self.dsl_snapshot = dsl_snapshot
        self.biome = biome
        self.profile = profile
        self.created_at = created_at or datetime.now().isoformat()

    def to_dict(self) -> Dict[str, Any]:
        return {
            'feedback_id': self.feedback_id,
            'map_id': self.map_id,
            'user_rating': self.user_rating,
            'comment': self.comment,
            'tags': self.tags,
            'dsl_snapshot': self.dsl_snapshot,
            'biome': self.biome,
            'profile': self.profile,
            'created_at': self.created_at,
        }


class HumanFeedbackLoop:
    """Sistema de bucle de retroalimentación humana."""

    def __init__(self, db_path: Optional[str] = None):
        self.db_path = db_path or DEFAULT_DB_PATH
        self._feedback_entries: List[HumanFeedbackEntry] = []
        self._learned_rules: Dict[str, Any] = {}
        self._loaded = False
        self._ensure_schema()

    def _ensure_schema(self) -> None:
        """Asegura que la tabla de feedback existe en la base de datos."""
        if not os.path.exists(self.db_path):
            return
        try:
            conn = sqlite3.connect(self.db_path)
            cur = conn.cursor()
            cur.execute("""
                CREATE TABLE IF NOT EXISTS human_feedback (
                    feedback_id TEXT PRIMARY KEY,
                    map_id TEXT NOT NULL,
                    user_rating INTEGER NOT NULL CHECK(user_rating >= 1 AND user_rating <= 5),
                    comment TEXT,
                    tags_json TEXT NOT NULL DEFAULT '[]',
                    dsl_snapshot_json TEXT NOT NULL,
                    biome TEXT NOT NULL,
                    profile TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
            """)
            conn.commit()
            conn.close()
        except Exception:
            # Si no se puede crear la tabla, seguir sin persistencia
            pass

    def add_feedback(self, map_id: str, user_rating: int,
                     comment: Optional[str] = None,
                     tags: Optional[List[str]] = None,
                     dsl_snapshot: Optional[Dict[str, Any]] = None,
                     biome: str = 'default',
                     profile: str = 'balanced') -> str:
        """Añade una entrada de feedback de usuario.

        Args:
            map_id: Identificador del mapa generado
            user_rating: Calificación 1-5
            comment: Comentario opcional del usuario
            tags: Tags opcionales (ej. ['demasiado_denso', 'buen_flujo'])
            dsl_snapshot: Snapshot del DSL generado
            biome: Bioma del mapa
            profile: Perfil de dificultad usado

        Returns:
            ID de la entrada de feedback creada
        """
        if not 1 <= user_rating <= 5:
            raise ValueError('user_rating debe estar entre 1 y 5')

        feedback_id = str(uuid.uuid4())
        entry = HumanFeedbackEntry(
            feedback_id=feedback_id,
            map_id=map_id,
            user_rating=user_rating,
            comment=comment or '',
            tags=tags or [],
            dsl_snapshot=dsl_snapshot or {},
            biome=biome,
            profile=profile,
        )

        self._feedback_entries.append(entry)

        # Persistir en base de datos si está disponible
        self._persist_entry(entry)

        # Actualizar reglas aprendidas
        self._update_learned_rules(entry)

        return feedback_id

    def _persist_entry(self, entry: HumanFeedbackEntry) -> None:
        """Guarda una entrada en la base de datos."""
        if not os.path.exists(self.db_path):
            return
        try:
            conn = sqlite3.connect(self.db_path)
            cur = conn.cursor()
            cur.execute("""
                INSERT OR REPLACE INTO human_feedback
                (feedback_id, map_id, user_rating, comment, tags_json,
                 dsl_snapshot_json, biome, profile, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                entry.feedback_id,
                entry.map_id,
                entry.user_rating,
                entry.comment,
                json.dumps(entry.tags),
                json.dumps(entry.dsl_snapshot),
                entry.biome,
                entry.profile,
                entry.created_at,
            ))
            conn.commit()
            conn.close()
        except Exception:
            pass

    def _load_feedback_from_db(self) -> None:
        """Carga entradas de feedback desde la base de datos."""
        if not os.path.exists(self.db_path):
            return
        try:
            conn = sqlite3.connect(self.db_path)
            cur = conn.cursor()
            cur.execute("""
                SELECT feedback_id, map_id, user_rating, comment, tags_json,
                       dsl_snapshot_json, biome, profile, created_at
                FROM human_feedback
            """)
            for row in cur.fetchall():
                entry = HumanFeedbackEntry(
                    feedback_id=row[0],
                    map_id=row[1],
                    user_rating=row[2],
                    comment=row[3],
                    tags=json.loads(row[4] or '[]'),
                    dsl_snapshot=json.loads(row[5] or '{}'),
                    biome=row[6],
                    profile=row[7],
                    created_at=row[8],
                )
                self._feedback_entries.append(entry)
            conn.close()
        except Exception:
            pass

    def _update_learned_rules(self, entry: HumanFeedbackEntry) -> None:
        """Actualiza reglas aprendidas basadas en una nueva entrada de feedback."""
        biome = entry.biome
        profile = entry.profile
        rating = entry.user_rating

        key = f"{biome}:{profile}"

        if key not in self._learned_rules:
            self._learned_rules[key] = {
                'biome': biome,
                'profile': profile,
                'total_ratings': 0,
                'average_rating': 0.0,
                'rating_distribution': {1: 0, 2: 0, 3: 0, 4: 0, 5: 0},
                'common_tags': {},
                'brush_preferences': {},
                'creature_preferences': {},
                'density_adjustment': 0.0,
                'level_adjustment': 0.0,
            }

        rule = self._learned_rules[key]
        rule['total_ratings'] += 1
        rule['rating_distribution'][rating] = rule['rating_distribution'].get(rating, 0) + 1

        # Recalcular promedio
        total = sum(r * c for r, c in rule['rating_distribution'].items())
        count = sum(rule['rating_distribution'].values())
        rule['average_rating'] = total / count if count > 0 else 0.0

        # Actualizar tags comunes
        for tag in entry.tags:
            rule['common_tags'][tag] = rule['common_tags'].get(tag, 0) + 1

        # Ajustar densidad basada en rating
        if rating <= 2:
            rule['density_adjustment'] -= 0.05  # Reducir densidad si el usuario no liked
        elif rating >= 4:
            rule['density_adjustment'] += 0.05  # Aumentar densidad si liked

        # Ajustar nivel basado en rating
        if rating <= 2:
            rule['level_adjustment'] -= 2
        elif rating >= 4:
            rule['level_adjustment'] += 2

        # Extraer preferencias de brushes del DSL snapshot
        dsl = entry.dsl_snapshot
        if dsl and 'layers' in dsl:
            layers = dsl['layers']
            ground = layers.get('ground', {})
            primary = ground.get('primary_brush')
            if primary:
                rule['brush_preferences'][primary] = rule['brush_preferences'].get(primary, 0) + rating

            # Criaturas
            spawns = layers.get('spawns', {})
            creatures = spawns.get('creatures', [])
            for creature in creatures:
                rule['creature_preferences'][creature] = rule['creature_preferences'].get(creature, 0) + rating

    def get_feedback_for_map(self, map_id: str) -> List[HumanFeedbackEntry]:
        """Devuelve todas las entradas de feedback para un mapa."""
        return [e for e in self._feedback_entries if e.map_id == map_id]

    def get_average_rating(self, biome: Optional[str] = None,
                           profile: Optional[str] = None) -> Optional[float]:
        """Devuelve la calificación promedio para un bioma/perfil."""
        if biome and profile:
            key = f"{biome}:{profile}"
            rule = self._learned_rules.get(key)
            return rule['average_rating'] if rule else None

        # Promedio general
        ratings = [e.user_rating for e in self._feedback_entries]
        return sum(ratings) / len(ratings) if ratings else None

    def get_learned_adjustments(self, biome: str,
                                profile: str) -> Dict[str, Any]:
        """Devuelve los ajustes aprendidos para un bioma/perfil.

        Estos ajustes se pueden aplicar a la generación futura:
        - density_adjustment: ajuste de densidad (+/-)
        - level_adjustment: ajuste de nivel de criatura (+/-)
        - brush_preferences: brushes preferidos con puntuación
        - creature_preferences: criaturas preferidas con puntuación
        """
        key = f"{biome}:{profile}"
        rule = self._learned_rules.get(key)
        if not rule:
            return {
                'density_adjustment': 0.0,
                'level_adjustment': 0,
                'brush_preferences': {},
                'creature_preferences': {},
                'average_rating': None,
                'total_ratings': 0,
            }
        return {
            'density_adjustment': rule['density_adjustment'],
            'level_adjustment': rule['level_adjustment'],
            'brush_preferences': dict(rule['brush_preferences']),
            'creature_preferences': dict(rule['creature_preferences']),
            'average_rating': rule['average_rating'],
            'total_ratings': rule['total_ratings'],
        }

    def get_top_tags(self, biome: Optional[str] = None,
                     profile: Optional[str] = None,
                     limit: int = 10) -> List[Tuple[str, int]]:
        """Devuelve los tags más comunes para un bioma/perfil."""
        if biome and profile:
            key = f"{biome}:{profile}"
            rule = self._learned_rules.get(key)
            if not rule:
                return []
            tags = rule['common_tags']
        else:
            tags = {}
            for entry in self._feedback_entries:
                for tag in entry.tags:
                    tags[tag] = tags.get(tag, 0) + 1

        sorted_tags = sorted(tags.items(), key=lambda x: x[1], reverse=True)
        return sorted_tags[:limit]

    def load_from_db(self) -> int:
        """Carga todas las entradas de feedback desde la base de datos."""
        self._feedback_entries = []
        self._learned_rules = {}
        self._load_feedback_from_db()

        # Reconstruir reglas aprendidas desde las entradas cargadas
        for entry in self._feedback_entries:
            self._update_learned_rules(entry)

        return len(self._feedback_entries)

    def get_all_feedback(self) -> List[Dict[str, Any]]:
        """Devuelve todas las entradas como diccionarios."""
        return [e.to_dict() for e in self._feedback_entries]

    def get_feedback_count(self) -> int:
        """Devuelve el número total de entradas de feedback."""
        return len(self._feedback_entries)


# ---------------------------------------------------------------------------
# Funciones de conveniencia
# ---------------------------------------------------------------------------

def create_feedback_loop(db_path: Optional[str] = None) -> HumanFeedbackLoop:
    """Factory: crea un HumanFeedbackLoop."""
    return HumanFeedbackLoop(db_path)


def rate_generated_map(loop: HumanFeedbackLoop, map_id: str, rating: int,
                       comment: Optional[str] = None,
                       tags: Optional[List[str]] = None,
                       dsl_snapshot: Optional[Dict[str, Any]] = None,
                       biome: str = 'default',
                       profile: str = 'balanced') -> str:
    """Función de conveniencia: califica un mapa generado."""
    return loop.add_feedback(
        map_id=map_id,
        user_rating=rating,
        comment=comment,
        tags=tags,
        dsl_snapshot=dsl_snapshot,
        biome=biome,
        profile=profile,
    )


if __name__ == '__main__':
    # Usar una base de datos temporal para testing
    import tempfile
    tmp_db = tempfile.mktemp(suffix='.sqlite3')

    loop = HumanFeedbackLoop(tmp_db)

    # Test 1: Añadir feedback positivo
    dsl_snapshot = {
        'dsl': 'RME-DSL-1.0',
        'meta': {'biome': 'swamp_dark', 'chunk_size': [16, 16]},
        'layers': {
            'ground': {'primary_brush': 'dark_swamp', 'secondary_brushes': []},
            'spawns': {'profile': 'balanced', 'level_range': [20, 40], 'creatures': ['Swamp Troll']},
        },
    }

    fid1 = loop.add_feedback(
        map_id='map_001',
        user_rating=5,
        comment='Excelente mapa de pantano, buen flujo',
        tags=['buen_flujo', 'atmosfera'],
        dsl_snapshot=dsl_snapshot,
        biome='swamp_dark',
        profile='balanced',
    )
    print(f"Test 1 - Feedback positivo agregado: {fid1}")

    # Test 2: Añadir feedback negativo
    fid2 = loop.add_feedback(
        map_id='map_002',
        user_rating=2,
        comment='Demasiados árboles, difícil de navegar',
        tags=['demasiado_denso', 'mala_navegacion'],
        dsl_snapshot=dsl_snapshot,
        biome='swamp_dark',
        profile='balanced',
    )
    print(f"Test 2 - Feedback negativo agregado: {fid2}")

    # Test 3: Obtener calificación promedio
    avg = loop.get_average_rating('swamp_dark', 'balanced')
    print(f"Test 3 - Calificación promedio swamp_dark/balanced: {avg:.2f}")

    # Test 4: Obtener ajustes aprendidos
    adjustments = loop.get_learned_adjustments('swamp_dark', 'balanced')
    print(f"Test 4 - Ajustes aprendidos:")
    print(f"  density_adjustment: {adjustments['density_adjustment']}")
    print(f"  level_adjustment: {adjustments['level_adjustment']}")
    print(f"  average_rating: {adjustments['average_rating']}")
    print(f"  total_ratings: {adjustments['total_ratings']}")

    # Test 5: Obtener tags principales
    top_tags = loop.get_top_tags('swamp_dark', 'balanced')
    print(f"Test 5 - Tags principales: {top_tags}")

    # Test 6: Feedback por mapa
    map_feedback = loop.get_feedback_for_map('map_001')
    print(f"Test 6 - Feedback para map_001: {len(map_feedback)} entrada(s)")

    # Test 7: Cargar desde DB
    loop2 = HumanFeedbackLoop(tmp_db)
    count = loop2.load_from_db()
    print(f"Test 7 - Entradas cargadas desde DB: {count}")
    print(f"  Total feedback: {loop2.get_feedback_count()}")

    # Limpiar
    try:
        os.unlink(tmp_db)
    except Exception:
        pass

    print("Todos los tests de HumanFeedbackLoop completados")
