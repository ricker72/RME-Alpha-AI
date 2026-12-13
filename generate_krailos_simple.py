#!/usr/bin/env python3
"""
Generación Krailos en 3 pasos simples con timeout extendido.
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
# PROMPTS SIMPLES POR PASO
# =============================================================================

STEP1_TERRAIN = """
Create Krailos terrain base: 256x256, 8 floors (z=5-12).
Central city at (128,128,z=7) with temple/depot PZ.

STRICT VISUAL RULES (MUST FOLLOW):
1. Ground ONLY: krailos_dirt (60%), krailos_cracked, krailos_rocky
2. Oasis center (128,128,z=7): krailos_grass + krailos_dry_grass (25%)
3. Sand transitions: sand + sand_dark (15%)
3. Stone ruins: stone + stone_rough (10%)
4. MANDATORY borders for EVERY transition:
   - dirt->grass: border/krailos_dirt_grass
   - dirt->sand: border/krailos_dirt_sand, border/sand_transition
   - dirt->stone: border/krailos_dirt_stone, border/stone_ruins
5. NO walls, NO doodads, NO routes, NO spawns
6. NO floating tiles - all ground must have support
7. NO broken borders - use EXACT brushes above

Generate ONLY ground tiles following these rules.
"""

STEP2_ROUTES = """
Add routes and vertical connections on existing terrain:
- 3 hunt corridors: kite_corridor (ground/krailos_dirt, border/krailos_dirt_border, width 3-5, curved loops)
- safe_return paths: ground/krailos_grass, border/krailos_grass_border, width 2-3
- mountain_access: ground/stone, border/stone_border, width 2-3
- Vertical: holes/ramps (ground/hole_up, ground/hole_down, ground/ramp) connecting z=7 to z=10 every ~16x16 chunks
- Water: oasis at center (ground/krailos_beach + ground/shallow_water + border/krailos_water_border)
NO new ground types, NO walls, NO doodads.
"""

STEP3_DECOR = """
Add decorations and spawns on existing map:
- Ruins: wall/ruins_stone with corners/poles/doors (max height 2) at ruins_center
- Doodads: krailos_ruins, krailos_rocks, krailos_bones, dry_plants (6% density, clusters radius 3)
- Spawns: krailos_lizard/walker/hatcher (250-400, groups 2-4, patrol), cobra_bastion_snake/scarab (200-300)
- Temple entrance at (128,128,z=7) with PZ
- Carpets: carpet/krailos, tables: table/stone
"""


def create_base_map(output_path: str, width: int = 256, height: int = 256) -> dict:
    print(f"\n{'='*60}")
    print(f"PASO 0: Creando mapa base {width}x{height}")
    print(f"{'='*60}")
    
    result = create_new_otbm_map(
        path=output_path,
        width=width,
        height=height,
        otbm_version=2,
        description="Krailos-style map",
        towns=[{"id": 1, "name": "Krailos Temple", "temple_x": 128, "temple_y": 128, "temple_z": 7}],
        create_empty_sidecars=True,
        load_into_editor=False,
    )
    
    if not result.get("ok"):
        raise RuntimeError(f"Error: {result.get('error') or result.get('message')}")
    
    print(f"  [OK] Mapa base: {result.get('width')}x{result.get('height')}")
    return result


def init_workspace(output_path: str):
    print(f"\n{'='*60}")
    print(f"Inicializando Core")
    print(f"{'='*60}")
    
    engine = load_core_engine(progressive=False, start_progressive=False)
    print(f"  [OK] Core: {engine.engine_info()}")
    
    services = WorkspaceServices(engine)
    set_active_services(services)
    
    result = services.load_otbm_file(output_path)
    if not result.ok:
        raise RuntimeError(f"Error abriendo: {result.message}")
    print(f"  [OK] Mapa cargado")
    
    return services


def run_step(services: WorkspaceServices, step_name: str, prompt: str) -> bool:
    print(f"\n{'='*60}")
    print(f"PASO: {step_name}")
    print(f"{'='*60}")
    print(f"  Prompt: {len(prompt)} chars")
    
    # Generar
    start = time.time()
    result = services.ai.generate_proposal(prompt)
    elapsed = time.time() - start
    
    if not result.ok:
        print(f"  [ERROR] Generación: {result.message}")
        return False
    
    proposal = services.ai.current_proposal
    print(f"  [OK] Generado en {elapsed:.1f}s (ID: {proposal.id})")
    
    # Preview
    preview = services.ai.preview_current()
    if preview.ok and preview.payload:
        diff = preview.payload
        entries = getattr(diff, 'entries', [])
        types = {}
        for e in entries:
            types[e.change_type] = types.get(e.change_type, 0) + 1
        for t, c in types.items():
            print(f"    {t}: {c}")
    
    # Visual repair antes de aprobar (simplificado - sin feedback preventivo)
    print(f"  [INFO] Saltando reparaciones preventivas (se manejan en aprobación)")
    
    # Aprobar
    start = time.time()
    result = services.ai.approve_proposal(proposal.id)
    elapsed = time.time() - start
    
    if not result.ok:
        if result.blocker == "RME-VISUAL-FEEDBACK":
            print(f"  [WARN] Feedback visual - aplicando reparaciones...")
            feedback = result.payload
            repair_result = services._feedback.stage_repairs(feedback)
            if repair_result.get("ok"):
                print(f"  [OK] Reparaciones aplicadas, reintentando...")
                result = services.ai.approve_proposal(proposal.id)
        elif result.blocker == "RME-AI-DIFF-VALIDATION":
            print(f"  [WARN] Validación dura fallida - regenerando con prompt más estricto...")
            # Para validación dura, no hay reparación automática, fallar para que se regenere
            print(f"  [INFO] Diferencia generada no pasa validación visual estricta")
            return False
        if not result.ok:
            print(f"  [ERROR] Aprobación: {result.message} (blocker: {result.blocker})")
            return False
    
    print(f"  [OK] Aprobado en {elapsed:.1f}s")
    return True


def save_and_validate(services: WorkspaceServices, output_path: str):
    print(f"\n{'='*60}")
    print(f"Guardando y validando")
    print(f"{'='*60}")
    
    result = services.map.export_otbm(output_path)
    if not result.ok:
        raise RuntimeError(f"Error guardando: {result.message}")
    print(f"  [OK] Guardado: {output_path}")
    
    result = services.run_critic_analysis()
    payload = result if isinstance(result, dict) else {}
    diagnostics = payload.get("diagnostics", ())
    score = payload.get("score")
    
    errors = [str(d.get("message", d)) for d in diagnostics 
              if isinstance(d, dict) and str(d.get("severity", "")).lower() == "error"]
    warnings = [str(d.get("message", d)) for d in diagnostics 
                if isinstance(d, dict) and str(d.get("severity", "")).lower() == "warning"]
    
    print(f"  Score: {score}")
    print(f"  Errores: {len(errors)}, Advertencias: {len(warnings)}")
    
    if errors:
        for e in errors[:3]:
            print(f"    [ERROR] {e}")
    if warnings:
        for w in warnings[:3]:
            print(f"    [WARN] {w}")
    
    return len(errors) == 0


def main():
    import os
    os.environ["RME_PLANNER_TIMEOUT_SECONDS"] = "300"
    os.environ["RME_WORKSPACE_ALLOW_NULL_CORE"] = "1"
    
    output_path = str(WORKSPACE_ROOT / "exports" / "krailos_generated.otbm")
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    
    print(f"\n{'#'*60}")
    print(f"# KRAILOS 3-STEP GENERATION")
    print(f"# Output: {output_path}")
    print(f"{'#'*60}")
    
    total_start = time.time()
    
    try:
        # 0. Mapa base
        create_base_map(output_path, 256, 256)
        
        # 1. Inicializar
        services = init_workspace(output_path)
        
        # 2. Paso 1: Terrain
        if not run_step(services, "TERRAIN BASE", STEP1_TERRAIN):
            raise RuntimeError("Falló Paso 1: Terrain")
        
        # 3. Paso 2: Routes + Vertical
        if not run_step(services, "ROUTES + VERTICAL", STEP2_ROUTES):
            raise RuntimeError("Falló Paso 2: Routes")
        
        # 4. Paso 3: Decor + Spawns
        if not run_step(services, "DECOR + SPAWNS", STEP3_DECOR):
            raise RuntimeError("Falló Paso 3: Decor")
        
        # 5. Guardar y validar
        save_and_validate(services, output_path)
        
        total = time.time() - total_start
        print(f"\n{'#'*60}")
        print(f"# [OK] KRAILOS GENERADO EN {total:.1f}s")
        print(f"# Archivo: {output_path}")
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