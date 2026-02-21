from .extract_pdf import extract_text_from_pdf
from .extract_docx import extract_text_from_docx
from .transcribe_audio import transcribe_audio_to_text

def extract_text_by_filetype(file_type: str, path: str) -> str:
    ft = (file_type or "").lower()

    if ft == "pdf":
        return extract_text_from_pdf(path)
    if ft == "docx":
        return extract_text_from_docx(path)
    if ft == "audio":
        return transcribe_audio_to_text(path)

    # images not requested in your phase-1 (OCR could be added later)
    return ""