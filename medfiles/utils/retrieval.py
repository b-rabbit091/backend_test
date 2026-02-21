import numpy as np
from medfiles.models import PatientDocChunk
from medfiles.utils.embeddings import embed_query

def top_k_chunks(patient_id: str, doctor_id: str, query: str, k: int = 5):
    qv = np.array(embed_query(query), dtype=np.float32)

    # Load only needed fields (text + embedding)
    qs = PatientDocChunk.objects.filter(patient_id=patient_id, doctor_id=doctor_id)

    scored = []
    for c in qs:
        if not c.embedding:
            continue
        ev = np.array(c.embedding, dtype=np.float32)

        # If embeddings are normalized, cosine sim = dot product
        score = float(np.dot(qv, ev))
        scored.append((score, c))

    scored.sort(key=lambda x: x[0], reverse=True)
    return scored[:k]

import numpy as np
from medfiles.models import PatientDocChunk
from medfiles.utils.embeddings import embed_query

def top_k_chunks(
    *,
    patient_id: str,
    doctor_id: str,
    query: str,
    k: int = 5,
    min_score: float = -1.0,
):
    """
    Returns list of dicts: {score, chunk_id, chunk_index, text, source_file_names}
    Assumes embeddings are normalized => cosine similarity = dot(query, chunk).
    """
    q = (query or "").strip()
    if not q:
        return []

    qv = np.array(embed_query(q), dtype=np.float32)

    qs = PatientDocChunk.objects.filter(patient_id=patient_id, doctor_id=doctor_id)

    scored = []
    for c in qs:
        if not c.embedding:
            continue
        ev = np.array(c.embedding, dtype=np.float32)

        # normalized cosine sim ≈ dot product
        score = float(np.dot(qv, ev))
        if score >= min_score:
            scored.append(
                {
                    "score": score,
                    "chunk_id": c.chunk_id,
                    "chunk_index": c.chunk_index,
                    "text": c.text,
                    "source_file_names": c.source_file_names,
                    "batch_hash": c.batch_hash,
                }
            )

    scored.sort(key=lambda x: x["score"], reverse=True)
    return scored[:k]
