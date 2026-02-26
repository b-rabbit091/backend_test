# mediles/views

from django.contrib.auth import get_user_model
from rest_framework import status, generics
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.parsers import MultiPartParser, FormParser

from portal.models import PatientDoctorAccess
from .models import PatientFile
from .serializers import PatientFileSerializer, PatientUploadSerializer, DoctorAnalyzeSerializer, \
    DoctorChatQuerySerializer
from .permissions import IsDoctor, IsPatient
from .services.chat_query import run_chat_query

User = get_user_model()


def detect_file_type(filename: str) -> str:
    name = (filename or "").lower()
    if name.endswith(".pdf"):
        return "pdf"
    if name.endswith(".docx"):
        return "docx"
    if name.endswith(".png") or name.endswith(".jpg") or name.endswith(".jpeg"):
        return "image"
    if name.endswith(".mp3"):
        return "mp3"
    return "unknown"


class PatientUploadFilesView(APIView):
    """
    Patient uploads files to a selected doctor.
    POST /api/files/patient/upload/
    form-data:
      doctor_id: <doctor ObjectId>
      files: <multiple files>
    """
    permission_classes = [IsPatient]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        # MultiPart -> files come as request.FILES.getlist("files")
        doctor_id = (request.data.get("doctor_id") or "").strip()
        files = request.FILES.getlist("files")

        ser = PatientUploadSerializer(data={"doctor_id": doctor_id, "files": files})
        ser.is_valid(raise_exception=True)

        doctor = User.objects.filter(id=doctor_id, role="doctor").first()
        if not doctor:
            return Response({"detail": "Doctor not found."}, status=404)

        # ✅ Patient must have approved/granted access to this doctor OR patient can upload anyway?
        # Typically: patient can upload if relationship is approved OR if patient grants doctor now.
        rel = PatientDoctorAccess.objects.filter(doctor=doctor, patient=request.user).first()
        if not rel or rel.status != "approved":
            return Response(
                {"detail": "You must grant/approve doctor access before uploading files."},
                status=403,
            )

        created = []
        for f in files:
            pf = PatientFile.objects.create(
                patient=request.user,
                doctor=doctor,
                original_name=f.name,
                mime_type=getattr(f, "content_type", "") or "",
                file_type=detect_file_type(f.name),
                file=f,
            )
            created.append(pf)

        return Response(
            {
                "message": "Files uploaded successfully.",
                "data": PatientFileSerializer(created, many=True, context={"request": request}).data,
            },
            status=status.HTTP_201_CREATED,
        )


class DoctorListPatientFilesView(generics.ListAPIView):
    """
    Doctor lists all files uploaded by a specific patient (only if approved access).
    GET /api/files/doctor/patients/<patient_id>/files/?type=pdf|docx|image
    """
    permission_classes = [IsDoctor]
    serializer_class = PatientFileSerializer

    def get_queryset(self):
        patient_id = self.kwargs["patient_id"]

        # Access control
        ok = PatientDoctorAccess.objects.filter(
            doctor=self.request.user,
            patient_id=patient_id,
            status="approved",
        ).exists()
        if not ok:
            return PatientFile.objects.none()

        qs = PatientFile.objects.filter(doctor=self.request.user, patient_id=patient_id).order_by("-uploaded_at")

        ftype = (self.request.query_params.get("type") or "").strip().lower()
        if ftype in ["pdf", "docx", "image"]:
            qs = qs.filter(file_type=ftype)

        return qs

    def list(self, request, *args, **kwargs):
        # If access denied, return 403 (better UX than empty list)
        patient_id = self.kwargs["patient_id"]
        ok = PatientDoctorAccess.objects.filter(
            doctor=request.user,
            patient_id=patient_id,
            status="approved",
        ).exists()
        if not ok:
            return Response({"detail": "Access not approved for this patient."}, status=403)

        return super().list(request, *args, **kwargs)


from django.contrib.auth import get_user_model
from medfiles.services.analyze_files import analyze_and_store_chunks

User = get_user_model()


class DoctorAnalyzeFilesView(APIView):
    permission_classes = [IsDoctor]

    def post(self, request):
        ser = DoctorAnalyzeSerializer(data=request.data)
        ser.is_valid(raise_exception=True)

        patient_id = ser.validated_data["patient_id"]
        file_ids = ser.validated_data["file_ids"]

        ok = PatientDoctorAccess.objects.filter(
            doctor=request.user,
            patient_id=patient_id,
            status="approved",
        ).exists()
        if not ok:
            return Response({"detail": "Access not approved for this patient."}, status=403)

        patient = User.objects.filter(id=patient_id, role="patient").first()
        if not patient:
            return Response({"detail": "Patient not found."}, status=404)

        files = list(
            PatientFile.objects.filter(
                id__in=file_ids,
                doctor=request.user,
                patient_id=patient_id,
            )
        )
        if len(files) != len(set(file_ids)):
            return Response({"detail": "One or more file_ids are invalid for this patient."}, status=400)

        result = analyze_and_store_chunks(doctor=request.user, patient=patient, files=files)

        return Response(
            {
                "message": "Files analyzed: extracted + chunked + saved to DB.",
                "patient_id": patient_id,
                "doctor_id": str(request.user.id),
                "batch_hash": result["batch_hash"],
                "chunks_created": result["chunks_created"],
                "errors": result["errors"],
                "files": PatientFileSerializer(files, many=True, context={"request": request}).data,
            },
            status=200,
        )


