#medfiles/models.py

import os
import hashlib
from django.conf import settings
from django.db import models
from django_mongodb_backend.fields import ObjectIdAutoField

User = settings.AUTH_USER_MODEL

def safe_patient_token(patient_id: str) -> str:
    # anonymized token (does not expose real patient id in filenames)
    raw = f"{patient_id}:{settings.SECRET_KEY}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]

def upload_path(instance, filename):
    ext = os.path.splitext(filename)[1].lower()
    token = safe_patient_token(str(instance.patient_id))
    return f"patients/{token}/doctor_{instance.doctor_id}/{instance.id}{ext}"

class PatientFile(models.Model):
    id = ObjectIdAutoField(primary_key=True)

    patient = models.ForeignKey(User, on_delete=models.CASCADE, related_name="uploaded_files")
    doctor = models.ForeignKey(User, on_delete=models.CASCADE, related_name="received_files")

    original_name = models.CharField(max_length=255)
    mime_type = models.CharField(max_length=120, blank=True, default="")
    file_type = models.CharField(max_length=20, default="unknown")  # pdf, docx, image

    file = models.FileField(upload_to=upload_path)

    uploaded_at = models.DateTimeField(auto_now_add=True)

    # later: extraction/vector status
    is_processed = models.BooleanField(default=False)

    class Meta:
        indexes = [
            models.Index(fields=["patient", "doctor", "uploaded_at"]),
        ]

    def __str__(self):
        return f"{self.original_name} ({self.patient_id}->{self.doctor_id})"


    chunk_id = models.CharField(max_length=120, db_index=True)


import hashlib
from django.db import models
from django.conf import settings
from django_mongodb_backend.fields import ObjectIdAutoField

User = settings.AUTH_USER_MODEL
from django_mongodb_backend.fields import ArrayField
apps='medfiles'
class PatientDocChunk(models.Model):
    """
    Stores extracted + chunked text for a doctor/patient context.
    Vector fields will be added in Phase 2.
    """
    id = ObjectIdAutoField(primary_key=True)

    patient = models.ForeignKey(User, on_delete=models.CASCADE, related_name="doc_chunks_as_patient")
    doctor = models.ForeignKey(User, on_delete=models.CASCADE, related_name="doc_chunks_as_doctor")

    # Hash computed from *all selected file names* (sorted) for the analysis batch.
    batch_hash = models.CharField(max_length=64, db_index=True)

    # "chunk id" requirement: based on hash of all file names (batch_hash) + index suffix for uniqueness
    chunk_id = models.CharField(max_length=120, db_index=True,default=0)

    chunk_index = models.IntegerField()
    text = models.TextField()

    # Traceability
    source_file_ids = ArrayField(models.CharField(max_length=64), default=list)
    source_file_names = ArrayField(models.CharField(max_length=255), default=list)

    created_at = models.DateTimeField(auto_now_add=True)
    embedding = models.JSONField(default=list)  # list[float]
    embedding_model = models.CharField(max_length=80, default="BAAI/bge-small-en-v1.5")
    embedding_norm = models.BooleanField(default=True)  # stored normalized vector?
    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["patient", "doctor", "chunk_id"], name="uniq_patient_doctor_chunkid"),
        ]
        indexes = [
            models.Index(fields=["patient", "doctor", "batch_hash"]),
        ]

    def __str__(self):
        return f"{self.chunk_id} ({self.patient_id}->{self.doctor_id})"