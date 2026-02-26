#medfiles/serializers.py

from rest_framework import serializers
from .models import PatientFile

class PatientFileSerializer(serializers.ModelSerializer):
    id = serializers.CharField(read_only=True)
    patient_id = serializers.CharField(source="patient.id", read_only=True)
    doctor_id = serializers.CharField(source="doctor.id", read_only=True)
    file_url = serializers.SerializerMethodField()

    class Meta:
        model = PatientFile
        fields = [
            "id",
            "patient_id",
            "doctor_id",
            "original_name",
            "mime_type",
            "file_type",
            "file_url",
            "uploaded_at",
            "is_processed",
        ]

    def get_file_url(self, obj):
        request = self.context.get("request")
        if not obj.file:
            return None
        url = obj.file.url
        return request.build_absolute_uri(url) if request else url


class PatientUploadSerializer(serializers.Serializer):
    doctor_id = serializers.CharField()
    files = serializers.ListField(child=serializers.FileField(), allow_empty=False)

    def validate(self, attrs):
        files = attrs.get("files") or []
        for f in files:
            name = (f.name or "").lower()
            if name.endswith(".pdf"):
                continue
            if name.endswith(".docx"):
                continue
            if name.endswith(".png") or name.endswith(".jpg") or name.endswith(".jpeg"):
                continue
            if name.endswith(".mp3") or name.endswith(".wav") :
                continue
            raise serializers.ValidationError(
                f"Unsupported file: {f.name}. Allowed: PDF, DOCX, PNG, JPG."
            )
        return attrs


class DoctorAnalyzeSerializer(serializers.Serializer):
    patient_id = serializers.CharField()
    doctor_id = serializers.CharField(required=False)  # ✅ allow it (doctor is still request.user)
    file_ids = serializers.ListField(child=serializers.CharField(), allow_empty=False)

class DoctorPatientUploadSerializer(serializers.Serializer):
    patient_id = serializers.CharField()
    files = serializers.ListField(child=serializers.FileField(), allow_empty=False)

    def validate(self, attrs):
        files = attrs.get("files") or []
        for f in files:
            name = (f.name or "").lower()
            if name.endswith(".pdf"):
                continue
            if name.endswith(".docx"):
                continue
            if name.endswith(".png") or name.endswith(".jpg") or name.endswith(".jpeg"):
                continue
            raise serializers.ValidationError(
                f"Unsupported file: {f.name}. Allowed: PDF, DOCX, PNG, JPG."
            )
        return attrs


class DoctorChatQuerySerializer(serializers.Serializer):
    patient_id = serializers.CharField()
    doctor_id = serializers.CharField()     # frontend sends it (still validated against request.user)
    message = serializers.CharField()
    file_ids = serializers.ListField(
        child=serializers.CharField(),
        required=False,
        allow_empty=True,
        default=None
    )  # Optional: filter chunks to specific files
    top_k = serializers.IntegerField(required=False, min_value=1, max_value=20, default=5)
