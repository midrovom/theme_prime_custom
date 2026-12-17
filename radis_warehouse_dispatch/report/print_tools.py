"""Embedded assets for wkhtmltopdf, without HTTP requests back to the server."""
import base64
import io
import re
from functools import lru_cache
from pathlib import Path

from PIL import Image
from reportlab.graphics.barcode.code128 import Code128


@lru_cache(maxsize=1)
def reference_logo():
    path = Path(__file__).resolve().parents[1]/'static'/'src'/'img'/'civilart_guia.jpg'
    return 'data:image/jpeg;base64,'+base64.b64encode(path.read_bytes()).decode('ascii')


def access_barcode(key):
    if not isinstance(key,str) or not re.fullmatch('[0-9]{49}',key):
        return ''
    # ReportLab encodes Code 128, including the switch for an odd digit count
    # and the check character. Uppercase segments are bars and lowercase gaps.
    code = Code128(key)
    code.validate()
    code.encode()
    pattern = code.decompose()
    quiet = bytes([255])*12
    scan = quiet + b''.join(bytes([0 if c.isupper() else 255])*(ord(c.lower())-96)
                            for c in pattern) + quiet
    raster = Image.frombytes('L',(len(scan),1),scan)
    raster = raster.resize((4*len(scan),160),resample=0)
    output = io.BytesIO()
    raster.save(output,'PNG')
    return 'data:image/png;base64,'+base64.b64encode(output.getvalue()).decode('ascii')
