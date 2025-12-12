import base64
import datetime
import time
import random
from email.message import EmailMessage
import json
import uuid
import bcrypt
from django.core.cache import cache
from django.core import exceptions
from django.contrib.gis.geos import Point
from django.contrib.gis.measure import Distance
from decouple import config
from django.db import connection, reset_queries
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.db.models import Prefetch
from django.views.decorators.csrf import csrf_exempt


import requests
from rest_framework.viewsets import GenericViewSet , ModelViewSet
from rest_framework.views import APIView
from rest_framework import mixins, generics
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes, authentication_classes

from backend.firebase_auth import FirebaseAuthBackend
from backend.firebase_admin_init import db
from backend import settings
from backend.custom_perm_classes import SuperadminRequired, OrgadminRequired, OthersPerm

from .models import *
from fileoperations.serializers import (
    AccessLogSerializer,
    AllowedLocationSerializer,
    FileSerializer,
    FileMetaSerializer,
    SharedFileSerializer,
    SharedFilesRecepient,
    AddDepartmentsSerializer,
    FolderSerializer,
    FolderInteractSerializer
)

from django.views.decorators.cache import cache_page
from django.utils.decorators import method_decorator

from firebase_admin import firestore, storage
from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
import os
import resend

from backend.settings import BREVO_KEY, RESEND_API_KEY
from sib_api_v3_sdk.rest import ApiException
import sib_api_v3_sdk

from opensearchpy import OpenSearch, RequestsHttpConnection

resend.api_key = RESEND_API_KEY


configuration = sib_api_v3_sdk.Configuration()

configuration.api_key['api-key'] = BREVO_KEY
api_instance = sib_api_v3_sdk.TransactionalEmailsApi(sib_api_v3_sdk.ApiClient(configuration))


Cache_TTL = 60

