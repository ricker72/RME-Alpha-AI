#!/usr/bin/env python3
"""
Genera un mapa Krailos (niveles 200-500) usando operaciones MCP directas con manejo de feedback visual.

Este script usa las mismas operaciones internas que el MCP Server de RME Alpha AI:
- create_new_otbm_map: crea el .otbm base
- rme_create_proposal: genera la propuesta semántica vía AI
- rme_approve_proposal / feedback visual: aprueba y materializa con reparación automática

Uso:
    python generate_krailos_mcp_v2.py [output_path]

Requiere: RME Alpha AI instalado y assets configurados.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

# Anadir el workspace al path
WORKSPACE_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(WORKSPACE_ROOT))

from mcp_operations import create_new_otbm_map, set_active_services
from workspace_core.adapter import load_core_engine
from workspace_core.services import WorkspaceServices


# =============================================================================
# PROMPT KRAILOS COMPLETO (niveles 200-500) - OPTIMIZADO PARA VALIDACIÓN VISUAL
# =============================================================================

KRAILOS_PROMPT = """
=== CIPSTYLE PROFILE: KRAILOS / IKARO ===
Archetype: jungle_ruins
Level Range: 250-400

DESIGN INTENT:
  Ancient lizard ruins on a dry plateau. Cracked earth, scattered oases, rocky plateaus with hunt corridors. Dry climate with sparse vegetation.

GROUND BRUSH FAMILIES (use ONLY these):
  - ground/krailos_dirt: primary=ground/krailos_dirt, secondary=['ground/krailos_cracked', 'ground/krailos_rocky'], density=60%, tags=['hunt', 'transition']
  - ground/krailos_grass: primary=ground/krailos_grass, secondary=['ground/krailos_dry_grass'], density=25%, tags=['nature', 'oasis']
  - ground/sand: primary=ground/sand, secondary=['ground/sand_dark'], density=15%, tags=['desert', 'transition']
  - ground/stone: primary=ground/stone, secondary=['ground/stone_rough'], density=10%, tags=['ruins', 'structure']

ARCHITECTURE STYLES:
  - wall/ruins: wall=wall/ruins_stone, corner=wall/ruins_corner, pole=wall/ruins_pole, door=wall/ruins_door, max_height=2, tags=['ancient', 'lizard']

TRANSITION RULES (MANDATORY - autoborder must follow):
  - ground/krailos_dirt -> ground/krailos_grass: borders=['border/krailos_dirt_grass'], prob=80%
  - ground/krailos_dirt -> ground/sand: borders=['border/krailos_dirt_sand', 'border/sand_transition'], prob=60%
  - ground/krailos_grass -> ground/sand: borders=['border/grass_sand'], prob=50%
  - ground/krailos_dirt -> ground/stone: borders=['border/krailos_dirt_stone', 'border/stone_ruins'], prob=70%
  - ground/krailos_grass -> ground/stone: borders=['border/grass_stone'], prob=40%

ROUTE/ROAD PATTERNS:
  - kite_corridor: ground=ground/krailos_dirt, border=border/krailos_dirt_border, width=[3, 5], curvature=0.4, tags=['hunt', 'kite', 'danger']
  - safe_return: ground=ground/krailos_grass, border=border/krailos_grass_border, width=[2, 3], curvature=0.2, tags=['safe', 'escape']
  - mountain_access: ground=ground/stone, border=border/stone_border, width=[2, 3], curvature=0.3, tags=['mountain', 'vertical']

WATER SYSTEM:
  deep=ground/deep_water, shallow=ground/shallow_water, coast=border/krailos_water_border, beach=ground/krailos_beach, dock=

VERTICAL CONNECTIVITY:
  up=ground/hole_up, down=ground/hole_down, hole=ground/hole, ramp=ground/ramp, frequency=12%

DECORATION:
  doodads=['doodad/krailos_ruins', 'doodad/krailos_rocks', 'doodad/krailos_bones', 'doodad/dry_plants'], carpets=['carpet/krailos'], tables=['table/stone']
  density=6%, cluster_radius=3

SPAWN PATTERNS:
  - ['krailos_lizard', 'krailos_walker', 'krailos_hatcher']: density=2%, levels=[250, 400], group=[2, 4], patrol=True
  - ['cobra_bastion_snake', 'scarab']: density=2%, levels=[200, 300], group=[1, 3], patrol=False

LAYOUT PROPORTIONS:
  city=8%, hunt=65%, water=5%, nature=22%
  vertical_layers=4, size=[128, 128]-[384, 384]

