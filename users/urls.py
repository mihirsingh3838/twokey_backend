from django.urls import path
from .views import update_profile, google_login, send_gmail, fetch_email_body

urlpatterns = [
    path('update-profile/', update_profile, name='update_profile'),
    path('google_login/', google_login, name='google_login'),
    path('send_gmail/', send_gmail, name='send_gmail'),
    path('get-body/', fetch_email_body, name='get_body')
]