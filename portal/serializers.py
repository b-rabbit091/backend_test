from rest_framework import serializers
from django.contrib.auth import get_user_model
from .models import PatientDoctorAccess

User = get_user_model()

class UserMiniSerializer(serializers.ModelSerializer):
    id = serializers.CharField(read_only=True)

    class Meta:
        model = User
        fields = ["id", "username", "email", "role"]


class PatientDoctorAccessSerializer(serializers.ModelSerializer):
    id = serializers.CharField(read_only=True)
    doctor = UserMiniSerializer(read_only=True)
    patient = UserMiniSerializer(read_only=True)

    class Meta:
        model = PatientDoctorAccess
        fields = ["id", "doctor", "patient", "status", "requested_by", "note", "created_at", "updated_at"]


class DoctorRequestAccessCreateSerializer(serializers.Serializer):
    patient_id = serializers.CharField()
    note = serializers.CharField(required=False, allow_blank=True, max_length=500)

    def validate_patient_id(self, value):
        try:
            user = User.objects.get(id=value)
        except Exception:
            raise serializers.ValidationError("Patient not found.")
        if user.role != "patient":
            raise serializers.ValidationError("Target user is not a patient.")
        return value


class PatientGrantDoctorCreateSerializer(serializers.Serializer):
    doctor_id = serializers.CharField()
    note = serializers.CharField(required=False, allow_blank=True, max_length=500)

    def validate_doctor_id(self, value):
        try:
            user = User.objects.get(id=value)
        except Exception:
            raise serializers.ValidationError("Doctor not found.")
        if user.role != "doctor":
            raise serializers.ValidationError("Target user is not a doctor.")
        return value

from .models import FileUploadRequest

class FileUploadRequestSerializer(serializers.ModelSerializer):
    id = serializers.CharField(read_only=True)
    doctor = UserMiniSerializer(read_only=True)
    patient = UserMiniSerializer(read_only=True)

    class Meta:
        model = FileUploadRequest
        fields = ["id", "doctor", "patient", "message", "is_open", "created_at"]