import os
import sys
import tempfile

# Lista el contenido del directorio indicado.
# Por defecto usa el directorio temporal del sistema (multiplataforma).
# Uso: python list_brushes.py [ruta_a_listar]
root = sys.argv[1] if len(sys.argv) > 1 else tempfile.gettempdir()
print(os.listdir(root))
