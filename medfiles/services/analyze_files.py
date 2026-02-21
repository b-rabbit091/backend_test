from typing import List
from django.db import transaction

from medfiles.models import PatientFile, PatientDocChunk
from medfiles.utils.hashing import batch_hash_from_filenames
from medfiles.utils.extract_text import extract_text_by_filetype
from medfiles.utils.chunking import chunk_text
from medfiles.utils.embeddings import embed_texts, embedding_model_name


def build_chunk_id(batch_hash: str, idx: int) -> str:
    """
    chunk id = hash_of_all_file_names : chunk_index
    """
    return f"{batch_hash}:{idx}"


@transaction.atomic
def analyze_and_store_chunks(*, doctor, patient, files: List[PatientFile]) -> dict:
    """
    Extract → Chunk → Embed → Store in DB
    """

    file_names = [f.original_name for f in files]
    file_ids = [str(f.id) for f in files]
    batch_hash = batch_hash_from_filenames(file_names)

    # Optional: clear old batch chunks
    PatientDocChunk.objects.filter(
        patient=patient,
        doctor=doctor,
        batch_hash=batch_hash
    ).delete()

    created_count = 0
    errors = []
    all_chunks = []

    # -----------------------------
    # 1️⃣ Extract + Chunk
    # -----------------------------
    for f in files:
        print("files is " + f.file.path +"____"+ f.file_type)
        try:
            text = extract_text_by_filetype(f.file_type, f.file.path)

            if text:
                text = f"[SOURCE_FILE={f.original_name}]\n{text}"
                print("orig file", f.original_name)

            chunks = chunk_text(text, chunk_size=1200, overlap=200)
            all_chunks.extend(chunks)

        except Exception as e:
            errors.append({
                "file_id": str(f.id),
                "file_name": f.original_name,
                "error": str(e)
            })

    if not all_chunks:
        return {
            "batch_hash": batch_hash,
            "chunks_created": 0,
            "errors": errors,
        }

    # -----------------------------
    # 2️⃣ Generate Embeddings (batched)
    # -----------------------------
    BATCH_SIZE = 32
    all_embeddings = []

    for i in range(0, len(all_chunks), BATCH_SIZE):
        batch = all_chunks[i:i + BATCH_SIZE]
        vectors = embed_texts(batch)
        all_embeddings.extend(vectors)

    # -----------------------------
    # 3️⃣ Store in DB
    # -----------------------------
    for idx, (chunk_text_value, vector) in enumerate(zip(all_chunks, all_embeddings)):
        chunk_id = build_chunk_id(batch_hash, idx)

        PatientDocChunk.objects.create(
            patient=patient,
            doctor=doctor,
            batch_hash=batch_hash,
            chunk_id=chunk_id,
            chunk_index=idx,
            text=chunk_text_value,
            embedding=vector,
            embedding_model=embedding_model_name(),
            embedding_norm=True,
            source_file_ids=file_ids,
            source_file_names=file_names,
        )

        created_count += 1

    # -----------------------------
    # 4️⃣ Mark files processed
    # -----------------------------
    for f in files:
        f.is_processed = True
        f.save()

    return {
        "batch_hash": batch_hash,
        "chunks_created": created_count,
        "embedding_model": embedding_model_name(),
        "errors": errors,
    }