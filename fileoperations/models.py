from django.db import models
from authenticate.models import Users
from logic.models import UserInfo, Organizations, Departments
from django.utils import timezone
from uuid import uuid4
import django.contrib.gis.db.models as location_model


class Objects(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4)
    bucket_name = models.CharField(max_length=100, blank=True, null=True)
    name = models.CharField(max_length=255, blank=True, null=True)
    owner = models.ForeignKey(UserInfo, on_delete=models.SET_NULL, blank=True, null=True, db_column='owner')
    created_at = models.DateTimeField(blank=True, null=True)
    updated_at = models.DateTimeField(blank=True, null=True)
    last_accessed_at = models.DateTimeField(blank=True, null=True)
    metadata = models.JSONField(blank=True, null=True)
    path_tokens = models.TextField(blank=True, null=True)
    version = models.CharField(max_length=100, blank=True, null=True)

    class Meta:
        managed = True
        db_table = 'objects'


class Folder(models.Model):
    id = models.CharField(primary_key=True, max_length=255)
    name = models.CharField(max_length=255)
    owner = models.CharField(max_length=255, null=False)
    org = models.CharField(max_length=255, null=False)
    dept = models.CharField(max_length=255, null=False)
    metadata = models.JSONField(blank=True, null=True)

    class Meta:
        db_table = "folder"


class File_Info(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4)
    file = models.ForeignKey(Objects, on_delete=models.CASCADE, related_name="file_info")
    org = models.ForeignKey(Organizations, on_delete=models.DO_NOTHING)
    depts = models.ManyToManyField(Departments)
    folder = models.ForeignKey('Folder', on_delete=models.SET_NULL, related_name='files', null=True, blank=True)

    class Meta:
        db_table = "file_info"


class SharedFiles(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4)
    file = models.ForeignKey(Objects, on_delete=models.CASCADE)
    shared_with = models.ManyToManyField(UserInfo, related_name='shared_files')
    expiration_time = models.BigIntegerField()
    last_modified_at = models.DateTimeField(default=timezone.now)
    signed_url = models.URLField(default="")
    state = models.CharField(max_length=50, default="active")

    class Meta:
        managed = True
        db_table = 'shared_files'


class AllowedLocations(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4)
    org = models.ForeignKey(Organizations, on_delete=models.CASCADE)
    name = models.CharField(max_length=100)
    location_point = location_model.PointField()
    address_info = models.JSONField(default=dict)

    class Meta:
        db_table = 'allowed_locations'


class SecCheck(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4)
    shared = models.ForeignKey(SharedFiles, on_delete=models.CASCADE, null=True, related_name='security_check')
    download_enabled = models.BooleanField(default=False)
    geo_enabled = models.ForeignKey(AllowedLocations, on_delete=models.SET_NULL, null=True, default=None)
    unique_identifiers = models.BooleanField(default=False)

    class Meta:
        db_table = 'security_checks'


class AccessLog(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4)
    user = models.UUIDField()
    username = models.CharField(max_length=100, default="")
    user_email = models.EmailField(default="")
    profile_pic = models.CharField(max_length=500, default="https://cdn-icons-png.flaticon.com/512/149/149071.png")
    file = models.UUIDField()
    file_name = models.CharField(max_length=500, default="")
    event = models.CharField(max_length=100, default="")
    org = models.ForeignKey(Organizations, on_delete=models.CASCADE, default=None, null=True)
    timestamp = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'access_log'