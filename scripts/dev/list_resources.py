import os
import sys
import tempfile

# Lista archivos .xml bajo la ruta indicada.
# Por defecto usa el directorio temporal del sistema (multiplataforma).
# Uso: python list_resources.py [ruta_a_buscar]
root = sys.argv[1] if len(sys.argv) > 1 else tempfile.gettempdir()
print([f for f in os.listdir(root) if f.endswith('.xml')])
