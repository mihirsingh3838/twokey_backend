from django.db import models
import uuid

# ⚠️ NOTE:
# These models exist only so Django can run without errors.
# DO NOT run `makemigrations` or `migrate` — your real data lives in Firebase.
# These definitions are "local stubs" for reference only.

class Organizations(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    name = models.CharField(max_length=255, blank=True, null=True, unique=True)

    class Meta:
        managed = True
        db_table = 'organizations'


class Departments(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    name = models.CharField(max_length=255, blank=True, null=True)
    org = models.ForeignKey(Organizations, on_delete=models.CASCADE, default=None)
    metadata = models.JSONField(blank=True, null=True, default=dict)

    class Meta:
        managed = True
        db_table = 'departments'


class UserInfo(models.Model):
    # Personal Info
    id = models.UUIDField(primary_key=True)
    username = models.CharField(max_length=150, default='', null=True)
    name = models.CharField(max_length=150, default='', null=True)
    last_name = models.CharField(max_length=150, default='')
    email = models.EmailField(default=None)
    phone = models.BigIntegerField(default=None, null=True)
    profilePictureUrl = models.URLField(
        default="https://example.com/default-avatar.jpg", null=True
    )

    # Work Info
    org = models.CharField(max_length=255, default=None, null=False)
    role_priv = models.CharField(max_length=20, default="employee")
    dept = models.CharField(max_length=255, default=None, null=False)
    manager = models.ForeignKey('self', on_delete=models.SET_NULL, blank=True, null=True)

    # Address Info
    country = models.CharField(max_length=30, default='', blank=True)
    state = models.CharField(max_length=30, default='', blank=True)
    city = models.CharField(max_length=30, default='', blank=True)
    postal_code = models.IntegerField(default='', null=True, blank=True)

    is_approved = models.BooleanField(default=False)
    is_authenticated = models.BooleanField(default=False)
    is_active = models.BooleanField(default=False)
    metadata = models.JSONField(blank=True, null=True)

    confirmation_token = models.CharField(max_length=100, default='', null=True)
    raw_app_meta_data = models.JSONField(blank=True, null=True)
    encrypted_password = models.CharField(max_length=100, default='', null=True)

    googleCredentials = models.JSONField(blank=True, null=True)

    class Meta:
        managed = True
        db_table = 'user_info'


class Role(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    role = models.CharField(max_length=20)

    class Meta:
        db_table = 'user_roles'