from io import BytesIO
from hashlib import sha256
from pathlib import Path
import base64

from PIL import UnidentifiedImageError
from PIL.BmpImagePlugin import BmpImageFile
from PIL.JpegImagePlugin import JpegImageFile
from PIL.PngImagePlugin import PngImageFile
from PIL.WebPImagePlugin import WebPImageFile


IMAGE_EXTENSIONS = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp", "BMP": ".bmp"}


def open_supported_image(data):
    """Use Pillow's built-in decoders for the upload formats."""
    source = BytesIO(data)
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return PngImageFile(source)
    if data.startswith(b"\xff\xd8\xff"):
        return JpegImageFile(source)
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return WebPImageFile(source)
    if data.startswith(b"BM"):
        return BmpImageFile(source)
    raise UnidentifiedImageError("Unsupported image format")


def describe_uploaded_image(path):
    data = Path(path).read_bytes()
    with open_supported_image(data) as image:
        info = {
            "sha256": sha256(data).hexdigest(),
            "width": image.width,
            "height": image.height,
            "format": image.format,
        }
        preview = image.convert("RGB")
        preview.thumbnail((1024, 1024))
        output = BytesIO()
        preview.save(output, format="JPEG", quality=88)
    return info, "data:image/jpeg;base64," + base64.b64encode(output.getvalue()).decode("ascii")
