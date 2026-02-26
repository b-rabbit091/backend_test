from typing import List
from django.db import transaction
import hashlib

from medfiles.models import PatientFile, PatientDocChunk
from medfiles.utils.hashing import sha256_hex
from medfiles.utils.extract_text import extract_text_by_filetype
from medfiles.utils.chunking import chunk_text
from medfiles.utils.embeddings import embed_texts, embedding_model_name


def build_chunk_id_for_file(file_id: str, idx: int) -> str:
    return f"{file_id}:{idx}"


def get_file_hash(file_name: str) -> str:
    """
    Generate deterministic hash for a single file name.
    """
    return sha256_hex(file_name)[:16]


@transaction.atomic
def analyze_and_store_chunks(*, doctor, patient, files: List[PatientFile]) -> dict:
    """
    Extract → Chunk → Embed → Store in DB (Per-file basis)

    Each file gets its own chunks, no mixing of chunks from different files.
    Each chunk tracks exactly which file it came from.
    """

    created_count = 0
    errors = []
    all_chunks_to_embed = []  # (file_obj, chunk_index, chunk_text, file_hash)

    # Batch hash for all files in this analysis session
    all_file_names = [f.original_name for f in files]
    batch_hash = sha256_hex("||".join(sorted(all_file_names)))

    for file_obj in files:
        print(f"Processing file: {file_obj.original_name} (Type: {file_obj.file_type})")

        try:
            file_hash = get_file_hash(file_obj.original_name)
            PatientDocChunk.objects.filter(
                patient=patient,
                doctor=doctor,
                source_file_ids__contains=[str(file_obj.id)],
            ).delete()
            # Extract text from file
            print("file type", file_obj.file_type)
            text = extract_text_by_filetype(file_obj.file_type, file_obj.file.path)

            if not text or not text.strip():
                errors.append({
                    "file_id": str(file_obj.id),
                    "file_name": file_obj.original_name,
                    "error": "No text extracted from file"
                })
                continue

            # Add file name as source marker
            text = f"[SOURCE_FILE={file_obj.original_name}]\n{text}"

            # Chunk the text
            chunks = chunk_text(text, chunk_size=1200, overlap=200)

            if not chunks:
                errors.append({
                    "file_id": str(file_obj.id),
                    "file_name": file_obj.original_name,
                    "error": "No chunks generated from file"
                })
                continue

            # Queue chunks for embedding
            for chunk_idx, chunk_text_value in enumerate(chunks):
                all_chunks_to_embed.append({
                    "file_obj": file_obj,
                    "file_hash": file_hash,
                    "chunk_index": chunk_idx,
                    "chunk_text": chunk_text_value,
                })

        except Exception as e:
            errors.append({
                "file_id": str(file_obj.id),
                "file_name": file_obj.original_name,
                "error": str(e)
            })
            continue

    if not all_chunks_to_embed:
        return {
            "batch_hash": batch_hash,
            "chunks_created": 0,
            "errors": errors,
            "embedding_model": embedding_model_name(),
        }

    # ✅ Generate embeddings (batched)
    chunk_texts_only = [c["chunk_text"] for c in all_chunks_to_embed]
    BATCH_SIZE = 32
    all_embeddings = []

    for i in range(0, len(chunk_texts_only), BATCH_SIZE):
        batch = chunk_texts_only[i:i + BATCH_SIZE]
        vectors = embed_texts(batch)
        all_embeddings.extend(vectors)

    # ✅ Store chunks in DB
    for chunk_data, vector in zip(all_chunks_to_embed, all_embeddings):
        file_obj = chunk_data["file_obj"]
        file_hash = chunk_data["file_hash"]
        chunk_idx = chunk_data["chunk_index"]
        chunk_text_value = chunk_data["chunk_text"]

        # Generate unique chunk ID per file
        chunk_id = build_chunk_id_for_file(file_hash, chunk_idx)


        PatientDocChunk.objects.create(
            patient=patient,
            doctor=doctor,
            batch_hash=batch_hash,
            chunk_id=chunk_id,
            chunk_index=chunk_idx,
            text=chunk_text_value,
            embedding=vector,
            embedding_model=embedding_model_name(),
            embedding_norm=True,
            source_file_ids=[str(file_obj.id)],
            source_file_names=[file_obj.original_name],
        )

        created_count += 1

    # ✅ Mark files as processed
    for f in files:
        f.is_processed = True
        f.save()

    return {
        "batch_hash": batch_hash,
        "chunks_created": created_count,
        "embedding_model": embedding_model_name(),
        "errors": errors,
    }