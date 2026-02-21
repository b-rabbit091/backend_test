def extract_text_from_pdf(path: str) -> str:
    # pip install pypdf
    from pypdf import PdfReader
    print("inside pypdf reader")

    reader = PdfReader(path)
    parts = []
    for page in reader.pages:
        print("page")
        parts.append(page.extract_text() or "")
    print("partsss" , [])
    return "\n".join(parts).strip()