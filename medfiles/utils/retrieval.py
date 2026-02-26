import numpy as np
from medfiles.models import PatientDocChunk
from medfiles.utils.embeddings import embed_query
from django.db.models import Q


def top_k_chunks(
        *,
        patient_id: str,
        doctor_id: str,
        query: str,
        file_ids: list[str] = None,
        k: int = 5,
        min_score: float = -1.0,
) -> list[dict]:
    """
    Retrieve top-k most relevant chunks using semantic similarity.

    Args:
        patient_id: Patient's ID
        doctor_id: Doctor's ID
        query: Query/question text
        file_ids: Optional list of specific file IDs to filter chunks from.
                  If provided, ONLY chunks from these files are returned.
        k: Number of top chunks to return
        min_score: Minimum similarity score threshold

    Returns:
        List of dicts: {
            score: float (cosine similarity),
            chunk_id: str,
            chunk_index: int,
            text: str,
            source_file_ids: list[str],
            source_file_names: list[str]
        }
    """
    q = (query or "").strip()
    if not q:
        return []

    # Generate query embedding
    qv = np.array(embed_query(q), dtype=np.float32)

    # Get all chunks for this patient-doctor pair
    qs = PatientDocChunk.objects.filter(patient_id=patient_id, doctor_id=doctor_id)

    # Filter by specific files if provided
    if file_ids:
        file_ids = [str(fid) for fid in file_ids]  # Ensure strings
        # Filter chunks that contain any of the specified file IDs
        query_filter = Q()
        for fid in file_ids:
            query_filter |= Q(Q(source_file_ids__contains=[fid]))
        qs = qs.filter(query_filter)

    scored = []
    for c in qs:
        if not c.embedding:
            continue

        # Convert embedding to numpy array
        ev = np.array(c.embedding, dtype=np.float32)

        # Cosine similarity (assumes normalized embeddings)
        score = float(np.dot(qv, ev))

        # Apply minimum score threshold
        if score < min_score:
            continue

        scored.append({
            "score": score,
            "chunk_id": c.chunk_id,
            "chunk_index": c.chunk_index,
            "text": c.text,
            "source_file_ids": c.source_file_ids,
            "source_file_names": c.source_file_names,
        })

    # Sort by score (highest first)
    scored.sort(key=lambda x: x["score"], reverse=True)

    # Return top-k
    return scored[:k]


from django.db.models import Q

from django.db.models import Q


def get_chunks_by_file_ids(*, patient_id: str, doctor_id: str, file_ids: list[str]) -> list[dict]:
    if not file_ids:
        return []

    file_ids = [str(fid) for fid in file_ids]

    query_filter = Q()
    for fid in file_ids:
        query_filter |= Q(source_file_ids__contains=[fid])  # <-- KEY CHANGE

    qs = (
        PatientDocChunk.objects
        .filter(patient_id=patient_id, doctor_id=doctor_id)
        .filter(query_filter)
        .order_by("chunk_index")
    )

    return [{
        "chunk_id": c.chunk_id,
        "chunk_index": c.chunk_index,
        "text": c.text,
        "source_file_ids": c.source_file_ids,
        "source_file_names": c.source_file_names,
        "embedding": c.embedding,
    } for c in qs]
