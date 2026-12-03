"""Checking and preparing uploaded photos and videos for diary entries (US-14).

Nothing is trusted from the browser: the file type comes from the file's own bytes.
Photos are re-saved, which drops hidden metadata such as GPS location, turns iPhone HEIC
into JPEG, rotates them upright and caps their size. Videos are stored as they are.
"""

from dataclasses import dataclass
from io import BytesIO

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from PIL import Image, ImageOps, UnidentifiedImageError
from pillow_heif import register_heif_opener

register_heif_opener()  # lets Pillow open iPhone HEIC/HEIF photos
Image.MAX_IMAGE_PIXELS = 60_000_000  # refuse "decompression bomb" images

MAX_ITEMS_PER_ENTRY = 10
MAX_PHOTO_BYTES = 15 * 1024 * 1024
MAX_VIDEO_BYTES = 50 * 1024 * 1024
PHOTO_MAX_EDGE = 2560
THUMB_EDGE = 480
PHOTO_FORMATS = {"JPEG", "PNG", "WEBP", "GIF", "HEIF", "HEIC", "MPO"}
ACCEPT = "image/*,video/mp4,video/quicktime,video/webm,.heic,.heif,.mov"


@dataclass
class Prepared:
    kind: str
    file: object  # ContentFile for photos, the UploadedFile itself for videos
    ext: str
    content_type: str
    thumbnail: ContentFile | None = None
    width: int | None = None
    height: int | None = None


def _mb(n):
    return f"{n // (1024 * 1024)} MB"


def _video_type(head):
    """(extension, content type) from a video's first bytes, or None if it isn't one we take."""
    if head[4:8] == b"ftyp":  # ISO media: MP4, MOV (QuickTime), M4V
        brand = head[8:12]
        if brand.startswith(b"qt"):
            return "mov", "video/quicktime"
        if brand[:3] in (b"hei", b"mif", b"avi", b"msf"):  # HEIC/AVIF images share this box
            return None
        return "mp4", "video/mp4"
    if head[:4] == b"\x1a\x45\xdf\xa3":  # Matroska/WebM
        return "webm", "video/webm"
    return None


def _encode(img, fmt):
    buf = BytesIO()
    if fmt == "JPEG":
        img.convert("RGB").save(buf, "JPEG", quality=85, optimize=True, progressive=True)
    else:
        img.save(buf, "PNG", optimize=True)
    return buf.getvalue()


def prepare_upload(upload):
    """Return a Prepared photo or video, or raise ValidationError with a message for the person."""
    name = getattr(upload, "name", "file")
    if not upload.size:
        raise ValidationError(f"{name} is empty.")
    head = upload.read(16)
    upload.seek(0)

    video = _video_type(head)
    if video:
        if upload.size > MAX_VIDEO_BYTES:
            raise ValidationError(f"{name} is {upload.size / 1048576:.1f} MB. Videos can be up to {_mb(MAX_VIDEO_BYTES)}.")
        ext, content_type = video
        upload.seek(0)  # streamed to storage from Django's temp file, never held in memory whole
        return Prepared(kind="video", file=upload, ext=ext, content_type=content_type)

    if upload.size > MAX_PHOTO_BYTES:
        raise ValidationError(f"{name} is {upload.size / 1048576:.1f} MB. Photos can be up to {_mb(MAX_PHOTO_BYTES)}.")
    try:
        with Image.open(upload) as probe:
            fmt = (probe.format or "").upper()
            probe.verify()
        upload.seek(0)
        img = Image.open(upload)
        img.load()
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        raise ValidationError(f"{name} isn't a photo or video we can use. Try JPEG, PNG, HEIC, MP4 or MOV.")
    if fmt not in PHOTO_FORMATS:
        raise ValidationError(f"{name} is a {fmt or 'unknown'} image. Try JPEG, PNG, WebP or HEIC.")

    img = ImageOps.exif_transpose(img)  # upright, using the camera's orientation tag
    has_alpha = img.mode in ("RGBA", "LA", "P") and fmt in ("PNG", "WEBP", "GIF")
    out_fmt, ext, content_type = ("PNG", "png", "image/png") if has_alpha else ("JPEG", "jpg", "image/jpeg")
    if has_alpha and img.mode == "P":
        img = img.convert("RGBA")
    img.thumbnail((PHOTO_MAX_EDGE, PHOTO_MAX_EDGE))
    width, height = img.size
    # Saving a fresh image without passing exif=... is what strips GPS and other metadata.
    photo = ContentFile(_encode(img, out_fmt))
    thumb_img = img.copy()
    thumb_img.thumbnail((THUMB_EDGE, THUMB_EDGE))
    thumbnail = ContentFile(_encode(thumb_img, out_fmt))
    return Prepared(kind="photo", file=photo, ext=ext, content_type=content_type,
                    thumbnail=thumbnail, width=width, height=height)
