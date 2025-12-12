from django.urls import include, path,re_path
from .views import OrgView, RolesViewSet, create_dept, create_orgs, create_org_with_token, delete_dept, delete_user, elevate, get_pending_invites, get_user_info, invite_driver, list_depts, list_orgs, list_roles, list_users, update_dept
from rest_framework.routers import DefaultRouter

# for sentry testing
def trigger_error(request):
    division_by_zero = 1 / 0

router =DefaultRouter()
router.register('org',OrgView,basename='orgs')
urlpatterns = [
    #Org Paths`
    # path('',include(router.urls)),
    path('sentry-debug/', trigger_error),
    path('org/list_orgs',list_orgs,name="list_orgs"),
    path('org/createOrgs',create_orgs,name="create_orgs"),
    path('org/createOrgWithToken',create_org_with_token,name="create_org_with_token"),

    #Dept Paths
    path('dept/listDepts',list_depts,name="list_depts"),
    path('dept/createDepts',create_dept,name="create_dept"),
    re_path(r'^dept/deleteDept/?(?P<id>[\w-]*)',delete_dept,name="delete_dept"),
    re_path(r'^dept/updateDept/?(?P<id>[\w-]*)',update_dept,name="update_dept"),

    # User Paths For Admins
    re_path(r'^users/list_users/?(?P<dept>[\w-]*)',list_users,name="list_users"),
    re_path(r'users/getUserInfo/(?P<id>[\w-]*)',get_user_info,name="get_user_info"),
    re_path(r'^users/elevate/(?P<id>[\w-]+)', elevate, name='elevate'),
    re_path(r'^users/deleteUser/?(?P<id>[\w-]*)',delete_user,name="delete_user"),
    path('users/invite',invite_driver,name='invite_driver'),
    path('users/invites/pending',get_pending_invites,name='get_pending_invites'),

    # Roles Paths
    path('role/listRoles',list_roles,name="list_roles"),
    path('role/updateRoles/<str:id>', RolesViewSet.as_view({'put': 'update_roles'}), name='update_roles'),
    path('role/deleteRoles/<str:id>',RolesViewSet.as_view({'delete': 'delete_roles'}),name='delete-roles'),
    path('role/createRoles',RolesViewSet.as_view({'post':'create_roles'}),name="create-roles"),
]