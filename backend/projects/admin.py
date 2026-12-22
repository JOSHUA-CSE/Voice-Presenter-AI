from django.contrib import admin

from .models import Project


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = ["title", "user", "output_format", "status", "created_at"]
    list_filter = ["output_format", "status", "language"]
    search_fields = ["title", "topic", "user__email"]