STYLE CONSTRAINTS (MUST FOLLOW):
  - Dry cracked earth dominates - grass only in oasis pockets
  - Hunt corridors must form kite-friendly loops with alternate routes
  - Ancient ruins integrated into terrain, not placed on top
  - Vertical connectivity via holes/ramps between plateau levels
  - Sparse decoration - bones, ruins, dry plants only
  - No lush vegetation - this is a dry plateau

FORBIDDEN PATTERNS:
  - lush_grass_dominance
  - dense_forest
  - modern_city_grid
  - teleport_networks

REQUIRED LANDMARKS:
  - temple_entrance
  - oasis
  - mountain_path
  - ruins_center

USER OBJECTIVE: Diseña un mapa completo jugable para niveles 200-500 estilo Krailos. Incluye: ciudad principal con templo y depot en coordenadas centrales (~128,128,z=7), zonas de hunt con corredores kite-friendly (3-5 tiles ancho, bucles con rutas alternativas), oasis central con agua, ruinas antiguas integradas al terreno, y conexiones verticales (holes/ramps) entre z=7 y z=10 cada ~16x16 chunks. Mapa 256x256, 8 pisos (z=5 a z=12).

CRITICAL VISUAL RULES (para pasar validación visual):
  - NO floating tiles - every ground tile must have support
  - NO broken autoborders - all transitions must have valid border brushes
  - NO isolated walls - walls must connect properly with corners/poles
  - NO overlapping doodads - decoration must not clip
  - Water must have proper coast borders
  - Holes/ramps must connect valid floors

