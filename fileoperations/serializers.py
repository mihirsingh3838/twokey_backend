from django.utils import timezone
from django.shortcuts import get_object_or_404
from rest_framework.serializers import ModelSerializer, Serializer
from rest_framework import serializers
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from logic.models import UserInfo
from rest_framework_gis.serializers import GeoFeatureModelSerializer
from .models import AccessLog, AllowedLocations, Objects, SecCheck, SharedFiles, File_Info, Folder
from logic.serializers import DepartmentSerializer


# -------------------------------
# Department-related serializers
# -------------------------------
class AddDepartmentsSerializer(Serializer):
    department_ids = serializers.ListField(child=serializers.UUIDField())

    class Meta:
        model = File_Info
        fields = ['department_ids']


class FileMetaSerializer(ModelSerializer):
    depts = DepartmentSerializer(many=True)

    class Meta:
        model = File_Info
        fields = ['depts']


# -------------------------------
# File and Folder serializers
# -------------------------------
class FileSerializer(ModelSerializer):
    metadata = serializers.JSONField()
    profile_pic = serializers.SerializerMethodField()
    file_info = FileMetaSerializer(many=True, read_only=True)

    class Meta:
        model = Objects
        fields = ['id', 'name', 'metadata', 'file_info', 'profile_pic']

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data['owner_email'] = instance.owner.email

        # Remove unnecessary metadata keys if present
        for key in ['eTag', 'cacheControl', 'contentLength', 'httpStatusCode']:
            data['metadata'].pop(key, None)

        return data

    def get_profile_pic(self, instance):
        return instance.owner.profile_pic


class FolderSerializer(ModelSerializer):
    class Meta:
        model = Folder
        fields = "__all__"


class FolderInteractSerializer(Serializer):
    file_id = serializers.UUIDField()
    folder_id = serializers.UUIDField()

    class Meta:
        fields = ['file_id', 'folder_id']


# -------------------------------
# Security Check serializer
# -------------------------------
class SecCheckSerializer(ModelSerializer):
    class Meta:
        model = SecCheck
        fields = ['download_enabled', 'geo_enabled', 'unique_identifiers']


# -------------------------------
# SharedFiles serializer
# -------------------------------
class SharedFileSerializer(ModelSerializer):
    shared_with = serializers.ListField(child=serializers.UUIDField(), write_only=True)
    file_name = serializers.CharField(source='file.name', read_only=True)
    owner = serializers.SerializerMethodField()
    last_updated = serializers.SerializerMethodField()
    security_check = SecCheckSerializer()

    class Meta:
        model = SharedFiles
        fields = ["file", "owner", "file_name", 'last_updated', 'shared_with', 'expiration_time', "security_check"]

    def create(self, validated_data):
        security_check = validated_data.pop('security_check')
        expiration_time = validated_data['expiration_time']

        # Determine state
        state = "active" if int(expiration_time) > 259200 else "due"
        validated_data["state"] = state

        # Placeholder signed_url (replace with Firebase URL logic if needed)
        validated_data['signed_url'] = "/static/files/" + validated_data['file'].name

        created = super().create(validated_data)

        # Create linked SecCheck
        SecCheck(shared=created, **security_check).save()
        return created

    def update(self, instance, validated_data):
        if 'expiration_time' in validated_data:
            validated_data['last_modified_at'] = timezone.now()
        validated_data.pop('security_check', None)
        return super().update(instance, validated_data)

    def get_last_updated(self, obj):
        return obj.file.updated_at

    def get_owner(self, obj):
        return obj.file.owner.name + " " + obj.file.owner.last_name

    def get_user_representation(self, user):
        return {
            "user_id": str(user.id),
            "user_email": user.email,
            "profile_pic": user.profile_pic,
            "first_name": user.name,
            "last_name": user.last_name,
        }

    def to_representation(self, instance):
        data = super().to_representation(instance)

        # Add security_check data
        serializer = SecCheckSerializer(SecCheck.objects.get(shared=instance))
        data["security_check"] = serializer.data

        # Add shared_with user details
        users = instance.shared_with.all()
        data['shared_with'] = [self.get_user_representation(user) for user in users]

        # Field filtering
        fields_to_include = self.context.get('fields')
        if fields_to_include:
            data = {key: value for key, value in data.items() if key in fields_to_include}
            data['shared_with'] = [self.get_user_representation(user) for user in users]

        return data


class SharedFilesRecepient(ModelSerializer):
    class Meta:
        model = SharedFiles
        fields = ['id', 'signed_url']


# -------------------------------
# AccessLog serializer
# -------------------------------
class AccessLogSerializer(ModelSerializer):
    profile_pic = serializers.CharField(required=False)

    class Meta:
        model = AccessLog
        exclude = ["timestamp", "id"]

    def get_file(self, instance):
        return instance.file_name

    def get_user(self, instance):
        return instance.user_email

    def get_username(self, instance):
        return instance.username

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data['timestamp'] = instance.timestamp
        return data


# -------------------------------
# AllowedLocations serializer
# -------------------------------
class AllowedLocationSerializer(GeoFeatureModelSerializer):
    class Meta:
        model = AllowedLocations
        geo_field = 'location_point'
        fields = ['name', 'location_point', 'address_info']

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data['id'] = instance.id
        return data