class DoctorUploadFilesForPatientView(APIView):
    """
    Doctor uploads files on behalf of/for a patient (doctor-side upload).
    POST /api/files/doctor/patient-upload/
    form-data:
      patient_id: <patient ObjectId>
      files: <multiple files>
    """
    permission_classes = [IsDoctor]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        patient_id = (request.data.get("patient_id") or "").strip()
        files = request.FILES.getlist("files")

        from .serializers import DoctorPatientUploadSerializer
        ser = DoctorPatientUploadSerializer(data={"patient_id": patient_id, "files": files})
        ser.is_valid(raise_exception=True)

        patient = User.objects.filter(id=patient_id, role="patient").first()
        if not patient:
            return Response({"detail": "Patient not found."}, status=404)

        # ✅ Only allowed if doctor has APPROVED access
        ok = PatientDoctorAccess.objects.filter(
            doctor=request.user,
            patient=patient,
            status="approved",
        ).exists()
        if not ok:
            return Response({"detail": "Access not approved for this patient."}, status=403)

        created = []
        for f in files:
            pf = PatientFile.objects.create(
                patient=patient,
                doctor=request.user,
                original_name=f.name,
                mime_type=getattr(f, "content_type", "") or "",
                file_type=detect_file_type(f.name),
                file=f,
            )
            created.append(pf)

        return Response(
            {
                "message": "Files uploaded successfully by doctor.",
                "data": PatientFileSerializer(created, many=True, context={"request": request}).data,
            },
            status=status.HTTP_201_CREATED,
        )


from docx import Document  # pip install python-docx


def _extract_docx_text(docx_path: str, max_chars: int = 80_000) -> str:
    """
    Extract text from a DOCX file. Truncates to max_chars to avoid huge prompts.
    """
    doc = Document(docx_path)
    parts = []
    for p in doc.paragraphs:
        t = (p.text or "").strip()
        if t:
            parts.append(t)

    text = "\n".join(parts).strip()
    if not text:
        return ""

    # truncate to keep request smaller
    if len(text) > max_chars:
        text = text[:max_chars] + "\n\n[TRUNCATED]"
    return text


User = get_user_model()


class DoctorChatQueryView(APIView):
    """
    Doctor chat query with semantic retrieval and Gemini AI response.
    POST /api/files/doctor/chat-query/

    Request body:
    {
        "patient_id": "<patient_id>",
        "doctor_id": "<doctor_id>",
        "message": "<question>",
        "file_ids": ["<file_id1>", "<file_id2>"],  # Optional: filter chunks to specific files
        "top_k": 5  # Optional: number of chunks to retrieve (default 5)
    }
    """
    permission_classes = [IsDoctor]

    def post(self, request):
        ser = DoctorChatQuerySerializer(data=request.data)
        ser.is_valid(raise_exception=True)

        patient_id = ser.validated_data["patient_id"]
        doctor_id = ser.validated_data["doctor_id"]
        message = ser.validated_data["message"]
        file_ids = ser.validated_data.get("file_ids", None)  # Optional file filter
        top_k = ser.validated_data.get("top_k", 5)

        # ✅ Ensure doctor_id matches logged-in doctor
        if str(request.user.id) != str(doctor_id):
            return Response(
                {"detail": "doctor_id does not match authenticated doctor."},
                status=403
            )

        # ✅ Verify doctor has access to patient
        ok = PatientDoctorAccess.objects.filter(
            doctor=request.user,
            patient_id=patient_id,
            status="approved",
        ).exists()
        if not ok:
            return Response(
                {"detail": "Access not approved for this patient."},
                status=403
            )

        patient = User.objects.filter(id=patient_id, role="patient").first()
        if not patient:
            return Response({"detail": "Patient not found."}, status=404)

        # ✅ If file_ids provided, validate they belong to this patient-doctor pair
        if file_ids:
            file_count = PatientFile.objects.filter(
                id__in=file_ids,
                patient_id=patient_id,
                doctor_id=request.user.id
            ).count()

            if file_count != len(set(file_ids)):
                return Response(
                    {"detail": "One or more file_ids are invalid for this patient."},
                    status=400
                )

        # Run semantic search with optional file filtering
        result = run_chat_query(
            patient_id=patient_id,
            doctor_id=doctor_id,
            message=message,
            file_ids=file_ids,
            k=top_k,
            use_gemini=True  # Enable Gemini by default
        )

        # Extract data for response

        response_data = {
            "message": "Query processed successfully.",
            "patient_id": patient_id,
            "doctor_id": doctor_id,
            "query": message,

            "context": result.get("answer", ""),  # Plain text context
        }

        return Response(response_data, status=status.HTTP_200_OK)
