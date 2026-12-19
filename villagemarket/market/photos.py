"""Gets a farmer's photo ready for the website."""

from io import BytesIO
from pathlib import Path

from django.core.files.base import ContentFile
from PIL import Image, ImageOps

MAX_SIDE = 1200  # pixels: sharp enough on a phone, and quick to load


def shrink_photo(photo):
    """Return an upright, smaller JPEG copy of an uploaded photo.

    Making a fresh copy also leaves behind hidden details phones add,
    such as the GPS place where the picture was taken.
    Raises OSError if the picture is damaged.
    """
    photo.seek(0)
    with Image.open(photo) as original:
        image = ImageOps.exif_transpose(original)  # phones often save photos sideways
        image.thumbnail((MAX_SIDE, MAX_SIDE))      # only ever makes it smaller

        # JPEG has no see-through parts, so put the picture on a white background.
        image = image.convert("RGBA")
        page = Image.new("RGB", image.size, "white")
        page.paste(image, mask=image.getchannel("A"))

    data = BytesIO()
    page.save(data, "JPEG", quality=82, optimize=True)
    return ContentFile(data.getvalue(), name=f"{Path(photo.name).stem}.jpg")
