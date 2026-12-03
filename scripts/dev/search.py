import os
import sys
import tempfile

# Busca archivos que contengan 'doodad' bajo la ruta indicada.
# Por defecto usa el directorio temporal del sistema (multiplataforma).
# Uso: python search.py [ruta_a_buscar]
root = sys.argv[1] if len(sys.argv) > 1 else tempfile.gettempdir()
result = []
for root, dirs, files in os.walk(root):
    for f in files:
        if f.endswith(('.py', '.xml', '.json')):
            try:
                with open(os.path.join(root, f), 'r', encoding='utf-8', errors='replace') as fh:
                    if 'doodad' in fh.read().lower():
                        result.append(os.path.join(root, f))
            except Exception:
                pass
print(chr(10).join(result))
