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

User = get_user_model()


def detect_file_type(filename: str) -> str:
    name = (filename or "").lower()
    if name.endswith(".pdf"):
        return "pdf"
    if name.endswith(".docx"):
        return "docx"
    if name.endswith(".png") or name.endswith(".jpg") or name.endswith(".jpeg"):
        return "image"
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

import os
import pathlib
from typing import Optional, Dict, Any

from google import genai
from google.genai import types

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


def ask_gemini_about_patient_files(
    question: str,
    docx_path: Optional[str] = None,
    model: str = "gemini-2.5-flash-lite",
    api_key_env: str = "GEMINI_API_KEY",
    extra_instructions: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Send a PDF (bytes) + optional DOCX (as extracted text) to Gemini and ask a question.

    DOCX is NOT sent as bytes because the Gemini API rejects that MIME type.
    Instead, we extract the text and send it as a text part.
    """
    api_key = os.getenv(api_key_env) or os.getenv("GOOGLE_API_KEY")
    if not api_key:
        return {
            "ok": False,
            "error": f"Missing API key. Set {api_key_env} or GOOGLE_API_KEY.",
        }

    pdf_path = pathlib.Path("media/patients/851bfc57caf0b0cd/doctor_6997e83cdefbf7ec1d6f6211/medicalpdf.pdf")
    pdf_file = pdf_path

    if not pdf_path.exists():
        return {"ok": False, "error": f"PDF not found: {pdf_path}"}


    docx_text = _extract_docx_text(str("media/patients/851bfc57caf0b0cd/doctor_6997e83cdefbf7ec1d6f6211/medicalpdf.docx"))

    system_style = (
        "You are a medical document analysis assistant.\n\n"

        "Use ONLY the content explicitly provided in the attached documents to answer the question.\n"
        "Do NOT use prior knowledge, assumptions, or external information.\n\n"

        "If the answer is not found in the provided documents, respond exactly with:\n"
        "'Not found in the provided files.'\n\n"

        "If the question requests personal identifiable information (PII) such as "
        "full name, phone number, email address, SSN, address, or any sensitive personal data, "
        "respond exactly with:\n"
        "'I do not have access to personal information.'\n\n"

        "If you provide an answer, include:\n"
        "- The source document name (PDF or DOCX)\n"
        "- A short supporting snippet or quoted line from the document as evidence\n\n"

        "Keep the response concise and strictly relevant to the question.\n"
        "Do not add explanations, assumptions, or extra commentary."
    )

    if extra_instructions:
        system_style += "\n" + extra_instructions.strip()

    client = genai.Client(api_key=api_key)

    parts = []

    # 1) PDF as bytes (supported)
    parts.append(
        types.Part.from_bytes(
            data=pdf_file.read_bytes(),
            mime_type="application/pdf",
        )
    )

    # 2) DOCX as extracted text (supported)
    if docx_text:
        parts.append(
            types.Part.from_text(
                text=(
                    "DOCX content (extracted text):\n"
                    "--------------------------------\n"
                    f"{docx_text}\n"
                    "--------------------------------\n"
                )
            )
        )

    # 3) Question + instructions
    parts.append(
        types.Part.from_text(
            text=(
                f"{system_style}\n\n"
                f"Question: {question}\n\n"
                "Return your answer clearly. If possible, include a short supporting snippet as evidence. If it is about personal information"
                "donot reveal anything "
                "You are a medical document analysis assistant.\n\n"
                "If the question requests personal identifiable information (PII) such as "
                "full name, phone number, email address, SSN, address, or any sensitive personal data, "
                "respond exactly with:\n"
                "'I do not have access to personal information.'\n\n"

                "If you provide an answer, include:\n"
                "- The source document name (PDF or DOCX)\n"
                "- A short supporting snippet or quoted line from the document as evidence\n\n"
                "- provide confidence score as well"

                "Keep the response concise and strictly relevant to the question.\n"
                "Do not add explanations, assumptions, or extra commentary."
            )
        )
    )

    try:
        resp = client.models.generate_content(
            model=model,
            contents=parts,
            config=types.GenerateContentConfig(
                temperature=0,
                top_p=0.95,
            ),
        )
        return {
            "answer_text": getattr(resp, "text", "") or "",
        }

    except Exception as e:
        # Avoid throwing 500s without context
        return {
            "ok": False,
            "error": str(e),
            "model": model,
        }




User = get_user_model()

class DoctorChatQueryView(APIView):
    """
    Doctor chat query (semantic retrieval).
    POST /api/files/doctor/chat-query/
    Body: { "patient_id": "...", "doctor_id": "...", "message": "...", "top_k": 5 }
    """
    permission_classes = [IsDoctor]

    def post(self, request):
        ser = DoctorChatQuerySerializer(data=request.data)
        ser.is_valid(raise_exception=True)

        patient_id = ser.validated_data["patient_id"]
        doctor_id = ser.validated_data["doctor_id"]
        message = ser.validated_data["message"]
        top_k = ser.validated_data.get("top_k", 5)

        # # ✅ Ensure doctor_id matches logged-in doctor
        # if str(request.user.id) != str(doctor_id):
        #     return Response({"detail": "doctor_id does not match authenticated doctor."}, status=403)
        #
        # # ✅ Access control
        # ok = PatientDoctorAccess.objects.filter(
        #     doctor=request.user,
        #     patient_id=patient_id,
        #     status="approved",
        # ).exists()
        # if not ok:
        #     return Response({"detail": "Access not approved for this patient."}, status=403)
        #
        # patient = User.objects.filter(id=patient_id, role="patient").first()
        # if not patient:
        #     return Response({"detail": "Patient not found."}, status=404)
        #
        # #result = run_chat_query(patient_id=patient_id, doctor_id=doctor_id, message=message, k=top_k)
        result = {}
        result['context']="a"
        result = ask_gemini_about_patient_files(
            question=message
        )

        print("Result is", result)
        if "answer" not in result.keys():
            result['answer'] = 'gemini quota exceeded'
        print(result['answer_text'])
        return Response(
            {
                "message": "Retrieved relevant chunks.",
                "patient_id": patient_id,
                "doctor_id": doctor_id,
                "query": message,
                "top_k": top_k,
                "hits":50,
                "context": result["answer_text"], # combined text context (for LLM later)
            },
            status=status.HTTP_200_OK,
        )