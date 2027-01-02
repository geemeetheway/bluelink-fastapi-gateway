# app/services/receipts.py
"""Photos et PDF joints à une recharge publique ou à une ligne du carnet d'entretien."""

MAX_BYTES = 5 * 1024 * 1024

# Le contenu fait foi, pas ce qu'annonce le navigateur.
SIGNATURES = (
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"%PDF-", "application/pdf"),
)
EXTENSIONS = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
    "application/pdf": "pdf",
}


def content_type(data: bytes) -> str | None:
    for signature, found in SIGNATURES:
        if data.startswith(signature):
            return found
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None
