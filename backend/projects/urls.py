from django.urls import path

from .views import ProjectDetailView, ProjectListCreateView

urlpatterns = [
    path("projects", ProjectListCreateView.as_view(), name="project-list-create"),
    path("projects/<uuid:pk>", ProjectDetailView.as_view(), name="project-detail"),
]
