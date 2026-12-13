from core.world_generator.cipsoft_style_profiles import get_profile, build_style_prompt

profile = get_profile("krailos")
if profile:
    prompt = build_style_prompt(profile, "Diseña un mapa completo jugable para niveles 200-500 estilo Krailos. Incluye: ciudad principal con templo y depot, zonas de hunt con corredores kite-friendly, oasis, ruinas antiguas, y conexiones verticales entre niveles. Que sea un mapa original pero fiel al design language de Krailos.")
    print(prompt)