@csrf_exempt
@api_view(['POST'])
@permission_classes([OthersPerm])
@authentication_classes([FirebaseAuthBackend])
def add_drive_link(request):
    user = request.user
    org_id = user.org
    file_id = request.data.get('firestoreFileId')
    drive_link = request.data.get('driveLink')
    drive_file_id = request.data.get('driveFileId')
    sync_file = request.data.get('syncFile', False)
    try:
        file_ref = db.collection('files','organisations',org_id).document(file_id)
        file_ref.update({'drive_link': drive_link, 'drive_file_id':drive_file_id, 'sync_file':sync_file})
        return Response({'success':True,'message': 'Drive link added successfully'}, status=status.HTTP_200_OK)
    except Exception as e:
        return Response({'error': str(e), 'success':False}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    
@csrf_exempt
@api_view(['POST'])
@permission_classes([OthersPerm])
@authentication_classes([FirebaseAuthBackend])
def protect_file(request):
    user = request.user
    org_id = user.org
    file_id = request.data.get('fileId')
    password = request.data.get('password')

    # Hash the password using bcrypt
    hashed_password = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt())

    try:
        file_ref = db.collection('files','organisations',org_id).document(file_id)
        file_ref.update({'password': hashed_password.decode('utf-8'), 'has_password': True})
        return Response({'success':True,'message': 'Password added successfully'}, status=status.HTTP_200_OK)
    except Exception as e:
        return Response({'error': str(e), 'success':False}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    
# remove password
@csrf_exempt
@api_view(['PATCH'])
@permission_classes([OthersPerm])
@authentication_classes([FirebaseAuthBackend])
def remove_password(request, file_id):
    user = request.user
    org_id = user.org
    try:
        file_ref = db.collection('files','organisations',org_id).document(file_id)
        file_ref.update({'password': None, 'has_password': False})
        return Response({'success':True,'message': 'Password removed successfully'}, status=status.HTTP_200_OK)
    except Exception as e:
        return Response({'error': str(e), 'success':False}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    
@csrf_exempt
@api_view(['POST'])
@permission_classes([OthersPerm])
@authentication_classes([FirebaseAuthBackend])
def check_password(request):
    filePassword = request.data.get('filePassword')
    userPassword = request.data.get('userPassword')

    # Check if the password matches
    if bcrypt.checkpw(userPassword.encode('utf-8'), filePassword.encode('utf-8')):
        return Response({'success': True, 'message': 'Password is correct'}, status=status.HTTP_200_OK)
    else:
        return Response({'success': False, 'message': 'Password is incorrect'}, status=status.HTTP_401_UNAUTHORIZED)
class ExtraChecksMixin:
    # Check if the user creating or deleting a share is the owner of the file
    def check_file_ownership(self, request, file_id):
        try:
            file_object = Objects.objects.get(id=file_id)
            file_owner = file_object.owner
        except Exception:
            print(Exception)
            return False
        current_user = request.user
        if current_user == file_owner:
            return True
        return False
    def check_folder_ownership(self, request, folder_id):
        try:
            folder_object = Folder.objects.get(id=folder_id)
            folder_owner = folder_object.owner.id
        except Exception:
            return False
        current_user = request.user.id
        
        if current_user == folder_owner:
            return True
        return False

@api_view(['GET'])
@permission_classes([OthersPerm])
@csrf_exempt
@authentication_classes([FirebaseAuthBackend])
def list_files(request, *args, **kwargs):
    file_type = request.GET.get("type")
    user = request.user
    dept_choice = user.dept
    print(dept_choice,file_type)
    try:
        n = int(request.GET.get("recs", "0"))
    except ValueError:
        return JsonResponse({"error": "invalid parameter"}, status=400)
    except Exception as error:
        return JsonResponse({"error": str(error)}, status=400)

    if file_type == "owned":
        return get_files_owned_by_user(request, user)
    elif file_type == "received":
        return get_files_shared_to_user(request, user)
    elif file_type == "shared":
        return get_files_shared_by_user(request, user)
    elif file_type == "pinned":
        return get_files_pinned_by_user(request, user)
    else:
        return get_all_files(request, dept_choice, n)

def get_all_files(request, dept_choice, n, *args, **kwargs):
    user = request.user
    org_id = user.org
    
    files_ref = db.collection('files').document('organisations').collection(org_id)
    
    if user.role_priv == 'org_admin':
        files_ref = files_ref
    elif dept_choice:
        dept_ref = db.collection('departments').document(dept_choice).get()
        if not dept_ref.exists:
            return JsonResponse({"error": "invalid request"}, status=400)
        dept_id = dept_ref.id
        files_ref = files_ref.where('department_ids', 'array_contains', dept_id)
    
    files = files_ref.stream()
    file_list = [{"id": file.id, **file.to_dict()} for file in files]

    return JsonResponse(file_list[:n] if n > 0 else file_list, safe=False)

def get_files_owned_by_user(request, user):
    user_id = user.id
    org_id = user.org
    files_ref = db.collection('files').document('organisations').collection(org_id).where('owner_id', '==', user_id)
    files = files_ref.stream()
    file_list = [{"id": file.id, **file.to_dict()} for file in files]

    return JsonResponse(file_list, safe=False)

def get_files_shared_by_user(request, user):
    user_id = user.id
    shared_ref = db.collection('shared_files','organisations', user.org).where('owner_id', '==', user_id)
    shared_files = shared_ref.stream()
    file_ids = [file.to_dict().get('file_id') for file in shared_files]
    
    files = []
    for file_id in file_ids:
        file = db.collection('files','organisations', user.org).document(file_id).get()
        is_valid = check_if_share_is_valid(file_id, user)
        if file.exists and is_valid:
            file_data = file.to_dict()
            file_data['id'] = file_id
            files.append(file_data)

    return JsonResponse(files, safe=False)

def get_files_shared_to_user(request, user):
    user_id = user.id
    shared_ref = db.collection('shared_files', 'organisations', user.org).where('shared_with', '==', user_id)
    shared_files = shared_ref.stream()
    file_ids = [file.to_dict().get('file_id') for file in shared_files]

    files = []
    for file_id in file_ids:
        file = db.collection('files','organisations', user.org).document(file_id).get()
        is_valid = check_if_share_is_valid(file_id, user)
        print('is share valid',is_valid)
        if file.exists and is_valid:
            file_data = file.to_dict()
            file_data['id'] = file_id
            files.append(file_data)

    return JsonResponse(files, safe=False)

def get_files_pinned_by_user(request, user):
    user = request.user
    org_id = user.org

    files_ref = db.collection('files').document('organisations').collection(org_id).where('is_pinned', '==', True)
    files = files_ref.stream()
    file_list = [{"id": file.id, **file.to_dict()} for file in files]

    return JsonResponse(file_list, safe=False)



def generate_unique_id():
    timestamp = int(time.time() * 1000)  
    random_number = random.randint(100000, 999999)
    unique_id = f"{timestamp}{random_number}"

    return unique_id



@api_view(['POST'])
@permission_classes([OthersPerm])
@csrf_exempt
@authentication_classes([FirebaseAuthBackend])
def add_departments_to_file(request, file_id, *args, **kwargs):
    org_id = request.user.org
    file_ref = db.collection('files', 'organisations', org_id).document(file_id)
    print(file_ref, file_id)
    file_doc = file_ref.get()
    department_ids = request.data.get('department_ids', [])
    metadata = request.data.get('metadata', {})
    new = request.data.get('new', False)
    is_locked = request.data.get('isLocked', False)
    has_password = request.data.get('hasPassword', False)
    password = request.data.get('password', None)
    is_pinned = request.data.get('isPinned', False)

    # Check if departments exist
    for department_id in department_ids:
        department_ref = db.collection('departments').document(department_id)
        department_doc = department_ref.get()
        if not department_doc.exists:
            return Response({'detail': f'Department {department_id} not found'}, status=status.HTTP_404_NOT_FOUND)

    if not file_doc.exists:
        # Check if the request contains the 'new' property to create a new file
        if new:
            # Assuming the request contains necessary file details like name, etc.
            file_name = request.data.get('name', '')
            download_url = request.data.get('downloadURL', '')
            versionId=generate_unique_id()
            new_file_data = {
                'name': file_name,
                'department_ids': department_ids,
                'download_url': download_url,
                'owner_id': request.user.id,
                'metadata': metadata,
                'created_at': firestore.SERVER_TIMESTAMP,
                'updated_at': firestore.SERVER_TIMESTAMP,
                'profile_pic': request.user.profilePictureUrl,
                'is_locked': is_locked,
                'has_password': has_password,
                'password': password,
                'is_pinned': is_pinned,
                'versionId':versionId,
            }
            # Create a new file document
            file_ref.set(new_file_data)
            
            # Retrieve the newly created file's details
            file = file_ref.get()
            return Response({'detail': 'New file created successfully', 'file': {"id": file.id, **file.to_dict()}}, status=status.HTTP_201_CREATED)
        
        else:
            return Response({'detail': 'File not found'}, status=status.HTTP_404_NOT_FOUND)

    if department_ids:
        # Get current departments associated with the file
        current_department_ids = set(file_doc.to_dict().get('department_ids', []))

        # Check if departments are already associated and add only unique departments
        unique_department_ids = set(department_ids) - current_department_ids

        # Update the file with new department IDs
        is_move = request.data.get("move");
        if is_move:
            new_department_ids = department_ids
        else:
            new_department_ids = current_department_ids | unique_department_ids
        file_ref.update({
            'department_ids': list(new_department_ids),
            'is_locked': is_locked,
            'has_password': has_password,
            'password': password,
            'is_pinned': is_pinned,
            'folder_id': None
        })

        return Response({'detail': 'Departments added successfully'}, status=status.HTTP_200_OK)

    return Response({"errors": ["DepartmentId not provided"]}, status=status.HTTP_400_BAD_REQUEST)

# Recycle bin operations

# @api_view(['POST'])
# @authentication_classes([FirebaseAuthBackend])
# @permission_classes([OthersPerm])
# @csrf_exempt
# def recycle_file(request, file_id, *args, **kwargs):
#     try:
#         org_id = request.user.org
#         print(f"Organization ID: {org_id}")
#         print(f"File ID: {file_id}")
        
#         file_ref = db.collection('recycleBin', 'organisations', org_id).document(file_id)
#         print(f"File reference path: {file_ref.path}")
        
#         file_doc = file_ref.get()
#         if file_doc.exists:
#             print("File already in recycle bin")
#             return Response({'detail': 'File already in recycle bin'}, status=status.HTTP_400_BAD_REQUEST)
        
#         owner_id = request.data.get('owner')
#         print(f"Owner ID from request: {owner_id}")
#         if owner_id != request.user.id:
#             return Response({'detail': 'You are not the owner of the file'}, status=status.HTTP_403_FORBIDDEN)

#         recycle_data = {
#             'fileId': file_id,
#             'fileName': request.data.get('fileName'),
#             'owner': owner_id,
#             'deleted': 1,
#             'timestamp': firestore.SERVER_TIMESTAMP,
#         }
#         print(f"Recycle Data: {recycle_data}")
        
#         # Save the data to Firestore in the "recycleBin" collection
#         file_ref.set(recycle_data)

#         return Response({'detail': 'File moved to Recycle Bin'}, status=status.HTTP_200_OK)
    
#     except Exception as e:
#         print(f"Error occurred: {e}")  # Detailed error logging
#         return Response({'detail': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

@api_view(['POST'])
@authentication_classes([FirebaseAuthBackend])
@permission_classes([OthersPerm])
@csrf_exempt
def recycle_file(request, file_id, *args, **kwargs):
    try:
        org_id = request.user.org
        file_ref = db.collection('recycleBin', 'organisations', org_id).document(file_id)
        
        file_doc = file_ref.get()
        if file_doc.exists:
            return Response({'detail': 'File already in recycle bin'}, status=status.HTTP_400_BAD_REQUEST)
        
        owner_id = request.data.get('owner')
        if owner_id != request.user.id and request.user.role_priv != 'org_admin':
            
            return Response({'detail': 'You are not the owner of the file'}, status=status.HTTP_403_FORBIDDEN)
       
        recycle_data = {
            'fileId': file_id,
            'fileName': request.data.get('fileName'),
            'owner': owner_id,
            'deleted': 1,
            'timestamp': firestore.SERVER_TIMESTAMP,
            'size': request.data.get('size'),
            'mimeType': request.data.get('mimeType'),
            'profilePic': request.data.get('profilePic'),
            'currVersion': request.data.get('currVersion'),
            'versions' : request.data.get('versions')
        }

        file_ref.set(recycle_data)  # Save to independent collection

        return Response({'detail': 'File moved to Recycle Bin'}, status=status.HTTP_200_OK)
    
    except Exception as e:
        return Response({'detail': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['GET'])
@authentication_classes([FirebaseAuthBackend])
@permission_classes([OthersPerm])
def get_recycle_bin_files(request):
    try:
        org_id = request.user.org
        files_ref = db.collection('recycleBin', 'organisations', org_id).stream() # Adjusted to the independent collection
        # files_ref = recycle_bin_ref.where('deleted', '==', 1).stream()
        
        files = []
        for file_doc in files_ref:
            file_data = file_doc.to_dict()
            file_data['id'] = file_doc.id
            files.append(file_data)

        print("Recycle Bin Files:", files)
        
        return Response(files, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

# #GET ALL
# @api_view(['GET'])
# @authentication_classes([FirebaseAuthBackend])
# @permission_classes([OthersPerm])
# def get_all_files(request):
#     try:
#         files_ref = db.collection('recycleBin').stream() # Adjusted to the independent collection
        
#         files = []
#         for file_doc in files_ref:
#             file_data = file_doc.to_dict()
#             file_data['id'] = file_doc.id
#             files.append(file_data)

#         print("Recycle Bin Files:", files)
        
#         return Response(files, status=status.HTTP_200_OK)

#     except Exception as e:
#         return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

@api_view(['DELETE'])
@authentication_classes([FirebaseAuthBackend])
@permission_classes([OthersPerm])
def restore_file(request, file_id):
    try:
        org_id = request.user.org
        # Reference to the recycleBin collection
        recycle_bin_ref = db.collection('recycleBin', 'organisations', org_id)
        
        # Get the document with the specified file_id
        file_doc = recycle_bin_ref.document(file_id)
        
        # Check if the file exists in recycleBin
        if file_doc.get().exists:
            # Delete the file from the recycleBin collection
            file_doc.delete()
            return JsonResponse({'message': 'File restored and deleted from recycleBin successfully.'}, status=200)
        else:
            return JsonResponse({'error': 'File not found in recycleBin.'}, status=404)
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=500)


        

@api_view(['DELETE'])
@permission_classes([OthersPerm])
@authentication_classes([FirebaseAuthBackend])
def delete_file(request, file_id):
    org_id = request.user.org
    try:
        file_ref = db.collection('files','organisations',org_id).document(file_id)
        file_doc = file_ref.get()
        if not file_doc.exists:
            return Response({'detail': 'File not found'}, status=status.HTTP_404_NOT_FOUND)
        
        file_ref.delete()
        client = get_opensearch_connection()
        if client.exists(index = org_id.lower(), id = file_id):
            response = client.delete(
                index = org_id.lower(),
                id = file_id
            )
        return Response({'detail': 'File deleted successfully'}, status=status.HTTP_200_OK)
    except Exception as e:
        return Response({'detail': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    
@api_view(['PATCH'])
@permission_classes([OthersPerm])
@authentication_classes([FirebaseAuthBackend])
def change_file_lock(request, file_id):
    org_id = request.user.org
    
    
    try:
        file_ref = db.collection('files', 'organisations', org_id).document(file_id)
        file_doc = file_ref.get()
        file_data = file_doc.to_dict()
        print("\n\n\nfiledata",file_data, org_id)
        
        if not file_doc.exists:
            return Response({'detail': 'File not found'}, status=status.HTTP_404_NOT_FOUND)
        
        lock_status = request.data.get('is_locked', None)
        
        if lock_status is None:
            return Response({'detail': 'Lock status not provided'}, status=status.HTTP_400_BAD_REQUEST)
        
        file_ref.update({'is_locked': lock_status, 'updated_at': firestore.SERVER_TIMESTAMP})
        
        return Response({'detail': 'File lock status updated successfully'}, status=status.HTTP_200_OK)
    
    except Exception as e:
        return Response({'detail': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['PATCH'])
@permission_classes([OthersPerm])
@authentication_classes([FirebaseAuthBackend])
def change_pin_status(request, file_id):
    org_id = request.user.org
    
    try:
        file_ref = db.collection('files', 'organisations', org_id).document(file_id)
        file_doc = file_ref.get()
        
        
        if not file_doc.exists:
            return Response({'detail': 'File not found'}, status=status.HTTP_404_NOT_FOUND)
        
        pin_status = request.data.get('is_pinned', None)
        
        if pin_status is None:
            return Response({'detail': 'Pin status not provided'}, status=status.HTTP_400_BAD_REQUEST)
        
        file_ref.update({'is_pinned': pin_status, 'updated_at': firestore.SERVER_TIMESTAMP})
        
        return Response({'detail': 'File pin status updated successfully'}, status=status.HTTP_200_OK)
    
    except Exception as e:
        return Response({'detail': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    
class FolderViewSet(GenericViewSet, mixins.ListModelMixin, mixins.CreateModelMixin, mixins.DestroyModelMixin):
    authentication_classes = [FirebaseAuthBackend]
    permission_classes = [OthersPerm]
    serializer_class = FolderSerializer

    def list(self, request):
        user_org = request.user.org
        user_id = request.user.id
        folders_ref = db.collection('folders').where('org', '==', user_org).where('owner', '==', user_id)
        folders = [{**doc.to_dict(), 'id': doc.id} for doc in folders_ref.stream()]
        serializer = self.get_serializer(folders, many=True)
        return Response(serializer.data)

    def create(self, request):
        user = request.user
        owner_org_id = user.org
        owner_dept = user.dept
        request.data['org'] = owner_org_id
        request.data['dept'] = owner_dept 
        request.data['owner'] = user.id

        # Saving data to Firestore
        folders_ref = db.collection('folders')
        new_folder_ref = folders_ref.add({"dept": owner_dept, "org": owner_org_id, "owner": user.id, "name": request.data['name'], "metadata": request.data['metadata']})
        new_folder = new_folder_ref[1].get()
        
        # Adding the document ID to the response
        folder_data = {**new_folder.to_dict(), 'id': new_folder.id}
        
        if new_folder.exists:
            return Response(folder_data, status=status.HTTP_201_CREATED)
        else:
            return Response({"error": "Invalid request"}, status=status.HTTP_400_BAD_REQUEST)


    def destroy(self, request, pk=None):
        bucket = storage.bucket()
        batch_size = 500
        user = request.user.id
        user_org = request.user.org
        folder_ref = db.collection('folders').document(pk)
        folder = folder_ref.get()
        if not folder.exists or folder.to_dict().get('owner') != user:
            return Response({"error": "Folder does not exist"}, status=status.HTTP_404_NOT_FOUND)
        
        
        file_ref = db.collection('files','organisations',user_org)
        query = file_ref.where('folder_id', '==', pk).limit(batch_size)
        while True:
            docs = query.stream()
            batch = db.batch()
            count = 0
            for doc in docs:
                file_data = doc.to_dict()
                # delete the file from the bucket
                file_storage_ref = bucket.blob(f'files/{user_org}/{doc.id}')
                file_storage_ref.delete()
                batch.delete(doc.reference)
                count += 1

            if count == 0:
                break  # No more documents to delete

            batch.commit()  # Commit the batch after 500 deletions (or less)
        
        folder_ref.delete()
        return Response({'msg': "Folder deleted"}, status=status.HTTP_204_NO_CONTENT)

    def partial_update(self, request, pk=None):
        user = request.user
        folder_ref = db.collection('folders').document(pk)
        folder = folder_ref.get()
        if not folder.exists or folder.to_dict().get('owner') != user.id:
            return Response({"error": "Folder does not exist"}, status=status.HTTP_404_NOT_FOUND)
        
        request.data['org'] = user.org
        request.data['owner'] = user.id
        folder_ref.update(request.data)
        updated_folder = folder_ref.get().to_dict()
        serializer = self.get_serializer(data=updated_folder)
        if serializer.is_valid(raise_exception=True):
            return Response(serializer.data)
        else:
            return Response({"error": "Invalid data"}, status=status.HTTP_400_BAD_REQUEST)

@api_view(['POST'])
@authentication_classes([FirebaseAuthBackend])
@permission_classes([OthersPerm])
@csrf_exempt
def add_file_to_folder(request, folder_id):
    user = request.user
    print("PRINTING FILE: ", request.data)
    try:
        file_id = request.data['file_id']
    except KeyError:
        return Response({"file_id": "field required"}, status=status.HTTP_400_BAD_REQUEST)

    folder_ref = db.collection('folders').document(folder_id)
    file_ref = db.collection('files','organisations',user.org).document(file_id)

    folder_doc = folder_ref.get()
    file_doc = file_ref.get()

    if not folder_doc.exists:
        return Response({"error": "Invalid folder"}, status=status.HTTP_400_BAD_REQUEST)

    if not file_doc.exists:
        return Response({"error": "Invalid file"}, status=status.HTTP_400_BAD_REQUEST)

    try:
        file_ref.update({'folder_id': folder_id})
        
        return Response("File added successfully", status=status.HTTP_200_OK)
    except Exception as e:
        return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)


@api_view(['POST'])
@authentication_classes([FirebaseAuthBackend])
@permission_classes([IsAuthenticated])
@csrf_exempt
def upload_folder(request):
    try:
        user = request.user
        owner_org_id = user.org
        owner_dept = user.dept
        folderName = request.data.get('folderName')
        files = request.data.get('files')
        org_id = request.user.org
        department_id = request.data.get('department_id', "")
        # is_locked = request.data.get('isLocked', False)
        # has_password = request.data.get('hasPassword', False)
        # password = request.data.get('password', None)
        # is_pinned = request.data.get('isPinned', False)

        # Check if departments exist
        department_ref = db.collection('departments').document(department_id)
        department_doc = department_ref.get()
        if not department_doc.exists:
            return Response({'detail': f'Department {department_id} not found'}, status=status.HTTP_404_NOT_FOUND)

        # Saving data to Firestore
        folders_ref = db.collection('folders')
        new_folder_ref = folders_ref.add({"dept": owner_dept, "org": owner_org_id, "owner": user.id, "name": folderName, "metadata": request.data['metadata']}, )
        
        folder_id = new_folder_ref[1].id  
        
        for file in files:
            file_id = file['id']
            is_locked = file.get('is_locked', False)
            has_password = file.get('has_password', False)
            password = file.get('password', None)
            is_pinned = file.get('is_pinned', False)
            
            file_ref = db.collection('files', 'organisations', owner_org_id).document(file_id)

            file_ref.set({
                'name': file['name'],
                'department_ids':file['department_ids'],
                'download_url':file['download_url'],
                'owner_id':request.user.id,
                'metadata':file['metadata'],
                'created_at':firestore.SERVER_TIMESTAMP,
                'updated_at':firestore.SERVER_TIMESTAMP,
                'profile_pic':file['profile_pic'],
                'is_locked':is_locked,
                'has_password':has_password,
                'password':password,
                'is_pinned':is_pinned,
                'folder_id':folder_id,
                'versionId':generate_unique_id()
            })
        
        new_folder = new_folder_ref[1].get()
        
        folder_data = {**new_folder.to_dict(), 'id': new_folder.id}
        return Response({"message": "Folder created successfully", "folder": folder_data}, status=status.HTTP_201_CREATED)
    except Exception as e:
        print(e)
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)



@api_view(['GET'])
@authentication_classes([FirebaseAuthBackend])
@permission_classes([OthersPerm])
@csrf_exempt
def list_files_in_current_folder(request, folder_id):
    user = request.user
    org_id = user.org

    folder_ref = db.collection('folders').document(folder_id)
    folder_doc = folder_ref.get()

    if not folder_doc.exists:
        return Response({"error": "You do not own this folder"}, status=status.HTTP_401_UNAUTHORIZED)

    try:
        files_ref = db.collection('files', 'organisations', org_id)
        
        # get all files wchich has folderId equals to foldr_id in files collection 
        files = files_ref.where('folder_id', '==', folder_id).stream()
        file_list = [{"id": file.id, **file.to_dict()} for file in files]

        return Response(file_list, status=status.HTTP_200_OK)
    except Exception as e:
        print(e)
        return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

def check_file_ownership(request, file_id):
    # Replace this with your logic to check if the user owns the file
    user = request.user
  
    file_ref = db.collection('files','organisations',user.org).document(file_id).get()
    
    if file_ref.exists and file_ref.to_dict().get('owner_id') == user.id or user.role_priv == 'org_admin' and file_ref.exists:
        return True
    return False

@api_view(['DELETE'])
@authentication_classes([FirebaseAuthBackend])
@permission_classes([OthersPerm])
@csrf_exempt
def destroy(request, file_id):
    if check_file_ownership(request, file_id):
        try:
            db.collection('shared_files').document(file_id).delete()
            return Response({"message": "File share deleted successfully"}, status=status.HTTP_200_OK)
        except Exception as e:
            return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    else:
        return Response({"error": "You cannot delete this share"}, status=status.HTTP_403_FORBIDDEN)


@api_view(['GET'])
@authentication_classes([FirebaseAuthBackend])
@permission_classes([OthersPerm])
@csrf_exempt
def get_due_dates(request):
    user = request.user
    org_id = user.org
    
    due_dates = db.collection('shared_files','organisations', org_id).where('owner_id', '==', user.id).get()
    
    due_dates_list = []

    for due_date in due_dates:
        # Include id
        due_dates_list.append(
            {
                "id": due_date.id,
                **due_date.to_dict()
            }
        )
        
    return Response(due_dates_list, status=status.HTTP_200_OK)


@api_view(['POST'])
@authentication_classes([FirebaseAuthBackend])
@permission_classes([OthersPerm])
@csrf_exempt
def share_file(request):
    file_ids = request.data.get("file", [])
    shared_with = request.data.get("shared_with", [])
    # TODO implement created at field and cron job to delete expired shares
    expiration_time = request.data.get("expiration_time", 3600)
    expires_on = request.data.get("expiresOn", None)
    security_details = request.data.get("security_details", {})
    user = request.user
    shared_files = []
    
    if not isinstance(file_ids, list):
        return Response({"error": "file should be a list"}, status=status.HTTP_400_BAD_REQUEST)
    
    if len(shared_with) == 0:
        return Response({"error": "This field 'shared_with' required"}, status=status.HTTP_400_BAD_REQUEST)
    
    for file_id in file_ids:
        is_owner = check_file_ownership(request, file_id)
       
        if is_owner:
            for user_id in shared_with:
                is_valid = check_if_share_is_valid(file_id, user)
                if db.collection('shared_files','organisations', user.org).where('file_id', '==', file_id).where('shared_with', '==', user_id).get() and is_valid:
                    return Response({"error": f"File already shared with {user_id}"}, status=status.HTTP_406_NOT_ACCEPTABLE)
                db.collection('shared_files', 'organisations', user.org).add({
                    'file_id': file_id,
                    'shared_with': user_id,
                    'owner_id': user.id,
                    'expiration_time': expiration_time,
                    'security_details': security_details,
                    'created_at': firestore.SERVER_TIMESTAMP,
                    'name': db.collection('files','organisations', user.org).document(file_id).get().to_dict().get('name'),
                    'last_updated': firestore.SERVER_TIMESTAMP,
                    'expires_on': expires_on
                })
                shared_files.append(file_id)
        else:
            return Response({"error": "You cannot share this file"}, status=status.HTTP_403_FORBIDDEN)
    
    response_data = {
        "message": "Shares created successfully!",
        "shared_files": shared_files,
    }
    return Response(response_data, status=status.HTTP_201_CREATED)

@api_view(['POST'])
@authentication_classes([FirebaseAuthBackend])
@permission_classes([OthersPerm])
@csrf_exempt
def share_file_via_email(request):
    data = json.loads(request.body)
    to_email = data.get('to')
    file_id = data.get('fileId')
    user_org = request.user.org
    from_email = request.user.email
    message = data.get('message', '')
    print(to_email, file_id, user_org)
    
    # Fetch download URL from Firestore (or Firestore)
    try:
        file_ref = db.collection('files', 'organisations', user_org).document(file_id).get().to_dict()
        file_url = file_ref.get('download_url')
        user_file_name = file_ref.get('name')
        print(file_url)
    except Exception as e:
        return JsonResponse({'status': 'error', 'message': str(e)}, status=500)
    
    # Download file data
    response = requests.get(file_url)
    if response.status_code != 200:
        return JsonResponse({'status': 'error', 'message': 'Failed to download file'}, status=500)

    file_data = response.content

    html_content = f"""
            <html>
            <head>
                <link rel="preconnect" href="https://fonts.googleapis.com">
                <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
                <link href="https://fonts.googleapis.com/css2?family=Nunito+Sans:ital,opsz,wght@0,6..12,200..1000;1,6..12,200..1000&display=swap" rel="stylesheet">
                <style>
                    body {{
                        font-family: 'Nunito Sans', sans-serif;
                    }}  
                </style>
            </head>
            <body style="font-family: 'Nunito Sans', sans-serif; background-color: #f4f4f4; padding: 20px;">
                <div style="max-width: 600px; margin: 0 auto; background-color: #fff; padding: 20px; border-radius: 8px; box-shadow: 0 0 10px rgba(0,0,0,0.1);">
                    <h2 style="color: #9487DD;">File Sharing</h2>
                    <p>Hi,</p>
                    <p>You've received a file from {from_email} through TwoKey.<br> Please download it using the link below or check the attachments:</p>
                    <p><strong>Message:</strong> {message}</p>
                    <p><strong>File Name:</strong> {user_file_name}</p>
                    <a href="{file_url}"  style="display: inline-block; margin: 10px 0; padding: 10px 20px; background-color: #9487DD; color: #fff; text-decoration: none; border-radius: 4px;">Download File</a>
                    <p>Regards,<br>TwoKey Team</p>
                </div>
            </body>
            </html>
        """
    encoded_file = base64.b64encode(file_data).decode('utf-8')

    # Prepare email parameters for Resend
    params = {
        "from": f"Twokey Admin <admin@twokey.net>",
        "to": [to_email],
        "subject": "File Sharing",
        "html": html_content,  # Replace this with the appropriate HTML content
        "attachments": [{
            "content": encoded_file,
            "filename": user_file_name
        }]
    }
    
    # Send email using Resend
    try:
        email = resend.Emails.send(params)
        print(email)
        return JsonResponse({'status': 'success', 'message': 'Email sent successfully'}, status=200)
    except Exception as e:
        print(f"Exception when sending email: {e}")
        return JsonResponse({'status': 'error', 'message': str(e)}, status=500)


@api_view(['GET'])
@authentication_classes([FirebaseAuthBackend])
@permission_classes([OthersPerm])
@csrf_exempt
def get_file_info(request, file_id):
    user = request.user
    cache_key = f"file_info_{file_id}"
    cache_data = cache.get(cache_key)
    
    if cache_data:
        return Response(cache_data)
    
    # Query for shared_with
    # implement check for expiration time

    shared_with_files = db.collection('shared_files', 'organisations', user.org).where(
        'file_id', '==', file_id
    ).where(
        'shared_with', '==', user.id
    ).get()

    
    results = []
    for doc in shared_with_files:
        is_valid = check_if_share_is_valid(doc.id, user)
        if is_valid:
            result = doc.to_dict()
            result['id'] = doc.id
        results.append(result)

    # Query for owner_id
    owner_file_ref = db.collection('files','organisations', user.org).document(file_id).get()
    owner_files = []
    if owner_file_ref.exists and owner_file_ref.to_dict().get('owner_id') == user.id:
        owner_files.append(owner_file_ref.to_dict())

    # Combine results
    combined_files = results + owner_files

    if not combined_files:
        return Response({"error": "No shared file info found"}, status=status.HTTP_404_NOT_FOUND)

    shared_file = combined_files[0]
    cache.set(cache_key, shared_file, timeout=3600 * 24 * 2)
    return Response(shared_file, status=status.HTTP_200_OK)

@api_view(['DELETE'])
@authentication_classes([FirebaseAuthBackend])
@permission_classes([OthersPerm])
@csrf_exempt
def delete_share(request, file_id):
    return destroy(request, file_id)

@api_view(['PATCH'])
@authentication_classes([FirebaseAuthBackend])
@permission_classes([OthersPerm])
@csrf_exempt
def edit_access(request, file_id):
    if check_file_ownership(request, file_id):
        try:
            db.collection('shared_files').document(file_id).update(request.data)
            return Response({"message": "Access updated successfully"}, status=status.HTTP_200_OK)
        except Exception as e:
            return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    else:
        return Response({"error": "You cannot modify this share"}, status=status.HTTP_401_UNAUTHORIZED)

# Utility function to create a signed URL
def create_signed(file_name, expiration_minutes=60):
    bucket = storage.bucket()
    blob = bucket.blob(file_name)
    url = blob.generate_signed_url(expiration=datetime.timedelta(minutes=expiration_minutes), method="GET")
    return url

@api_view(['GET'])
@authentication_classes([FirebaseAuthBackend])
@permission_classes([OthersPerm])
@csrf_exempt
def retrieve_file_info(request, file_id):
    user_org = request.user.org
    try:
        shared_ref = db.collection('shared_files','organisations', user_org).document(file_id)
        shared_doc = shared_ref.get()

        if not shared_doc.exists:
            return Response({"error": "File not found"}, status=status.HTTP_404_NOT_FOUND)

        shared_data = shared_doc.to_dict()
        if 'geo_enabled' in shared_data:
            latitude = float(request.query_params.get("latitude", 0))
            longitude = float(request.query_params.get("longitude", 0))
            user_location = (latitude, longitude)
            required_location = (shared_data['geo_enabled']['latitude'], shared_data['geo_enabled']['longitude'])
            distance_in_kms = user_location.distance(required_location) * 100

            if distance_in_kms > 1:
                return Response({"error": "Location Not Allowed!"}, status=status.HTTP_401_UNAUTHORIZED)

        return Response(shared_data, status=status.HTTP_200_OK)
    except ValueError:
        return Response({"error": "Wrong parameter value"}, status=status.HTTP_400_BAD_REQUEST)
    except Exception as e:
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

def check_if_share_is_valid(file_id, user):
    now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    
    # Retrieve the document
    doc_list = db.collection('shared_files', 'organisations', user.org).where('file_id', '==', file_id).get()
    print(user.org, file_id)
    
    if not doc_list:
        return {"error": "File not found"}
    
    doc = doc_list[0]
    
    if not doc.exists:
        return {"error": "File not found"}
    
    data = doc.to_dict()
    created_at = data.get('created_at')
    expiry = data.get('expiration_time')
    
    if created_at and expiry:
        created_at_dt = created_at.astimezone(datetime.timezone.utc).replace(tzinfo=None)
        expiry_dt = created_at_dt + datetime.timedelta(seconds=expiry)
        
        print(f"Created at: {created_at_dt}, Expiry at: {expiry_dt}")
        print(now > expiry_dt)
        if now > expiry_dt:
            # Delete the document if it has expired
            doc.reference.delete()
            return False
        else:
            # File is still valid
            return True
    
    # If created_at or expiry is not found in the document
    return {"error": "Invalid file data"}
    

@api_view(['POST'])
@authentication_classes([FirebaseAuthBackend])
@permission_classes([OthersPerm])
@csrf_exempt
def get_shared_file_url(request, file_id):
    try:
        user = request.user
        user_role = user.role_priv
        user_org = user.org
        shared_doc = None  # Initialize shared_doc to avoid reference before assignment
        version = request.data.get("version", None)

        if not check_file_ownership(request, file_id):
            if user_role == "org_admin" or user_role == "super_admin":
                file_ref = db.collection('files').document(f'organisations/{user_org}/{file_id}')
                file_doc = file_ref.get()
                if not file_doc.exists:
                    return Response({"error": "File not found"}, status=status.HTTP_404_NOT_FOUND)
                
                file_data = file_doc.to_dict()
                versionId = file_data.get('versionId')
                
                file_name = f'files/{user_org}/'
                if version:
                    file_name = file_name + version
                else:
                    file_name = file_name + file_id
                signed_url = create_signed(file_name)
                
                response_data = {"id": file_doc.id, "signed_url": signed_url, "versionId": versionId}
            else:
                is_valid = check_if_share_is_valid(file_id, user)
               
                if not is_valid:
                    return Response(is_valid, status=status.HTTP_404_NOT_FOUND)
                
                shared_list = db.collection('shared_files','organisations',user.org).where('file_id', '==', file_id).where('shared_with', '==', user.id).get()
                shared_doc_snapshot = shared_list[0]
                shared_doc = shared_doc_snapshot.to_dict()
                print(shared_doc)
                if not shared_doc:
                    return Response({"error": "Shared file not found"}, status=status.HTTP_404_NOT_FOUND)
                file_data = db.collection('files','organisations',user.org).document(file_id).get().to_dict()
                
                # check if file data contains versionId otherwise generate new versionId
                versionId = file_data.get('versionId')
                if not versionId:
                    versionId = generate_unique_id()
                    db.collection('files','organisations',user.org).document(file_id).update({'versionId': versionId})

                file_name = f'files/{user_org}/{shared_doc["file_id"]}'
                signed_url = create_signed(file_name)
               
                response_data = {"id": shared_doc['file_id'], "signed_url": signed_url, "versionId": versionId, "security_details": shared_doc['security_details'], "owner_id": shared_doc['owner_id']}

            # Log access event
            log_data = {
                "user": user.id,
                "username": user.username,
                "user_email": user.email,
                "profile_pic": user.profilePictureUrl,
                "file": file_id,
                "file_name": (shared_doc.get('name') if shared_doc else file_doc.to_dict().get('name')),
                "event": "file_access",
                "org": user_org,
                "timestamp": firestore.SERVER_TIMESTAMP,
            }
            log_data=db.collection(f'access_logs/organisations/{user_org}').add(log_data)
            return Response(response_data, status=status.HTTP_200_OK)
        else:
            file_ref = db.collection('files').document(f'organisations/{user_org}/{file_id}')
            file_doc = file_ref.get()
            if not file_doc.exists:
                return Response({"error": "File not found"}, status=status.HTTP_404_NOT_FOUND)
            
            file_data = file_doc.to_dict()  # Convert the document to a dictionary
            # drive_file_id = file_data.get('drive_file_id')

            # if drive_file_id:
            #     file_data, file_name, mime_type = fetch_drive_file(file_id=drive_file_id)
            #     public_url = upload_to_firebase_storage(file_data, file_id, mime_type, user_org)
            #     print(public_url, mime_type, file_name)
            #     if public_url:
            #         file_ref.update({"download_url": public_url})
            versionId = file_data.get('versionId')
            file_name = f'files/{user_org}/'
            if version:
                file_name = file_name + version
            else:
                file_name = file_name + file_id
            print(file_name)
            signed_url = create_signed(file_name)
            return Response({"id": file_doc.id, "signed_url": signed_url, "versionId": versionId})
           
    except Exception as e:
        print(e)
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

@api_view(['POST'])
@authentication_classes([FirebaseAuthBackend])
@permission_classes([OthersPerm])
@csrf_exempt
def retrieve_file_from_google(request):
    user_org = request.user.org
    user_id = request.user.id
    file_id = request.data.get('fileId')
    try:
        file_data = db.collection('files').document(f'organisations/{user_org}/{file_id}').get().to_dict()
        file_ref = db.collection('files').document(f'organisations/{user_org}/{file_id}')
        drive_file_id = file_data.get('drive_file_id')

        if drive_file_id:
            if user_id != file_data.get('owner_id'):
                return Response({"error": "You do not have permission to change this file"}, status=status.HTTP_403_FORBIDDEN)
            file_data, file_name, mime_type = fetch_drive_file(file_id=drive_file_id)
            public_url = upload_to_firebase_storage(file_data, file_id, mime_type, user_org)
            print(public_url, mime_type, file_name)
            if public_url:
                file_ref.update({"download_url": public_url})
                return Response({"download_url": public_url}, status=status.HTTP_200_OK)
            else:
                return Response({"error": "Failed to upload file to Firebase Storage"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        else:
            return Response({"error": "Drive file ID not found"}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

SCOPES = ['https://www.googleapis.com/auth/drive.readonly']
SERVICE_ACCOUNT_FILE = os.environ.get("FIREBASE_CREDENTIALS")

def fetch_drive_file(file_id):
    creds = service_account.Credentials.from_service_account_file(
        SERVICE_ACCOUNT_FILE, scopes=SCOPES)
    service = build('drive', 'v3', credentials=creds)

    # Fetch the file metadata to get the MIME type
    file_metadata = service.files().get(fileId=file_id).execute()
    mime_type = file_metadata.get('mimeType')

    # Fetch the file content
    request = service.files().get_media(fileId=file_id)
    response = request.execute()

    return response, file_metadata.get('name'), mime_type

def upload_to_firebase_storage(file_data, file_id, mime_type, user_org):
    try:
        bucket = storage.bucket()
        blob = bucket.blob(f'files/{user_org}/{file_id}')
        blob.cache_control = "no-cache"
        blob.upload_from_string(file_data, content_type=mime_type)
        blob.make_public()
        return blob.public_url
    except Exception as e:
        print(e)
        return None

@api_view(['POST'])
@authentication_classes([FirebaseAuthBackend])
@permission_classes([OthersPerm])
@csrf_exempt
def event_log_handler(request, *args, **kwargs):
    user = request.user
    file_id = kwargs.get("file")
    allowed_events = ["screenshot", "download"]

    event = request.GET.get("event", "screenshot")
    if event not in allowed_events:
        return Response({"error": "invalid parameter"}, status=status.HTTP_400_BAD_REQUEST)

    return create_log(request, user, event, *args, **kwargs)

def create_log(request, user, event, *args, **kwargs):
    try:
        file_id = kwargs.get("file")
        file_ref = db.collection('files', 'organisations', user.org).document(file_id).get()

        if not file_ref.exists:
            return Response({"error": "file does not exist"}, status=status.HTTP_400_BAD_REQUEST)

        if user.role_priv != "org_admin":
            if file_ref.to_dict().get('owner_id') != user.id:
                shared_ref = db.collection('shared_files', 'organisations', user.org).where('shared_with', '==', user.id).where('file_id', '==', file_id).stream()
                shared = list(shared_ref)
                if not shared:
                    return Response({"error": "invalid share"}, status=status.HTTP_400_BAD_REQUEST)


        access_log_data = {
            "user": user.id,
            "username": user.username,
            "user_email": user.email,
            "profile_pic": user.profilePictureUrl,
            "file": file_id,
            "file_name": file_ref.to_dict()['name'],
            "event": event,
            "org": user.org,
            "timestamp": firestore.SERVER_TIMESTAMP
        }

        db.collection(f'access_logs/organisations/{user.org}').add(access_log_data)

        return Response({"message": "event logged successfully"}, status=status.HTTP_201_CREATED)
    except Exception as error:
        return Response({"error": str(error)}, status=status.HTTP_400_BAD_REQUEST)

@api_view(['GET'])
@authentication_classes([FirebaseAuthBackend])
@permission_classes([OthersPerm])
@csrf_exempt
def get_logs(request, *args, **kwargs):
    user = request.user
    event = kwargs.get("event")
    file = kwargs.get("file")

    try:
        n = int(request.GET.get("recs", "0"))
        all_logs = int(request.GET.get("global", "1"))
    except ValueError:
        return Response({"error": "invalid parameter"}, status=status.HTTP_400_BAD_REQUEST)

    all_events = ["access", "download", "screen"]

    if event in all_events:
        event_filter = event_selector(event)
        if file:
            return handle_event_by_file(request, user, event_filter, file, n)
        else:
            return handle_event_all(request, user, event_filter, n)
    elif event == "dues":
        return handle_due_event_all(user, n)
    else:
        if file:
            return handle_all_by_file(request, user, file, n)
        else:
            return handle_all(request, user, n, all_logs)

def event_selector(event_name):
    event_filter = {"include": {"event": []}, "exclude": {"event": []}}
    if event_name == "access":
        event_filter["include"]["event"].append("file_access")
    elif event_name == "download":
        event_filter["include"]["event"].append("download")
    elif event_name == "screen":
        event_filter["include"]["event"].append("screenshot")
    return event_filter

def handle_event_by_file(request, user, event_filter, file, n):
    try:
        cache_key = f"log_{event_filter}_{file}"
        cached_data = cache.get(cache_key)
        if cached_data:
            return Response(cached_data)

        logs_ref = db.collection('access_logs', 'organisations', user.org).where('file', '==', file).where('org', '==', user.org).where('event', 'in', event_filter["include"]["event"]).order_by('timestamp', direction=firestore.Query.DESCENDING).limit(n)
        logs = [log.to_dict() for log in logs_ref.stream()]

        cache.set(cache_key, logs, timeout=3600*24)
        return Response(logs)
    except Exception as error:
        return Response({"error": str(error)}, status=status.HTTP_400_BAD_REQUEST)

def handle_event_all(request, user, event_filter, n):
    try:
        logs_ref = db.collection('access_logs', 'organisations', user.org).where('org', '==', user.org).where('event', 'in', event_filter["include"]["event"]).order_by('timestamp', direction=firestore.Query.DESCENDING).limit(n)
        logs = [log.to_dict() for log in logs_ref.stream()]
        return Response(logs)
    except Exception as error:
        return Response({"error": str(error)}, status=status.HTTP_400_BAD_REQUEST)

def handle_due_event_all(user, n):
    try:
        files_ref = db.collection('shared_files').where('file_owner_org', '==', user.org).where('state', '==', 'due').order_by('last_modified_at', direction=firestore.Query.DESCENDING).limit(n)
        files = [file.to_dict() for file in files_ref.stream()]
        return Response(files)
    except Exception as error:
        return Response({"error": str(error)}, status=status.HTTP_400_BAD_REQUEST)

def handle_all_by_file(request, user, file, n):
    try:
        cache_key = f"log_all_{file}"
        cached_data = cache.get(cache_key)
        if cached_data:
            return Response(cached_data)

        logs_ref = db.collection('access_logs', 'organisations', user.org).where('file', '==', file).order_by('timestamp', direction=firestore.Query.DESCENDING).limit(n)
        logs = [log.to_dict() for log in logs_ref.stream()]

        cache.set(cache_key, logs, timeout=3600*24)
        return Response(logs)
    except Exception as error:
        return Response({"error": str(error)}, status=status.HTTP_400_BAD_REQUEST)

def handle_all(request, user, n, all_logs):
    try:
        if all_logs == 0:
            logs_ref = db.collection('access_logs','organisations', user.org).where('user', '==', user.uid).order_by('timestamp', direction=firestore.Query.DESCENDING).limit(n)
        else:
            logs_ref = db.collection('access_logs', 'organisations', user.org).order_by('timestamp', direction=firestore.Query.DESCENDING).limit(n)
        logs = [log.to_dict() for log in logs_ref.stream()]
        return Response(logs)
    except Exception as error:
        return Response({"error": str(error)}, status=status.HTTP_400_BAD_REQUEST)


# class SetDepartment(APIView):
#     def get(self,request):
#         for file_obj in Objects.objects.select_related("owner").all().exclude(name=".emptyFolderPlaceholder"):
#             temp = file_obj.metadata
#             temp.update({"department":file_obj.owner.dept.name})
#             file_obj.name = "test"
#             file_obj.save()
#             print(file_obj.id)
#             break
#         return Response("DONE!!")

key_file_path = 'keys/firebase.json'
scopes = ['https://www.googleapis.com/auth/drive.file']

def get_authenticated_client():
    credentials = service_account.Credentials.from_service_account_file(
        key_file_path, scopes=scopes
    )
    return build('drive', 'v3', credentials=credentials)    

@api_view(['POST'])
@authentication_classes([FirebaseAuthBackend])
@permission_classes([OthersPerm])
@csrf_exempt
def upload_file_to_drive():
    if request.method == 'POST':
        file_path = request.data.get('file_path')
        mime_type = request.data.get('mime_type')
        service = get_authenticated_client()
        file_metadata = {
            'name': os.path.basename(file_path),
            'mimeType': mime_type
        }
        media = MediaFileUpload(file_path, mimetype=mime_type)
        
        request = service.files().create(
            body=file_metadata,
            media_body=media,
            fields='id, webViewLink'
        )
        response = request.execute()
        return response
    else:
        return Response({"error": "Invalid request method"}, status=status.HTTP_400_BAD_REQUEST)



@api_view(['POST'])
@authentication_classes([FirebaseAuthBackend])
@permission_classes([OthersPerm])
@csrf_exempt
def rename_file(request, file_id):
    try:
        data = request.data
        org_id = request.user.org
        new_name = data.get('name')
        
        if(not new_name or new_name == ""):
            return Response({'message': 'Invalid file name'}, status=status.HTTP_400_BAD_REQUEST)
        
        # fetch the file messages from database
        file_ref = db.collection('files').document(f'organisations/{org_id}/{file_id}')
        file_doc = file_ref.get()
        file_data = file_doc.to_dict()
        if not file_doc.exists:
            return Response({'message': 'File not found'}, status=status.HTTP_400_BAD_REQUEST)
        
        if file_data["owner_id"] != request.user.id and request.user.role_priv != 'org_admin':
            return Response({'message': 'You are not the owner of the file'}, status=status.HTTP_403_FORBIDDEN)
        
        if file_data["name"] == new_name:
            return Response({'message': 'File renamed successfully'}, status=status.HTTP_200_OK)
        else:
            # rename the file
            file_data['name'] = new_name
            file_ref.update(file_data)
            client = get_opensearch_connection()
            response = client.update(
                index=org_id.lower(),
                id=file_id,
                body={
                    "doc": {
                        "fileData": {
                            "name": new_name
                        }
                    }   
                }
            )

            return Response({'message': 'File renamed successfully', "file":file_ref.get().to_dict()}, status=status.HTTP_200_OK)
        
    except Exception as e:
        return Response({'message': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['POST'])
@authentication_classes([FirebaseAuthBackend])
@permission_classes([OthersPerm])
@csrf_exempt
def rename_folder(request, folder_id):
    try:
        data = request.data
        org_id = request.user.org
        new_name = data.get('name')
        
        if(not new_name or new_name == ""):
            return Response({'message': 'Invalid folder name'}, status=status.HTTP_400_BAD_REQUEST)
        
        # fetch the folder messages from database
        folder_ref = db.collection('folders').document(folder_id)

        folder_doc = folder_ref.get()
        folder_data = folder_doc.to_dict()
        
        if not folder_doc.exists:
            return Response({'message': 'Folder not found'}, status=status.HTTP_400_BAD_REQUEST)
        
        if folder_data["owner"] != request.user.id and request.user.role_priv != 'org_admin':
            return Response({'message': 'You are not the owner of the folder'}, status=status.HTTP_403_FORBIDDEN)
        
        if folder_data["name"] == new_name:
            return Response({'message': 'Folder renamed successfully'}, status=status.HTTP_200_OK)
        else:
            # rename the folder
            folder_data['name'] = new_name
            folder_ref.update(folder_data)
            return Response({'message': 'Folder renamed successfully', "folder":folder_ref.get().to_dict()}, status=status.HTTP_200_OK)
        
    except Exception as e:
        return Response({'message': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

@api_view(['POST'])
@authentication_classes([FirebaseAuthBackend])
@permission_classes([OthersPerm])
@csrf_exempt
def upload_file_to_opensearch(request):
    doc = request.data.get("document")
    doc_id = request.data.get("id")
    org_id = request.data.get("org_id").lower()
    fileData = request.data.get("fileData")

    try:
        client = get_opensearch_connection()

        if not client.indices.exists(index=org_id):
            response = client.indices.create(org_id)
            print(response)

        document = {
            "body" : doc,
            "fileData" : fileData
        }

        response = client.index(
            index = org_id,
            body = document,
            refresh = True,
            id = doc_id
        )

        return Response({'message': "Done"}, status=status.HTTP_201_CREATED)
    except Exception as e:
        return Response({'message': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    
@api_view(['PUT'])
@authentication_classes([FirebaseAuthBackend])
@permission_classes([OthersPerm])
@csrf_exempt
def update_file_on_opensearch(request):
    doc = request.data.get("document")
    file_id = request.data.get("id")
    org_id = request.data.get("org_id").lower()
    fileData = request.data.get("fileData")

    try:
        client = get_opensearch_connection()

        if client.exists(index = org_id.lower(), id = file_id):
            response = client.update(
                index = org_id.lower(),
                id = file_id,
                body = {
                    "doc": {
                        "body": doc 
                    }   
                }
            )
        else:
            document = {
                "body" : doc,
                "fileData" : fileData
            }

            response = client.index(
                index = org_id,
                body = document,
                refresh = True,
                id = file_id
            )

        return Response({'message': "Done"}, status=status.HTTP_201_CREATED)
    except Exception as e:
        return Response({'message': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)    
    
@api_view(['GET'])
@authentication_classes([FirebaseAuthBackend])
@permission_classes([OthersPerm])
@csrf_exempt
def get_files_from_opensearch(request):
    term = request.query_params.get("searchTerm")
    org_id = request.query_params.get("org_id").lower()

    try:
        client = get_opensearch_connection()

        query = {
          'query': {
            'match_phrase': {
              'body' : term
            }
          }
        }

        response = client.search(
            body = query,
            index = org_id
        )

        res = []
        hits = response["hits"]

        for i in range(hits["total"]["value"]):
            fileData = hits["hits"][i]["_source"]["fileData"]
            print(fileData)
            res.append({"id": hits["hits"][i]["_id"], "name": fileData["name"], "color": fileData["bg"], "mimetype": fileData["mimetype"], "size": fileData["size"], "profilePic": fileData["profilePic"]})

        print("RES : ", res)
        return Response({"files": res}, status=status.HTTP_200_OK)
    except Exception as e:
        return Response({'message': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    
# endpoint to update file version
@api_view(['POST'])
@authentication_classes([FirebaseAuthBackend])
@permission_classes([OthersPerm])
@csrf_exempt    
def update_file_versionId(request, file_id):
    try:
        data = request.data
        org_id = request.user.org
        new_version = data.get('versionId')
        
        if(not new_version or new_version == ""):
            return Response({'message': 'Invalid version'}, status=status.HTTP_400_BAD_REQUEST)
        
        # fetch the file messages from database
        file_ref = db.collection('files').document(f'organisations/{org_id}/{file_id}')
        file_doc = file_ref.get()
        file_data = file_doc.to_dict()
        if not file_doc.exists:
            return Response({'message': 'File not found'}, status=status.HTTP_400_BAD_REQUEST)
        # update the version
        file_data['versionId'] = new_version
        file_ref.update(file_data)
        return Response({'message': 'Version updated successfully', "file":file_ref.get().to_dict()}, status=status.HTTP_200_OK)
    
    except Exception as e:
        return Response({'message': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    
@api_view(['POST'])
@authentication_classes([FirebaseAuthBackend])
@permission_classes([OthersPerm])
@csrf_exempt    
def save_file_version(request, file_id):
    try:
        data = request.data
        org_id = request.user.org
        new_version_data = data.get('versionData')

        file_ref = db.collection('files', 'organisations', org_id).document(file_id)
        
        file_ref.update({'versions': firestore.ArrayUnion([new_version_data])})
        print("Document successfully updated!")
        return Response({'message': 'Version saved successfully', "file":file_ref.get().to_dict()}, status=status.HTTP_200_OK)
    
    except Exception as e:
        return Response({'message': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    
@api_view(['POST'])
@authentication_classes([FirebaseAuthBackend])
@permission_classes([OthersPerm])
@csrf_exempt    
def restore_file_version(request, file_id):
    try:
        data = request.data
        org_id = request.user.org
        source_file_id = data.get('srcVersion')
        new_version_id = data.get('versionId')

        #Creating copy of file to be restored
        bucket = storage.bucket()
        source_file = bucket.blob(f'files/{org_id}/{source_file_id}')

        # Copy source file to destination
        bucket.copy_blob(source_file, bucket, f'files/{org_id}/{new_version_id}')

        file_ref = db.collection('files', 'organisations', org_id).document(file_id)
        
        file_ref.update({'curr_version' : new_version_id})
        return Response({'message': 'Version restored successfully', "file":file_ref.get().to_dict()}, status=status.HTTP_200_OK)
    
    except Exception as e:
        return Response({'message': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

def get_opensearch_connection():
    opensearch_username = os.environ.get("OPENSEARCH_MASTER_USER")
    opensearch_password = os.environ.get("OPENSEARCH_PASSWORD")
    host = os.environ.get("OPENSEARCH_HOST")

    client = OpenSearch(
        hosts = [{'host': host, 'port': 443}],
        http_auth = (opensearch_username, opensearch_password),
        use_ssl = True,
        verify_certs = True,
        connection_class = RequestsHttpConnection,
        pool_maxsize = 20
        )
    
    return client