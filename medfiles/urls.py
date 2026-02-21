#medfiles/urls.py

from django.urls import path
from .views import PatientUploadFilesView, DoctorListPatientFilesView, DoctorAnalyzeFilesView, \
    DoctorUploadFilesForPatientView, DoctorChatQueryView

urlpatterns = [
    # patient uploads
    path("patient/upload/", PatientUploadFilesView.as_view()),

    # doctor lists a patient's files
    path("doctor/patients/<str:patient_id>/files/", DoctorListPatientFilesView.as_view()),

    # doctor analyzes selected files
    path("doctor/analyze/", DoctorAnalyzeFilesView.as_view()),
    path("doctor/patient-upload/", DoctorUploadFilesForPatientView.as_view()),
    path("doctor/chat-query/", DoctorChatQueryView.as_view()),

]