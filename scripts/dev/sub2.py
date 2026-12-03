import os
import sys
import tempfile

# Lista archivos bajo la ruta indicada.
# Por defecto usa el directorio temporal del sistema (multiplataforma).
# Uso: python sub2.py [ruta_a_listar]
root = sys.argv[1] if len(sys.argv) > 1 else tempfile.gettempdir()
print(os.listdir(root))
