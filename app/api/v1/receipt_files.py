# app/api/v1/receipt_files.py
"""Recevoir et montrer un fichier joint, pour les recharges comme pour l'entretien."""

from typing import Annotated, NamedTuple

from fastapi import Depends, HTTPException, Request, Response, status

from app.services import receipts

# À joindre à la route : la réponse est le fichier lui-même.
RESPONSES = {200: {"content": {"image/*": {}, "application/pdf": {}}}}


class Receipt(NamedTuple):
    content_type: str
    data: bytes


async def read_body(request: Request, most: int, too_big: str) -> bytes:
    """S'arrête dès que le corps dépasse la limite, sans le lire au complet."""
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > most:
            raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, too_big)
    return bytes(data)


async def _received(request: Request) -> Receipt:
    data = await read_body(request, receipts.MAX_BYTES, "Le document dépasse 5 Mo.")
    content_type = receipts.content_type(data)
    if content_type is None:
        raise HTTPException(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            "Le document doit être une image ou un PDF.",
        )
    return Receipt(content_type, data)


ReceivedReceipt = Annotated[Receipt, Depends(_received)]


def show(content_type: str, data: bytes, name: str) -> Response:
    filename = f"{name}.{receipts.EXTENSIONS[content_type]}"
    return Response(
        data,
        media_type=content_type,
        headers={
            "Content-Disposition": f'inline; filename="{filename}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )
