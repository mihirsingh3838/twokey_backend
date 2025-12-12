from django.urls import path,include, re_path
from .views import *
from django.urls import path
from .views import add_departments_to_file, list_files, delete_file, add_file_to_folder, list_files_in_current_folder, share_file, get_shared_file_url, share_file_via_email, get_file_info, delete_share, edit_access, event_log_handler, get_logs, upload_file_to_drive, change_file_lock, change_pin_status,add_drive_link, retrieve_file_from_google, upload_file_to_opensearch, get_files_from_opensearch, protect_file, check_password, save_file_version, restore_file_version, update_file_on_opensearch
from rest_framework.routers import DefaultRouter

router = DefaultRouter(trailing_slash=False)
router.register(r'folder',FolderViewSet,basename='folder')

urlpatterns = [
    # File Listing and Operations
    re_path(r'files', list_files, name="list_files"),
    path('delete-file/<str:file_id>/', delete_file, name='delete_file'),
    re_path(r'addDepartment/(?P<file_id>[\w-]*)',add_departments_to_file , name='add_departments_to_file'),
    path('change-lock-status/<str:file_id>/', change_file_lock, name='change_file_lock'),
    path('change-pin-status/<str:file_id>/', change_pin_status, name='change_file_lock'),
    
    #update file version
    path('update-file-version/<str:file_id>/', update_file_versionId, name='update_file_version'),

    #File Version Operations
    path('save-file-version/<str:file_id>/', save_file_version, name='save_file_version'),
    path('restore-file-version/<str:file_id>/', restore_file_version, name='restore_file_version'),

    # Recycle Bin Operations
    path('recycle-file/<str:file_id>/', recycle_file, name='recycle_file'),
    path('recycle-bin-file', get_recycle_bin_files, name='get_recycle_bin_files'),

    # Other URL patterns
    path('restore-file/<str:file_id>/', restore_file, name='restore_file'),

    path('add_drive_link/', add_drive_link, name='add_drive_link'),

    path('protect_file/', protect_file, name='protect_file'),
    path('verify_password/', check_password, name='check_password'),
    path('remove_password/<str:file_id>/', remove_password, name='remove_password'),
    
    # Shared File Operations
    re_path(r'shareFile', share_file, name="share_file"),
    path('shareAFileThroughEmail', share_file_via_email, name="share_file_via_email"),
    path('sharedFileInfo/<str:file_id>/', get_file_info, name="get_file_info"),    
    re_path(r'deleteShare/(?P<file_id>[\w-]*)', delete_share, name='delete_share'),
    path('editShare/<str:file_id>/',edit_access,name="edit_access"),
    path('getDueDates/',get_due_dates,name="get_due_dates"),

    # Folder Interactions
    re_path(r'folder/addFile/(?P<folder_id>[\w-]*)',add_file_to_folder,name="add_file_to_folder"),
    re_path(r'folder/listFiles/(?P<folder_id>[\w-]*)',list_files_in_current_folder,name="list_files_in_current_folder"),
    re_path(r'folder/upload/',upload_folder,name="upload_folder"),
    
    # Get a Presigned URL for a Shared File
    path('getPresigned/<str:file_id>', get_shared_file_url, name="get_shared_file_url"),

    path('sync-file/',retrieve_file_from_google,name="retrieve_file_from_google"),

    # Store ScreenShot Attempt
    re_path(r'logEvent/(?P<file>[\w-]*)',event_log_handler,name="event_log_handler"),
    re_path(r'getLogs/?(?:(?P<event>[\w-]*)/)?(?P<file>[\w-]*)',get_logs,name="get_logs"),

    # GeoLocation Endpoints
    # re_path(r'createLocation',GeoLocationView.as_view({'post':'create_location'}),name="Creating an allowed location"),
    # re_path(r'listLocation',GeoLocationView.as_view({"get":"get_locations"}),name="List all the allowed locations"),
    # re_path(r'deleteLocation/(?P<id>[\w-]*)',GeoLocationView.as_view({"delete":"delete_location"}),name="Delete locations"),
    # re_path(r'updateLocation/(?P<id>[\w-]*)',GeoLocationView.as_view({"put":"update_location"}),name="Update locations"),

    # path('test',SetDepartment.as_view(),name="DELETE This ENDPT")
    path('uploadtogdrive', upload_file_to_drive, name='upload_file_to_drive'),
    
    #Rename file and folder
    path('renameFile/<str:file_id>/', rename_file, name='rename_file'),
    re_path(r'folder/renameFolder/(?P<folder_id>[\w-]*)',rename_folder, name='rename_folder'),

    #Opensearch operations
    path('uploadToOpenSearch/', upload_file_to_opensearch, name='uploadToOpenSearch'),
    path('getFilesWithTerm/', get_files_from_opensearch, name='get-files-with-term'),
    path('updateFileOnOpenSearch/', update_file_on_opensearch, name='update-file-on-OpenSearch')
]

urlpatterns += router.urls