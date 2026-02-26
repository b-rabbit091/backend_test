import os
import json
from typing import Dict, Any, List, Optional


def _build_context_text(chunks: List[dict]) -> str:
    """
    Convert retrieved chunks into a single context string with strong source tags.
    Expected chunk structure:
      {
        "text": str,
        "source_file_names": [str, ...],
        "chunk_id": str,
        "chunk_index": int
      }
    """
    parts: List[str] = []
    for i, ch in enumerate(chunks or [], 1):
        text = (ch.get("text") or "").strip()
        files = ch.get("source_file_names") or []
        files_str = ", ".join(files) if files else "unknown_source"
        chunk_id = ch.get("chunk_id") or f"chunk_{i}"
        chunk_index = ch.get("chunk_index")
        chunk_index_str = str(chunk_index) if chunk_index is not None else "?"

        if not text:
            continue

        parts.append(
            f"[CHUNK {i} | id={chunk_id} | index={chunk_index_str} | files={files_str}]\n"
            f"{text}\n"
        )

    return "\n".join(parts).strip()


def _system_prompt() -> str:
    """
    Retrieval-friendly, strict, and easy-to-parse prompt.
    """
    return (
        "You are a strict document-grounded medical question answering assistant.\n\n"
        "RULES:\n"
        "1. Use ONLY the provided document context.\n"
        "2. Do NOT use prior knowledge, assumptions, or external information.\n"
        "3. If the answer is not explicitly found, respond exactly:\n"
        "   Not found in the provided documents.\n"
        "4. If asked for personal identifiable information (PII) such as name, phone number, email, SSN, address, respond exactly:\n"
        "5. I do not have access to personal information.\n"
        "6. Cite source file names taken ONLY from the context.\n"
        "7. Keep the answer concise and directly relevant.\n\n"
        "OUTPUT FORMAT (STRICT):\n"
        "Answer: <concise answer>\n"
        "Sources: <comma separated file names>\n"
        "Confidence: Confidence score from 0 to 1\n"
    )


def _user_prompt(question: str, context_text: str) -> str:
    return (
        "MEDICAL DOCUMENT CONTEXT:\n"
        "-----------------\n"
        f"{context_text}\n"
        "-----------------\n\n"
        "QUESTION:\n"
        f"{question}\n\n"
        "Answer strictly using only the document context above."
    )


from google import genai
import os
from typing import Dict, Any, List


def send_chunks_to_gemini(
    question: str,
    chunks: List[dict],
    model: str = "gemini-2.5-flash",
) -> Dict[str, Any]:

    api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if not api_key:
        return {
            "ok": False,
            "error": "Missing GEMINI_API_KEY",
            "answer": None,
            "chunks_used": 0,
        }

    try:
        client = genai.Client(api_key=api_key)

        # Build context
        context_text = ""
        for i, ch in enumerate(chunks, 1):
            files = ", ".join(ch.get("source_file_names", []))
            context_text += f"\n[Chunk {i} | Files: {files}]\n{ch.get('text','')}\n"

        system_prompt = """
You are a strict document-grounded assistant.

Rules:
1. Use ONLY provided context.
2. No external knowledge.
3. If not found, say exactly:
   Not found in the provided documents.
4. Output format:

Answer: <text>
Sources: <files>
Confidence: <low | medium | high>
"""

        user_prompt = f"""
DOCUMENT CONTEXT:
----------------
{context_text}
----------------

QUESTION:
{question}
"""

        response = client.models.generate_content(
            model=model,
            contents=[
                {
                    "role": "user",
                    "parts": [{"text": system_prompt + "\n\n" + user_prompt}],
                }
            ],
            config={
                "temperature": 0,
            },
        )

        answer_text = response.text if response else ""

        return {
            "ok": True,
            "answer": answer_text,
            "chunks_used": len(chunks),
            "error": None,
        }

    except Exception as e:
        print(e)
        return {
            "ok": False,
            "answer": None,
            "chunks_used": 0,
            "error": str(e),
        }