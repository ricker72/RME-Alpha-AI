#!/usr/bin/env python3
"""
Genera un mapa Krailos (niveles 200-500) usando operaciones MCP directas con manejo robusto de validación visual.

Mejora v3:
- Maneja ambos tipos de bloqueadores: RME-VISUAL-FEEDBACK y RME-AI-DIFF-VALIDATION
- Prompt con restricciones visuales explícitas y detalladas
- Usa stage_repairs para reparación automática
- Sistema de reintentos inteligente con ajuste de prompt

Uso:
    python generate_krailos_mcp_v3.py [output_path]

Requiere: RME Alpha AI instalado y assets configurados.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

WORKSPACE_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(WORKSPACE_ROOT))

from mcp_operations import create_new_otbm_map, set_active_services
from workspace_core.adapter import load_core_engine
from workspace_core.services import WorkspaceServices


# =============================================================================
# PROMPT KRAILOS - SIMPLIFICADO PARA EVITAR TIMEOUT
# =============================================================================

KRAILOS_PROMPT = """
Create a playable Krailos-style map for levels 200-500. Map size 256x256, 8 floors (z=5-12).

KEY ELEMENTS:
- Central city at (128,128,z=7) with temple, depot, PZ
- Hunt zones: 3 kite-friendly corridors (3-5 tiles wide, curved loops with alt routes)
- Central oasis with water + grass at (128,128,z=7)
- Ancient ruins integrated into terrain (stone ground + ruin walls, max 2 floors)
- Vertical connections: holes/ramps between z=7 and z=10 every ~16x16 chunks
- Dry plateau aesthetic: cracked dirt (60%), dry grass oasis (25%), sand transitions (15%), stone ruins (10%)

BRUSH FAMILIES (ONLY these):
- ground/krailos_dirt (primary), ground/krailos_cracked, ground/krailos_rocky
- ground/krailos_grass, ground/krailos_dry_grass
- ground/sand, ground/sand_dark
- ground/stone, ground/stone_rough
- wall/ruins_stone (corners, poles, doors, max height 2)

TRANSITIONS (MANDATORY):
- dirt->grass: border/krailos_dirt_grass
- dirt->sand: border/krailos_dirt_sand, border/sand_transition
- grass->sand: border/grass_sand
- dirt->stone: border/krailos_dirt_stone, border/stone_ruins
- grass->stone: border/grass_stone

ROUTES:
- kite_corridor: ground/krailos_dirt, border/krailos_dirt_border, width 3-5
- safe_return: ground/krailos_grass, border/krailos_grass_border, width 2-3
- mountain_access: ground/stone, border/stone_border, width 2-3

VERTICAL:
- holes/ramps: ground/hole_up, ground/hole_down, ground/ramp, frequency 12%
- Connect z=7 to z=10

VISUAL RULES (STRICT):
1. NO floating tiles - all ground must have support
2. NO broken borders - use EXACT transition brushes above
3. NO isolated walls - proper corner/pole/door connections
4. NO overlapping doodads
5. Water coasts: border/krailos_water_border
6. Holes/ramps connect valid adjacent floors

FORBIDDEN: lush grass dominance, dense forest, city grids, teleports, floating walls, broken transitions

LANDMARKS REQUIRED:
- temple_entrance at ~(128,128,7)
- oasis with water+grass at center
- mountain_path z=7 to z=10 via holes/ramps
- ruins_center with stone+ruin walls

