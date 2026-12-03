import os
import sys
import tempfile
import traceback

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def save_capture(scene, name):
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtCore import QRectF

    target = QRectF(1313 * 32 - 400, 1074 * 32 - 300, 800, 600)
    image = QImage(800, 600, QImage.Format_RGB32)
    image.fill(0)
    painter = QPainter(image)
    scene.render(painter, QRectF(0, 0, 800, 600), target)
    painter.end()
    path = os.path.join(tempfile.gettempdir(), f"opencode_{name}.png")
    image.save(path)
    print(f"saved {name}.png", flush=True)
    return image


def purple_fraction(image):
    purple = 0
    total = 0
    for y in range(0, image.height(), 4):
        for x in range(0, image.width(), 4):
            color = image.pixelColor(x, y)
            total += 1
            r, g, b = color.red(), color.green(), color.blue()
            if b > 120 and 60 < r < 220 and g < 160:
                purple += 1
    return 100.0 * purple / max(1, total)


def main() -> int:
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from workspace_core.adapter import CertifiedCoreAdapter
    from mainwindow import RmeWorkspaceMainWindow

    window = RmeWorkspaceMainWindow(CertifiedCoreAdapter())
    window.resize(1600, 900)
    window.show()
    result = window._services.load_otbm_file(
        sys.argv[1] if len(sys.argv) > 1 else tempfile.mktemp(suffix=".otbm")
    )
    print(f"open: {result.ok}", flush=True)
    scene = window._scene
    scene.set_floor(7)
    window._view.center_on_tile(1313, 1074, 7)
    scene.render_visible_chunks()
    for _ in range(5):
        QApplication.processEvents()
    image_a = save_capture(scene, "tint_all_on")
    print(f"all-on purple: {purple_fraction(image_a):.1f}%", flush=True)
    print(f"layers: {dict(scene._layers)}", flush=True)

    for layer in ("Houses", "Waypoints", "Zones", "Monster Spawns", "NPC Spawns"):
        scene.set_layer_visible(layer, False)
    for option in ("show_lights", "show_light_strength", "show_shade"):
        scene.set_render_option(option, False)
    for _ in range(5):
        QApplication.processEvents()
    print(f"layers now: Houses={scene._layers.get('Houses')} Waypoints={scene._layers.get('Waypoints')} Zones={scene._layers.get('Zones')}", flush=True)
    print(f"lights opt: show_lights={scene._render_options['show_lights']} strength={scene._render_options['show_light_strength']}", flush=True)
    overlay = getattr(scene, "_light_overlay_item", None)
    print(f"light overlay present: {overlay is not None}", flush=True)
    image_b = save_capture(scene, "tint_all_off")
    print(f"all-off purple: {purple_fraction(image_b):.1f}%", flush=True)

    # Per-tile forensics on one house tile: find a tile with house_id in view.
    engine = window._services.map
    chunk = engine.get_map_chunk(1290, 1070, 7, 40, 20)
    house_tiles = [
        (t.coord.x, t.coord.y, t.ground_id, t.flags, getattr(t, "house_id", None))
        for t in chunk.tiles
        if getattr(t, "house_id", None) is not None
    ]
    print(f"house tiles in chunk: {len(house_tiles)} e.g. {house_tiles[:5]}", flush=True)
    pz = sum(1 for t in chunk.tiles if int(getattr(t, "flags", 0) or 0) & 1)
    print(f"tiles={len(chunk.tiles)} pz-flagged={pz}", flush=True)
    print("DONE", flush=True)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except BaseException:
        traceback.print_exc()
        raise SystemExit(2)
