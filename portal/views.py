from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView
from django.contrib.auth import get_user_model
from django.db import IntegrityError

from .models import PatientDoctorAccess
from .serializers import (
    PatientDoctorAccessSerializer,
    DoctorRequestAccessCreateSerializer,
    PatientGrantDoctorCreateSerializer,
)
from .permissions import IsDoctor, IsPatient

User = get_user_model()

# ---------------------------
# Doctor endpoints
# ---------------------------

class DoctorApprovedPatientsView(generics.ListAPIView):
    """
    Doctor dashboard: list patients who approved this doctor.
    GET /api/portal/doctor/patients/
    """
    permission_classes = [IsDoctor]
    serializer_class = PatientDoctorAccessSerializer

    def get_queryset(self):
        return PatientDoctorAccess.objects.filter(
            doctor=self.request.user, status=PatientDoctorAccess.Status.APPROVED
        ).order_by("-updated_at")


class DoctorOutgoingRequestsView(generics.ListAPIView):
    """
    Doctor: list requests he sent that are still pending.
    GET /api/portal/doctor/requests/
    """
    permission_classes = [IsDoctor]
    serializer_class = PatientDoctorAccessSerializer

    def get_queryset(self):
        return PatientDoctorAccess.objects.filter(
            doctor=self.request.user,
            requested_by="doctor",
            status=PatientDoctorAccess.Status.PENDING,
        ).order_by("-created_at")


class DoctorRequestAccessView(APIView):
    """
    Doctor requests access to a patient.
    POST /api/portal/doctor/request-access/
    Body: { "patient_id": "...", "note": "..." }
    """
    permission_classes = [IsDoctor]

    def post(self, request):
        ser = DoctorRequestAccessCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)

        patient = User.objects.get(id=ser.validated_data["patient_id"])
        note = ser.validated_data.get("note", "")

        # If already exists, return it
        existing = PatientDoctorAccess.objects.filter(doctor=request.user, patient=patient).first()
        if existing:
            # If it was rejected/revoked, allow doctor to re-request by setting pending again
            if existing.status in [PatientDoctorAccess.Status.REJECTED, PatientDoctorAccess.Status.REVOKED]:
                existing.status = PatientDoctorAccess.Status.PENDING
                existing.requested_by = "doctor"
                existing.note = note
                existing.save()
                return Response(
                    {
                        "message": "Access request re-submitted.",
                        "data": PatientDoctorAccessSerializer(existing).data,
                    },
                    status=status.HTTP_200_OK,
                )

            return Response(
                {
                    "message": "Relationship already exists.",
                    "data": PatientDoctorAccessSerializer(existing).data,
                },
                status=status.HTTP_200_OK,
            )

        try:
            rel = PatientDoctorAccess.objects.create(
                doctor=request.user,
                patient=patient,
                status=PatientDoctorAccess.Status.PENDING,
                requested_by="doctor",
                note=note,
            )
        except IntegrityError:
            rel = PatientDoctorAccess.objects.get(doctor=request.user, patient=patient)

        return Response(
            {"message": "Access request sent successfully.", "data": PatientDoctorAccessSerializer(rel).data},
            status=status.HTTP_201_CREATED,
        )


# ---------------------------
# Patient endpoints
# ---------------------------

class PatientIncomingRequestsView(generics.ListAPIView):
    """
    Patient: list pending requests from doctors.
    GET /api/portal/patient/requests/
    """
    permission_classes = [IsPatient]
    serializer_class = PatientDoctorAccessSerializer

    def get_queryset(self):
        return PatientDoctorAccess.objects.filter(
            patient=self.request.user,
            requested_by="doctor",
            status=PatientDoctorAccess.Status.PENDING,
        ).order_by("-created_at")


class PatientApproveRejectRequestView(APIView):
    """
    Patient approves/rejects a doctor request.
    POST /api/portal/patient/requests/<rel_id>/decision/
    Body: { "decision": "approved" | "rejected" }
    """
    permission_classes = [IsPatient]

    def post(self, request, rel_id):
        decision = (request.data.get("decision") or "").strip().lower()
        if decision not in ["approved", "rejected"]:
            return Response({"detail": "decision must be 'approved' or 'rejected'."}, status=400)

        rel = PatientDoctorAccess.objects.filter(id=rel_id, patient=request.user).first()
        if not rel:
            return Response({"detail": "Request not found."}, status=404)

        if rel.status != PatientDoctorAccess.Status.PENDING:
            return Response({"detail": f"Cannot change a non-pending request ({rel.status})."}, status=400)

        rel.status = PatientDoctorAccess.Status.APPROVED if decision == "approved" else PatientDoctorAccess.Status.REJECTED
        rel.save()

        msg = "Access approved." if decision == "approved" else "Access rejected."
        return Response({"message": msg, "data": PatientDoctorAccessSerializer(rel).data}, status=200)


class PatientApprovedDoctorsView(generics.ListAPIView):
    """
    Patient portal: list doctors who have approved access to patient docs.
    GET /api/portal/patient/doctors/
    """
    permission_classes = [IsPatient]
    serializer_class = PatientDoctorAccessSerializer

    def get_queryset(self):
        return PatientDoctorAccess.objects.filter(
            patient=self.request.user, status=PatientDoctorAccess.Status.APPROVED
        ).order_by("-updated_at")


