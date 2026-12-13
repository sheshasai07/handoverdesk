"""Validate uploaded files and keep their original bytes without text extraction."""
import base64
import binascii
from io import BytesIO
from pathlib import PurePosixPath
from zipfile import BadZipFile, ZipFile

MAX_FILE_BYTES = 5 * 1024 * 1024
CONTENT_TYPES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".txt": "text/plain", ".md": "text/markdown", ".csv": "text/csv",
    ".json": "application/json", ".log": "text/plain",
}


def validate_document(filename, data):
    if not isinstance(filename, str) or not filename.strip() or len(filename) > 200 or any(ord(c) < 32 or c in "/\\" for c in filename):
        raise ValueError("Provide a plain document filename of at most 200 characters")
    extension = PurePosixPath(filename).suffix.lower()
    if extension not in CONTENT_TYPES:
        raise ValueError("Upload PDF, DOCX, TXT, Markdown, CSV, JSON, or LOG")
    if not isinstance(data, str) or len(data) > 4 * ((MAX_FILE_BYTES + 2) // 3):
        raise ValueError("Document must be at most 5 MB")
    try:
        content = base64.b64decode(data, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise ValueError("Invalid document data") from exc
    if not content or len(content) > MAX_FILE_BYTES:
        raise ValueError("Document must be nonempty and at most 5 MB")
    if extension == ".pdf":
        if not content.startswith(b"%PDF-"):
            raise ValueError("The file is not a valid PDF")
    elif extension == ".docx":
        try:
            with ZipFile(BytesIO(content)) as archive:
                if sum(info.file_size for info in archive.infolist()) > 25 * 1024 * 1024:
                    raise ValueError("Expanded DOCX must be at most 25 MB")
                if "word/document.xml" not in archive.namelist():
                    raise ValueError("The file is not a valid DOCX document")
        except BadZipFile as exc:
            raise ValueError("Could not read this DOCX document") from exc
    return {"filename":filename,"content_type":CONTENT_TYPES[extension],"content":content}