GENERATE a map following the Krailos / Ikaro design language.
Use ONLY the brush families, transitions, and patterns defined above.
The certified RME Brush Engine will materialize your semantic plan.
Return valid semantic_ai_guidance JSON only.
"""


# =============================================================================
# FUNCIONES PRINCIPALES
# =============================================================================

def create_base_map(output_path: str, width: int = 256, height: int = 256) -> dict:
    """Crea el mapa base .otbm usando create_new_otbm_map (operación MCP)."""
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
    """Inicializa el Core certificado y WorkspaceServices."""
    print(f"\n{'='*60}")
    print(f"PASO 2: Inicializando Core certificado")
    print(f"{'='*60}")
    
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
    """Genera la propuesta semántica via AI Service."""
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


def handle_visual_feedback(services: WorkspaceServices, proposal_id: str, max_retries: int = 3) -> bool:
    """
    Maneja el feedback visual bloqueante.
    Usa el sistema de reparación automática del Core.
    """
    print(f"\n{'='*60}")
    print(f"MANEJO DE FEEDBACK VISUAL (hasta {max_retries} intentos)")
    print(f"{'='*60}")
    
    for attempt in range(1, max_retries + 1):
        print(f"\n  Intento {attempt}/{max_retries}...")
        
        # Intentar aprobar
        result = services.ai.approve_proposal(proposal_id)
        
        if result.ok:
            print(f"  [OK] Propuesta aprobada en intento {attempt}")
            if isinstance(result.payload, dict):
                affected = result.payload.get("affected_coords", [])
                print(f"  [INFO] Coordenadas afectadas: {len(affected)}")
            return True
        
        # Verificar si es bloqueo visual
        if result.blocker == "RME-VISUAL-FEEDBACK" and isinstance(result.payload, dict):
            print(f"  [WARN] Bloqueo visual detectado: {result.message}")
            feedback = result.payload
            
            # Mostrar detalles del feedback
            counts = feedback.get("counts", {})
            print(f"    Errores: {counts.get('error', 0)}, Advertencias: {counts.get('warning', 0)}")
            
            observations = feedback.get("observations", [])
            for obs in observations[:5]:
                print(f"    - [{obs.get('severity', '').upper()}] {obs.get('message', obs.get('code', ''))}")
            
            # Ver si hay reparaciones seguras
            safe_repairs = feedback.get("safe_repairs", [])
            if safe_repairs:
                print(f"    Reparaciones seguras disponibles: {len(safe_repairs)}")
                
                # Intentar aplicar reparaciones automáticas
                print(f"    Aplicando reparaciones automáticas...")
                repair_result = services.visual.stage_repairs(feedback)
                if repair_result.ok:
                    print(f"    [OK] Reparaciones aplicadas, reintentando...")
                    continue
                else:
                    print(f"    [ERROR] Error aplicando reparaciones: {repair_result.message}")
            
            # Ver guía del modelo para ajustar prompt
            review = feedback.get("model_review", {})
            guidance = review.get("guidance", {})
            if guidance.get("prompt_adjustments"):
                print(f"    Ajustes sugeridos para el prompt:")
                for adj in guidance["prompt_adjustments"][:3]:
                    print(f"      - {adj}")
            
            if attempt < max_retries:
                print(f"  Reintentando con prompt ajustado...")
                # Regenerar propuesta con prompt ajustado
                return False  # Señal para regenerar
            else:
                print(f"  [ERROR] Maximo de intentos alcanzado")
                return False
        else:
            print(f"  [ERROR] Error no visual: {result.message} (blocker: {result.blocker})")
            return False
    
    return False


def regenerate_with_feedback(services: WorkspaceServices, original_prompt: str, feedback: dict) -> dict:
    """Regenera la propuesta incorporando el feedback visual."""
    print(f"\n{'='*60}")
    print(f"REGENERANDO PROPUESTA CON FEEDBACK VISUAL")
    print(f"{'='*60}")
    
    # Construir prompt ajustado
    adjustments = []
    review = feedback.get("model_review", {})
    guidance = review.get("guidance", {})
    for adj in guidance.get("prompt_adjustments", [])[:3]:
        adjustments.append(adj)
    
    observations = feedback.get("observations", [])
    for obs in observations[:5]:
        adjustments.append(f"Fix: {obs.get('message', obs.get('code', ''))}")
    
    adjusted_prompt = original_prompt + "\n\nVISUAL FEEDBACK ADJUSTMENTS:\n" + "\n".join(f"- {a}" for a in adjustments)
    adjusted_prompt += "\n\nRegenerate WITHOUT the above visual issues. Ensure all transitions have valid borders, no floating tiles, proper wall connections."
    
    print(f"  Prompt ajustado: {len(adjusted_prompt)} caracteres")
    
    return generate_proposal(services, adjusted_prompt)


def approve_proposal(services: WorkspaceServices, proposal_id: str) -> dict:
    """Aprueba la propuesta y materializa los cambios."""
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
    """Guarda el mapa final."""
    print(f"\n{'='*60}")
    print(f"PASO 5: Guardando mapa final")
    print(f"{'='*60}")
    
    result = services.map.export_otbm(output_path)
    if not result.ok:
        raise RuntimeError(f"Error guardando: {result.message}")
    
    print(f"  [OK] Mapa guardado: {output_path}")
    return result


def run_critic(services: WorkspaceServices) -> dict:
    """Ejecuta el critic certificado para validar el mapa."""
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
    print(f"# GENERADOR KRAILOS VIA MCP OPERATIONS (v2 - Visual Feedback)")
    print(f"# Niveles 200-500 | 256x256 | 8 pisos (z=5-12)")
    print(f"# Output: {output_path}")
    print(f"{'#'*60}")
    
    total_start = time.time()
    
    try:
        # Paso 1: Crear mapa base
        create_base_map(str(output_path), width=256, height=256)
        
        # Paso 2: Inicializar workspace y abrir mapa
        services = initialize_workspace(str(output_path))
        
        # Paso 3: Generar propuesta (con reintentos por feedback visual)
        max_proposal_retries = 3
        proposal_data = None
        current_prompt = KRAILOS_PROMPT
        
        for proposal_attempt in range(1, max_proposal_retries + 1):
            print(f"\n{'#'*60}")
            print(f"# INTENTO DE PROPUESTA {proposal_attempt}/{max_proposal_retries}")
            print(f"{'#'*60}")
            
            proposal_data = generate_proposal(services, current_prompt)
            proposal = proposal_data["proposal"]
            
            # Intentar aprobar con manejo de feedback visual
            success = handle_visual_feedback(services, proposal.id, max_retries=2)
            
            if success:
                break
            
            # Si falló por feedback visual, regenerar con ajustes
            if proposal_attempt < max_proposal_retries:
                # Obtener el último feedback
                feedback = services.ai.current_visual_feedback if hasattr(services.ai, 'current_visual_feedback') else {}
                if not feedback and proposal_data["diff"]:
                    # El feedback debería estar en el último resultado de approve
                    pass
                print(f"  Regenerando propuesta con ajustes...")
                continue
            else:
                raise RuntimeError("Maximo de intentos de propuesta alcanzado sin pasar validación visual")
        
        if not proposal_data:
            raise RuntimeError("No se generó propuesta válida")
        
        proposal = proposal_data["proposal"]
        
        # Paso 4: Aprobar propuesta (ya pasó validación visual)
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