class PatientGrantDoctorAccessView(APIView):
    """
    Patient selects a doctor and grants access directly.
    (This can create approved relationship immediately.)
    POST /api/portal/patient/grant-doctor/
    Body: { "doctor_id": "...", "note": "..." }
    """
    permission_classes = [IsPatient]

    def post(self, request):
        ser = PatientGrantDoctorCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)

        doctor = User.objects.get(id=ser.validated_data["doctor_id"])
        note = ser.validated_data.get("note", "")

        existing = PatientDoctorAccess.objects.filter(doctor=doctor, patient=request.user).first()
        if existing:
            # If patient grants again, force approved (unless you want to keep rejected)
            existing.status = PatientDoctorAccess.Status.APPROVED
            existing.requested_by = "patient"
            existing.note = note
            existing.save()
            return Response(
                {"message": "Access already existed; now set to approved.", "data": PatientDoctorAccessSerializer(existing).data},
                status=200,
            )

        rel = PatientDoctorAccess.objects.create(
            doctor=doctor,
            patient=request.user,
            status=PatientDoctorAccess.Status.APPROVED,
            requested_by="patient",
            note=note,
        )
        return Response(
            {"message": "Doctor access granted successfully.", "data": PatientDoctorAccessSerializer(rel).data},
            status=201,
        )


# ---------------------------
# Common: revoke access (either side)
# ---------------------------

class RevokeAccessView(APIView):
    """
    Either doctor or patient can revoke an approved relationship.
    POST /api/portal/access/<rel_id>/revoke/
    """
    def post(self, request, rel_id):
        rel = PatientDoctorAccess.objects.filter(id=rel_id).first()
        if not rel:
            return Response({"detail": "Relationship not found."}, status=404)

        # must be either the doctor or patient on this relationship
        if str(rel.doctor_id) != str(request.user.id) and str(rel.patient_id) != str(request.user.id):
            return Response({"detail": "Not authorized."}, status=403)

        rel.status = PatientDoctorAccess.Status.REVOKED
        rel.save()
        return Response({"message": "Access revoked.", "data": PatientDoctorAccessSerializer(rel).data}, status=200)



from rest_framework.permissions import IsAuthenticated
from rest_framework import generics
from django.db.models import Q
from django.contrib.auth import get_user_model
from .permissions import IsDoctor
from .serializers import UserMiniSerializer

User = get_user_model()

class DoctorPatientSearchView(generics.ListAPIView):
    """
    Doctor can search patients by username/email.
    GET /api/portal/doctor/patient-search/?q=anil
    """
    permission_classes = [IsDoctor]
    serializer_class = UserMiniSerializer

    def get_queryset(self):
        q = (self.request.query_params.get("q") or "").strip()
        if not q:
            return User.objects.none()

        return User.objects.filter(
            role="patient"
        ).filter(
            Q(username__icontains=q) | Q(email__icontains=q)
        ).order_by("username")[:20]


from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from .models import FileUploadRequest, PatientDoctorAccess
from .serializers import FileUploadRequestSerializer
from .permissions import IsDoctor, IsPatient

class DoctorCreateUploadRequestView(APIView):
    """
    Doctor requests patient to upload/send files.
    POST /api/portal/doctor/upload-request/
    Body: { "patient_id": "...", "message": "Please upload your lab reports" }
    """
    permission_classes = [IsDoctor]

    def post(self, request):
        patient_id = (request.data.get("patient_id") or "").strip()
        message = (request.data.get("message") or "").strip()

        if not patient_id:
            return Response({"detail": "patient_id is required."}, status=400)

        # only allowed if doctor has APPROVED access
        has_access = PatientDoctorAccess.objects.filter(
            doctor=request.user, patient_id=patient_id, status="approved"
        ).exists()
        if not has_access:
            return Response({"detail": "You must have approved access first."}, status=403)

        fr = FileUploadRequest.objects.create(
            doctor=request.user,
            patient_id=patient_id,
            message=message,
        )
        return Response(
            {"message": "Upload request sent.", "data": FileUploadRequestSerializer(fr).data},
            status=status.HTTP_201_CREATED,
        )


class PatientListUploadRequestsView(APIView):
    """
    Patient sees upload requests from doctors.
    GET /api/portal/patient/upload-requests/
    """
    permission_classes = [IsPatient]

    def get(self, request):
        qs = FileUploadRequest.objects.filter(patient=request.user, is_open=True).order_by("-created_at")
        return Response(FileUploadRequestSerializer(qs, many=True).data)


class PatientCloseUploadRequestView(APIView):
    """
    Patient closes an upload request after uploading files.
    POST /api/portal/patient/upload-requests/<req_id>/close/
    """
    permission_classes = [IsPatient]

    def post(self, request, req_id):
        fr = FileUploadRequest.objects.filter(id=req_id, patient=request.user).first()
        if not fr:
            return Response({"detail": "Request not found."}, status=404)
        fr.is_open = False
        fr.save()
        return Response({"message": "Request closed."}, status=200)