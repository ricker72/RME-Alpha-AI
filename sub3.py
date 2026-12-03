import sys
import tempfile

# Lee el archivo indicado.
# Por defecto usa un archivo temporal vacío (multiplataforma).
# Uso: python sub3.py [ruta_al_archivo]
path = sys.argv[1] if len(sys.argv) > 1 else tempfile.mktemp(suffix=".xml")
open(path).read()
