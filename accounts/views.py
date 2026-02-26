from rest_framework import generics, permissions
from .serializers import RegisterSerializer, UserMeSerializer

from rest_framework_simplejwt.views import TokenObtainPairView
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
class RegisterView(generics.CreateAPIView):
    permission_classes = [permissions.AllowAny]
    serializer_class = RegisterSerializer


class MeView(generics.RetrieveAPIView):
    serializer_class = UserMeSerializer

    def get_object(self):
        return self.request.user


class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)
        # optional claims
        token["role"] = user.role
        token["username"] = user.username
        return token

    def validate(self, attrs):
        data = super().validate(attrs)
        # include user payload for frontend routing
        data["user"] = {
            "id": str(self.user.id),
            "username": self.user.username,
            "email": self.user.email,
            "role": self.user.role,
        }
        return data


class LoginView(TokenObtainPairView):
    serializer_class = CustomTokenObtainPairSerializer



# accounts/views.py
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.views.decorators.http import require_GET
from django.db.models import Count

from portal.models import PatientDoctorAccess, FileUploadRequest
from medfiles.models import PatientFile, PatientDocChunk

User = get_user_model()


def _is_admin(user) -> bool:
    # Accept either Django superuser/staff OR your custom role="admin"
    return bool(
        user
        and user.is_authenticated
        and (user.is_superuser or user.is_staff or getattr(user, "role", None) == "admin")
    )


# accounts/views.py
from django.http import JsonResponse
from django.views.decorators.http import require_GET
from django.contrib.auth import get_user_model
from django.db.models import Count

from bson import ObjectId  # pip install pymongo (usually already with mongo backend)
from portal.models import PatientDoctorAccess, FileUploadRequest
from medfiles.models import PatientFile, PatientDocChunk

User = get_user_model()


def _json_safe(obj):
    """
    Recursively convert Mongo ObjectId + other non-JSON-safe objects to JSON-safe.
    - ObjectId -> str
    - dict/list/tuple -> recurse
    """
    if isinstance(obj, ObjectId):
        return str(obj)
    if isinstance(obj, dict):
        return {k: _json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_json_safe(v) for v in obj]
    return obj

from django.db.models import Count
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAdminUser, IsAuthenticated


# adjust these imports to your project
# from .models import User, PatientDoctorAccess, FileUploadRequest, PatientFile, PatientDocChunk
# from .utils import _json_safe


class AdminDashboardDataView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, *args, **kwargs):
        # ---- Users ----
        users_by_role = (
            User.objects.values("role")
            .annotate(count=Count("id"))
            .order_by("role")
        )

        total_users = User.objects.count()

        recent_users = list(
            User.objects.order_by("-date_joined")
            .values("id", "username", "email", "role", "is_active", "date_joined")[:50]
        )

        # ---- Access relationships ----
        links_by_status = (
            PatientDoctorAccess.objects.values("status")
            .annotate(count=Count("id"))
            .order_by("status")
        )

        recent_links = list(
            PatientDoctorAccess.objects.order_by("-updated_at")
            .values(
                "id",
                "status",
                "requested_by",
                "note",
                "created_at",
                "updated_at",
                "doctor_id",
                "patient_id",
            )[:100]
        )

        # ---- Upload requests ----
        reqs_by_open = (
            FileUploadRequest.objects.values("is_open")
            .annotate(count=Count("id"))
            .order_by("is_open")
        )

        recent_upload_requests = list(
            FileUploadRequest.objects.order_by("-created_at")
            .values(
                "id",
                "doctor_id",
                "patient_id",
                "message",
                "is_open",
                "created_at",
            )[:100]
        )

        # ---- Files ----
        total_files = PatientFile.objects.count()
        processed_files = PatientFile.objects.filter(is_processed=True).count()

        recent_files = list(
            PatientFile.objects.order_by("-uploaded_at")
            .values(
                "id",
                "patient_id",
                "doctor_id",
                "original_name",
                "mime_type",
                "file_type",
                "file",
                "uploaded_at",
                "is_processed",
            )[:100]
        )

        # ---- Chunks ----
        total_chunks = PatientDocChunk.objects.count()

        recent_chunks = list(
            PatientDocChunk.objects.order_by("-created_at")
            .values(
                "id",
                "patient_id",
                "doctor_id",
                "batch_hash",
                "chunk_id",
                "chunk_index",
                "source_file_ids",
                "source_file_names",
                "created_at",
                "embedding_model",
                "embedding_norm",
            )[:100]
        )

        payload = {
            "summary": {
                "users_total": total_users,
                "users_by_role": list(users_by_role),
                "links_by_status": list(links_by_status),
                "upload_requests_by_open": list(reqs_by_open),
                "files_total": total_files,
                "files_processed": processed_files,
                "chunks_total": total_chunks,
            },
            "recent": {
                "users": recent_users,
                "access_links": recent_links,
                "upload_requests": recent_upload_requests,
                "files": recent_files,
                "chunks": recent_chunks,
            },
        }

        # DRF Response handles JSON rendering; ensure values are JSON-safe if you use decimals/datetimes/etc.
        return Response(_json_safe(payload), status=200)