Generate complete map following Krailos design language. Use ONLY certified brushes.
"""


# =============================================================================
# FUNCIONES PRINCIPALES
# =============================================================================

def create_base_map(output_path: str, width: int = 256, height: int = 256) -> dict:
    print(f"\n{'='*60}")
    print(f"PASO 1: Creando mapa base {width}x{height}")
    print(f"  Output: {output_path}")
    print(f"{'='*60}")
    
    result = create_new_otbm_map(
        path=output_path,
        width=width,
        height=height,
        otbm_version=2,
        description="Krailos-style map generated via MCP",
        towns=[
            {"id": 1, "name": "Krailos Temple", "temple_x": 128, "temple_y": 128, "temple_z": 7}
        ],
        create_empty_sidecars=True,
        load_into_editor=False,
    )
    
    if not result.get("ok"):
        raise RuntimeError(f"Error creando mapa base: {result.get('error') or result.get('message')}")
    
    print(f"  [OK] Mapa creado: {result.get('width')}x{result.get('height')}")
    print(f"  [OK] Sidecars: {result.get('sidecars', [])}")
    return result


def initialize_workspace(output_path: str):
    print(f"\n{'='*60}")
    print(f"PASO 2: Inicializando Core certificado")
    print(f"{'='*60}")
    
    # Aumentar timeout del planner via variable de entorno
    import os
    os.environ["RME_PLANNER_TIMEOUT_SECONDS"] = "300"  # 5 minutos
    
    engine = load_core_engine(progressive=False, start_progressive=False)
    print(f"  [OK] Core engine cargado: {engine.engine_info()}")
    
    if not engine.is_ready():
        raise RuntimeError("Core engine no esta listo tras carga directa")
    print(f"  [OK] Core engine listo")
    
    services = WorkspaceServices(engine)
    print(f"  [OK] WorkspaceServices creado")
    
    set_active_services(services)
    print(f"  [OK] Servicios MCP activos")
    
    print(f"  Abriendo mapa: {output_path}")
    result = services.load_otbm_file(output_path)
    if not result.ok:
        raise RuntimeError(f"Error abriendo mapa: {result.message}")
    print(f"  [OK] Mapa cargado en editor")
    
    return services


def generate_proposal(services: WorkspaceServices, prompt: str) -> dict:
    print(f"\n{'='*60}")
    print(f"PASO 3: Generando propuesta semántica (AI)")
    print(f"{'='*60}")
    print(f"  Prompt: {len(prompt)} caracteres")
    print(f"  Proveedor: {services.ai.provider_mode()}")
    
    start = time.time()
    result = services.ai.generate_proposal(prompt)
    elapsed = time.time() - start
    
    if not result.ok:
        raise RuntimeError(f"Error generando propuesta: {result.message}")
    
    proposal = services.ai.current_proposal
    if not proposal:
        raise RuntimeError("Propuesta generada pero no hay current_proposal")
    
    print(f"  [OK] Propuesta generada en {elapsed:.1f}s")
    print(f"  ID: {proposal.id}")
    print(f"  Status: {proposal.status}")
    
    preview_result = services.ai.preview_current()
    if preview_result.ok and preview_result.payload:
        diff = preview_result.payload
        entries = getattr(diff, 'entries', [])
        print(f"  [INFO] Diff: {len(entries)} cambios de tiles")
        types = {}
        for e in entries:
            types[e.change_type] = types.get(e.change_type, 0) + 1
        for t, c in types.items():
            print(f"    {t}: {c}")
    
    return {"proposal": proposal, "diff": preview_result.payload if preview_result.ok else None}


def handle_visual_validation(services: WorkspaceServices, proposal_id: str, max_retries: int = 3) -> bool:
    """
    Maneja ambos tipos de bloqueo visual:
    - RME-VISUAL-FEEDBACK: feedback del modelo con observaciones
    - RME-AI-DIFF-VALIDATION: validación dura del diff (sin feedback del modelo)
    """
    print(f"\n{'='*60}")
    print(f"VALIDACION VISUAL (hasta {max_retries} intentos)")
    print(f"{'='*60}")
    
    for attempt in range(1, max_retries + 1):
        print(f"\n  Intento {attempt}/{max_retries}...")
        
        result = services.ai.approve_proposal(proposal_id)
        
        if result.ok:
            print(f"  [OK] Propuesta aprobada en intento {attempt}")
            if isinstance(result.payload, dict):
                affected = result.payload.get("affected_coords", [])
                print(f"  [INFO] Coordenadas afectadas: {len(affected)}")
            return True
        
        blocker = result.blocker
        print(f"  [BLOCKER] {blocker}: {result.message}")
        
        # ============================================
        # CASO 1: RME-VISUAL-FEEDBACK (feedback del modelo)
        # ============================================
        if blocker == "RME-VISUAL-FEEDBACK" and isinstance(result.payload, dict):
            feedback = result.payload
            counts = feedback.get("counts", {})
            print(f"    Errores: {counts.get('error', 0)}, Advertencias: {counts.get('warning', 0)}")
            
            observations = feedback.get("observations", [])
            for obs in observations[:5]:
                print(f"    - [{obs.get('severity', '').upper()}] {obs.get('message', obs.get('code', ''))}")
            
            # Intentar reparación automática
            safe_repairs = feedback.get("safe_repairs", [])
            if safe_repairs:
                print(f"    Reparaciones seguras: {len(safe_repairs)} - aplicando...")
                repair_result = services.visual.stage_repairs(feedback)
                if repair_result.ok:
                    print(f"    [OK] Reparaciones aplicadas")
                    continue
                else:
                    print(f"    [ERROR] Error aplicando reparaciones: {repair_result.message}")
            
            # Ajustes sugeridos
            review = feedback.get("model_review", {})
            guidance = review.get("guidance", {})
            if guidance.get("prompt_adjustments"):
                print(f"    Ajustes sugeridos:")
                for adj in guidance["prompt_adjustments"][:3]:
                    print(f"      - {adj}")
            
            if attempt < max_retries:
                print(f"    Reintentando tras feedback...")
                continue
            else:
                return False
        
        # ============================================
        # CASO 2: RME-AI-DIFF-VALIDATION (validación dura)
        # ============================================
        elif blocker == "RME-AI-DIFF-VALIDATION":
            print(f"    Validación dura del diff fallida - el diff generado viola reglas visuales")
            
            # Intentar obtener diff y analizar
            preview = services.ai.preview_current()
            if preview.ok and preview.payload:
                diff = preview.payload
                entries = getattr(diff, 'entries', [])
                print(f"    Analizando {len(entries)} cambios...")
                
                # Contar tipos
                types = {}
                for e in entries:
                    types[e.change_type] = types.get(e.change_type, 0) + 1
                for t, c in types.items():
                    print(f"      {t}: {c}")
            
            # Para validación dura, necesitamos regenerar con prompt más estricto
            if attempt < max_retries:
                print(f"    Regenerando propuesta con restricciones extra...")
                return False  # Señal para regenerar
            else:
                return False
        
        # ============================================
        # OTRO BLOQUEADOR
        # ============================================
        else:
            print(f"  [ERROR] Bloqueador no manejado: {blocker}")
            return False
    
    return False


def regenerate_proposal(services: WorkspaceServices, base_prompt: str, attempt: int) -> dict:
    """Regenera propuesta con restricciones adicionales basadas en el intento."""
    print(f"\n{'='*60}")
    print(f"REGENERANDO PROPUESTA (intento {attempt})")
    print(f"{'='*60}")
    
    # Añadir restricciones progresivas
    extra_constraints = []
    
    if attempt >= 2:
        extra_constraints.append(
            "EXTRA: Prioriza ground/krailos_dirt como base (60%), "
            "usa SOLO transiciones listadas, "
            "cada hole/ramp debe conectar z y z+1 EXACTAMENTE"
        )
    if attempt >= 3:
        extra_constraints.append(
            "EXTRA: Simplifica layout - reduce hunt corridors a 2 bucles principales, "
            "elimina doodads en bordes de rutas, "
            "verifica reachability desde temple (128,128,7)"
        )
    
    adjusted_prompt = base_prompt
    if extra_constraints:
        adjusted_prompt += "\n\n=== RESTRICCIONES ADICIONALES (ITERACIÓN " + str(attempt) + ") ===\n"
        adjusted_prompt += "\n".join(extra_constraints)
        adjusted_prompt += "\n\nREGENERA SIN LOS ERRORES ANTERIORES."
    
    print(f"  Prompt ajustado: {len(adjusted_prompt)} caracteres (+{len(adjusted_prompt) - len(base_prompt)} extra)")
    
    return generate_proposal(services, adjusted_prompt)


def approve_proposal(services: WorkspaceServices, proposal_id: str) -> dict:
    print(f"\n{'='*60}")
    print(f"PASO 4: Aprobando propuesta y materializando")
    print(f"{'='*60}")
    
    start = time.time()
    result = services.ai.approve_proposal(proposal_id)
    elapsed = time.time() - start
    
    if not result.ok:
        raise RuntimeError(f"Error aprobando: {result.message} (blocker: {result.blocker})")
    
    print(f"  [OK] Propuesta aprobada en {elapsed:.1f}s")
    print(f"  Mensaje: {result.message}")
    
    if isinstance(result.payload, dict):
        affected = result.payload.get("affected_coords", [])
        print(f"  [INFO] Coordenadas afectadas: {len(affected)}")
    
    return result


def save_map(services: WorkspaceServices, output_path: str) -> dict:
    print(f"\n{'='*60}")
    print(f"PASO 5: Guardando mapa final")
    print(f"{'='*60}")
    
    result = services.map.export_otbm(output_path)
    if not result.ok:
        raise RuntimeError(f"Error guardando: {result.message}")
    
    print(f"  [OK] Mapa guardado: {output_path}")
    return result


def run_critic(services: WorkspaceServices) -> dict:
    print(f"\n{'='*60}")
    print(f"PASO 6: Validacion con Critic Certificado")
    print(f"{'='*60}")
    
    result = services.run_critic_analysis()
    payload = result if isinstance(result, dict) else {}
    diagnostics = payload.get("diagnostics", ())
    score = payload.get("score")
    
    errors = [str(d.get("message", d)) for d in diagnostics 
              if isinstance(d, dict) and str(d.get("severity", "")).lower() == "error"]
    warnings = [str(d.get("message", d)) for d in diagnostics 
                if isinstance(d, dict) and str(d.get("severity", "")).lower() == "warning"]
    
    print(f"  Score: {score}")
    print(f"  Errores: {len(errors)}")
    print(f"  Advertencias: {len(warnings)}")
    
    if errors:
        print(f"  [ERROR] ERRORES:")
        for e in errors[:5]:
            print(f"    - {e}")
    if warnings:
        print(f"  [WARN] ADVERTENCIAS:")
        for w in warnings[:5]:
            print(f"    - {w}")
    
    return {"ok": len(errors) == 0, "score": score, "errors": errors, "warnings": warnings}


# =============================================================================
# MAIN
# =============================================================================

def main():
    if len(sys.argv) > 1:
        output_path = sys.argv[1]
    else:
        output_path = str(WORKSPACE_ROOT / "exports" / "krailos_generated.otbm")
    
    output_path = Path(output_path).resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    
    print(f"\n{'#'*60}")
    print(f"# GENERADOR KRAILOS VIA MCP OPERATIONS (v3 - Robusto)")
    print(f"# Niveles 200-500 | 256x256 | 8 pisos (z=5-12)")
    print(f"# Output: {output_path}")
    print(f"{'#'*60}")
    
    total_start = time.time()
    
    try:
        # Paso 1: Crear mapa base
        create_base_map(str(output_path), width=256, height=256)
        
        # Paso 2: Inicializar workspace y abrir mapa
        services = initialize_workspace(str(output_path))
        
        # Paso 3: Generar propuesta con reintentos inteligentes
        max_proposal_attempts = 4
        proposal_data = None
        current_prompt = KRAILOS_PROMPT
        
        for proposal_attempt in range(1, max_proposal_attempts + 1):
            print(f"\n{'#'*60}")
            print(f"# INTENTO DE PROPUESTA {proposal_attempt}/{max_proposal_attempts}")
            print(f"{'#'*60}")
            
            # Generar (o regenerar) propuesta
            if proposal_attempt == 1:
                proposal_data = generate_proposal(services, current_prompt)
            else:
                proposal_data = regenerate_proposal(services, current_prompt, proposal_attempt)
            
            proposal = proposal_data["proposal"]
            
            # Intentar validación visual con reintentos internos
            success = handle_visual_validation(services, proposal.id, max_retries=2)
            
            if success:
                break
            
            # Si falló validación dura, regenerar
            if proposal_attempt < max_proposal_attempts:
                print(f"  Fallo validación - regenerando con restricciones extra...")
                continue
            else:
                raise RuntimeError("Maximo de intentos de propuesta alcanzado sin pasar validación visual")
        
        if not proposal_data:
            raise RuntimeError("No se generó propuesta válida")
        
        proposal = proposal_data["proposal"]
        
        # Paso 4: Aprobar (ya pasó validación)
        approve_proposal(services, proposal.id)
        
        # Paso 5: Guardar mapa final
        save_map(services, str(output_path))
        
        # Paso 6: Validar con Critic
        validation = run_critic(services)
        
        total_elapsed = time.time() - total_start
        print(f"\n{'#'*60}")
        print(f"# [OK] MAPA KRAILOS GENERADO EXITOSAMENTE")
        print(f"# Tiempo total: {total_elapsed:.1f}s")
        print(f"# Archivo: {output_path}")
        print(f"# Validacion: {'[OK] PASS' if validation['ok'] else '[FAIL] FAIL'}")
        if validation['score']:
            print(f"# Score Critic: {validation['score']:.1%}")
        print(f"{'#'*60}")
        
        return 0
        
    except Exception as e:
        print(f"\n{'#'*60}")
        print(f"# [ERROR] {e}")
        print(f"{'#'*60}")
        import traceback
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())