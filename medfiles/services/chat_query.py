from medfiles.utils.retrieval import top_k_chunks

def build_context(snippets: list[dict], max_chars: int = 6000) -> str:
    """
    Build a context string from retrieved chunks.
    Keeps it bounded to avoid huge payloads.
    """
    parts = []
    total = 0
    for s in snippets:
        header = f"\n---\nchunk_id={s['chunk_id']} score={s['score']:.4f}\n"
        body = s["text"].strip()
        block = header + body + "\n"
        if total + len(block) > max_chars:
            break
        parts.append(block)
        total += len(block)
    return "".join(parts).strip()

def run_chat_query(*, patient_id: str, doctor_id: str, message: str, k: int = 5) -> dict:
    """
    Retrieve relevant chunks for the query.
    Phase-2 later: pass 'context' + 'message' into LLM.
    """
    hits = top_k_chunks(patient_id=patient_id, doctor_id=doctor_id, query=message, k=k)
    context = build_context(hits)
    return {"hits": hits, "context": context}