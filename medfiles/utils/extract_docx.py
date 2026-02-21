def extract_text_from_docx(path: str) -> str:
    # pip install python-docx
    import docx

    doc = docx.Document(path)
    parts = [p.text for p in doc.paragraphs if (p.text or "").strip()]
    return "\n".join(parts).strip()