import os
import sys
import tempfile

# Busca archivos con 'material' en el nombre bajo la ruta indicada.
# Por defecto usa el directorio temporal del sistema (multiplataforma).
# Uso: python mat.py [ruta_a_buscar]
root = sys.argv[1] if len(sys.argv) > 1 else tempfile.gettempdir()
[print(os.path.join(root, f)) for root, dirs, files in os.walk(root) for f in files if 'material' in f.lower() and f.endswith('.py')]
