from .extract_pdf import extract_text_from_pdf
from .extract_docx import extract_text_from_docx
from .transcribe_audio import transcribe_audio_to_text
from .extract_image import extract_text_from_image

def extract_text_by_filetype(file_type: str, path: str) -> str:
    """
    Extract text from files based on type.
    Supports: PDF, DOCX, Audio (MP3, WAV, M4A, OGG, FLAC, OPUS), Image (PNG, JPG, JPEG)
    """
    ft = (file_type or "").lower()

    if ft == "pdf":
        return extract_text_from_pdf(path)
    if ft == "docx":
        return extract_text_from_docx(path)


    if ft == "image":
        return extract_text_from_image(path)

    else:
        return transcribe_audio_to_text(path)

    # Unknown type
    return ""