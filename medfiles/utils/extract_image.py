def extract_text_from_image(path: str) -> str:
    """
    Extract text from image files (PNG, JPG, JPEG) using pytesseract OCR.
    Returns empty string if extraction fails.
    """
    try:
        import pytesseract
        from PIL import Image
        print("Extracting text from image:", path)

        # Open image
        image = Image.open(path)

        # Extract text using Tesseract OCR
        text = pytesseract.image_to_string(image)
        print("text extracted from image", text)

        return text.strip() if text else ""
    except Exception as e:
        print(f"Error extracting text from image: {e}")
        return ""
