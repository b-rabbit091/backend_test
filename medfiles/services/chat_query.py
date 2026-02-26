from typing import Optional, List
from medfiles.utils.retrieval import top_k_chunks
from medfiles.services.gemini_service import send_chunks_to_gemini


def build_context(chunks: list[dict], max_chars: int = 6000) -> str:
    """
    Build a formatted context string from retrieved chunks.
    Keeps it bounded to avoid huge payloads.

    Args:
        chunks: List of chunk dicts with keys: text, chunk_id, score, source_file_names
        max_chars: Maximum character limit for context

    Returns:
        Formatted context string
    """
    parts = []
    total = 0

    for chunk in chunks:
        header = (
            f"\n--- Chunk: {chunk.get('chunk_id', 'unknown')} "
            f"(Score: {chunk.get('score', 0):.4f}, "
            f"Files: {', '.join(chunk.get('source_file_names', []))}) ---\n"
        )
        body = chunk.get("text", "").strip()
        block = header + body + "\n"

        if total + len(block) > max_chars:
            break

        parts.append(block)
        total += len(block)

    return "".join(parts).strip()


def run_chat_query(
        *,
        patient_id: str,
        doctor_id: str,
        message: str,
        file_ids: Optional[List[str]] = None,
        k: int = 5,
        use_gemini: bool = True,
) -> dict:
    """
    Run a semantic search on retrieved chunks and optionally get Gemini's answer.

    Args:
        patient_id: Patient's ID
        doctor_id: Doctor's ID
        message: User's question
        file_ids: Optional list of specific file IDs to filter chunks from.
                  If provided, only chunks from these files are retrieved.
        k: Number of top chunks to retrieve
        use_gemini: Whether to send chunks to Gemini for answer generation

    Returns:
        {
            "hits": list[dict],  # Retrieved chunks with scores
            "context": str,      # Formatted context string
            "answer": str,       # Gemini's answer (if use_gemini=True)
            "gemini_ok": bool,   # Whether Gemini call was successful
            "chunks_used": int,  # Number of chunks used by Gemini
            "error": str (optional) # Error message if any
        }
    """

    # Retrieve relevant chunks
    hits = top_k_chunks(
        patient_id=patient_id,
        doctor_id=doctor_id,
        query=message,
        file_ids=file_ids,
        k=k,
        min_score=-1.0,  # Accept all scores (can be adjusted)
    )

    # Build context from retrieved chunks

    result = {
    }

    # Optionally send to Gemini
    if use_gemini and hits:
        gemini_result = send_chunks_to_gemini(
            question=message,
            chunks=hits,
            model="gemini-2.5-flash",
        )

        result["gemini_ok"] = gemini_result.get("ok", False)
        result["answer"] = gemini_result.get("answer", "")

        print("resultttt is ", result)

        if not gemini_result.get("ok"):
            result["error"] = gemini_result.get("error", "Unknown error")
    else:
        result["gemini_ok"] = False
        result["answer"] = ""
        result["chunks_used"] = 0
        if not hits:
            result["error"] = "No relevant chunks found for this query"

    return result
