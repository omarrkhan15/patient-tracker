import io
import logging
import warnings
from django import forms
from django.core.files.uploadhandler import MemoryFileUploadHandler, StopUpload
from PIL import Image
from pypdf import PdfReader

LIMIT = 10_000_000
logging.getLogger("pypdf").setLevel(logging.CRITICAL)


class BoundedMemoryUpload(MemoryFileUploadHandler):
    """Bound incoming file bytes, even with a missing or misleading request length."""

    def handle_raw_input(self, *args, **kwargs):
        self.activated = True
        self.total = 0

    def receive_data_chunk(self, raw_data, start):
        self.total += len(raw_data)
        if self.total > LIMIT:
            self.request.upload_too_large = True
            raise StopUpload(connection_reset=False)
        return super().receive_data_chunk(raw_data, start)


def detect(data):
    if len(data) > LIMIT:
        raise forms.ValidationError("The file exceeds 10 MB (10,000,000 bytes).")
    try:
        if data.startswith(b"\xff\xd8\xff"):
            with warnings.catch_warnings(), Image.open(io.BytesIO(data)) as img:
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                if img.format != "JPEG" or img.width * img.height > 25_000_000:
                    raise ValueError
                img.load()
            return "image/jpeg"
        if data.startswith(b"%PDF-") and b"%%EOF" in data[-1024:]:
            pdf = PdfReader(io.BytesIO(data), strict=True)
            if pdf.is_encrypted or not len(pdf.pages):
                raise ValueError
            for page in pdf.pages:
                _ = page.mediabox
            return "application/pdf"
    except Exception:
        pass
    raise forms.ValidationError("Choose a readable JPEG image or an unencrypted PDF.")
