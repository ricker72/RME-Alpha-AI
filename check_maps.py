from core.otbm import OTBMImporter
importer = OTBMImporter(validate=False)
for name in ['blue_valley.otbm', 'newheaven.otbm', 'winter-update-2025.otbm']:
    result = importer.import_file('extracted_world/world/maps_extracted/' + name)
    wm = result.get('world_model')
    tiles = len(wm.tiles) if wm else 0
    print('{}: Success={}, Tiles={}'.format(name, result.get('success'), tiles))