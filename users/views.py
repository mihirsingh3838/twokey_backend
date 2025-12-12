# views.py
import base64
from datetime import timedelta
import json
import uuid
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.response import Response
from rest_framework import status
from firebase_admin import auth, storage
from django.views.decorators.csrf import csrf_exempt
from backend.firebase_auth import FirebaseAuthBackend
from backend.firebase_admin_init import db
from backend.custom_perm_classes import OthersPerm

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
import firebase_admin.auth as auth

import base64
from email.mime.text import MIMEText

# Store Google OAuth credentials
def store_google_credentials(user_id, token, client_id, client_secret):
    try:
        credentials_data = {
            'token': token,
            'client_id': client_id,
            'client_secret': client_secret,
            'token_uri': 'https://oauth2.googleapis.com/token',
        }
        file_ref = db.collection('googleCreds').document(user_id)
        file_ref.set({
            'googleCredentials': credentials_data
        })
        return True
    except Exception as e:
        print(f"Failed to store Google credentials: {e}")
        return False

# Fetch stored Google OAuth credentials
def get_stored_google_credentials(user_id):
    # Implement the logic to fetch the credentials from Firestore
    file_ref = db.collection('googleCreds').document(user_id)
    user_data = file_ref.get().to_dict()
    
    if 'googleCredentials' in user_data:
        google_credentials = user_data['googleCredentials']
        
        # Parse JSON string to dictionary if needed
        if isinstance(google_credentials, str):
            google_credentials = json.loads(google_credentials)
        
        try:
            return Credentials(token=google_credentials["token"], client_id=google_credentials["client_id"], client_secret=google_credentials["client_id"], token_uri=google_credentials["token_uri"])

        except ValueError as e:
            print(f"Invalid credentials format: {e}")
            return None
    return None

# Fetch emails from Gmail
def fetch_emails(credentials):
    try:
        # Build the Gmail service using the provided credentials
        service = build('gmail', 'v1', credentials=credentials)
        
        # Fetch the latest 5 messages
        results = service.users().messages().list(userId='me', maxResults=5).execute()
        messages = results.get('messages', [])

        # If no messages found, return an empty list
        if not messages:
            print("No messages found.")
            return []

        emails = []
        for msg in messages:
            # Fetch the message details
            msg_data = service.users().messages().get(userId='me', id=msg['id']).execute()

            # Extract headers
            headers = {header['name']: header['value'] for header in msg_data['payload']['headers']}
            
            # Extract the necessary data with safer handling
            from_field = headers.get('From', 'Unknown sender')
            email_address = 'Unknown email'
            
            # Handle case where 'From' is missing or formatted unexpectedly
            if 'From' in headers:
                try:
                    email_address = from_field.split('<')[1].split('>')[0]
                except IndexError:
                    print(f"Could not parse 'From' field: {from_field}")

            # Store the extracted email data
            email_data = {
                'id': msg_data['id'],
                'from': from_field,
                'date': headers.get('Date', 'Unknown date'),
                'subject': headers.get('Subject', 'No subject'),
                'from_email': email_address
            }
            emails.append(email_data)

        return emails

    except Exception as e:
        # Log the exception details
        print(f'An error occurred fetching emails: {e}')
        return []


@csrf_exempt
@api_view(['GET'])
@authentication_classes([FirebaseAuthBackend])
@permission_classes([OthersPerm])
def fetch_email_body(request):
    token = request.query_params.get('token')
    email_id = request.query_params.get('emailId')
    
    if not token or not email_id:
        return JsonResponse({'error': 'Missing required parameters'}, status=400)
    
    credentials = Credentials(token=token)

    try:
        service = build('gmail', 'v1', credentials=credentials)
        msg_data = service.users().messages().get(userId='me', id=email_id, format='full').execute()
        
        body = ""

        # Check if the message is multipart
        if 'parts' in msg_data['payload']:
            for part in msg_data['payload']['parts']:
                # Look for the HTML body
                if part['mimeType'] == 'text/html':
                    body = base64.urlsafe_b64decode(part['body']['data']).decode('utf-8')
                    break  # Stop after finding the HTML body
                # Fallback to plain text if HTML is not found
                elif part['mimeType'] == 'text/plain' and not body:
                    body = base64.urlsafe_b64decode(part['body']['data']).decode('utf-8')
        else:
            # For non-multipart messages, directly fetch the body
            body = base64.urlsafe_b64decode(msg_data['payload']['body']['data']).decode('utf-8')

        headers = msg_data['payload']['headers']
        from_header = next((header['value'] for header in headers if header['name'] == 'From'), 'Unknown sender')
        subject_header = next((header['value'] for header in headers if header['name'] == 'Subject'), 'No subject')

        email_detail = {
            'id': msg_data['id'],
            'from': from_header,
            'subject': subject_header,
            'body': body
        }
        return JsonResponse(email_detail)
    except Exception as e:
        print(f'Error fetching email detail: {e}')
        return JsonResponse({'error': 'Failed to fetch email detail'}, status=500)


@csrf_exempt
@api_view(['POST'])
@authentication_classes([FirebaseAuthBackend])
@permission_classes([OthersPerm])
def google_login(request):
    body = request.data
    token = body.get('token')
    client_id = body.get('clientId')
    client_secret = body.get('clientSecret')
    user_id = request.user.id

    if not all([token, client_id, client_secret]):
        return JsonResponse({'error': 'Missing required credential fields'}, status=400)

    try:
        # Store the credentials in Firestore
        store_google_credentials(user_id, token, client_id, client_secret)

        # Fetch emails
        credentials = Credentials(token=token)
        print('Credentials', credentials)
        emails = fetch_emails(credentials=credentials)
        # print('Emails', emails)

        return JsonResponse({'emails': emails})

    except Exception as e:
        print(f'An error occurred: {e}')
        return JsonResponse({'error': str(e)}, status=500)


def send_email(from_email, credentials, recipient, subject, body):
    service = build('gmail', 'v1', credentials=credentials)

    message = MIMEText(body)
    message['to'] = recipient
    message['from'] = from_email
    message['subject'] = subject

    raw = base64.urlsafe_b64encode(message.as_bytes()).decode('utf-8')
    message_body = {'raw': raw}

    try:
        message = service.users().messages().send(userId='me', body=message_body).execute()
        print(f'Message Id: {message["id"]}')
        return True
    except Exception as e:
        print(f'An error occurred: {e}')
        return False
    
@csrf_exempt
@api_view(['POST'])
@authentication_classes([FirebaseAuthBackend])
@permission_classes([OthersPerm])
def send_gmail(request):
    data = json.loads(request.body)
    recipient = data['to']
    subject = data['subject']
    body = data['content']
    user_id = request.user.id
    from_email = request.user.email

    # Fetch the user's access token from Firestore
    credentials = get_stored_google_credentials(user_id)
    if credentials:
        success = send_email(from_email, credentials, recipient, subject, body)
        if success:
            return JsonResponse({'status': 'success'})
    
    print('Failed to send email', credentials, recipient, subject, body, from_email)
    return JsonResponse({'status': 'failure'}, status=400)


@csrf_exempt
@api_view(['PUT'])
@authentication_classes([FirebaseAuthBackend])
def update_profile(request):
    data = request.data
    id_token = data.get('idToken')
    update_data = data.get('profileData')
    profile_picture = data.get('profilePicture')

    if not id_token or not update_data:
        return Response({'error': 'Missing idToken or profileData'}, status=status.HTTP_400_BAD_REQUEST)

    try:
        # Verify the ID token
        decoded_token = auth.verify_id_token(id_token)
        uid = decoded_token['user_id']

        # Upload the profile picture to Firebase Storage if provided
        if profile_picture:
            try:
                # Decode the base64 image
                image_data = base64.b64decode(profile_picture)
                # Create a unique filename
                filename = f"{uid}_{uuid.uuid4()}.jpg"
                # Upload the image to Firebase Storage
                bucket = storage.bucket()
                blob = bucket.blob(f"user_data/{uid}/profile_pictures/{filename}")
                blob.upload_from_string(image_data, content_type='image/jpeg')
                
                 # Make the image publicly readable
                blob.make_public()
                image_url = blob.public_url
                
                # print(blob.public_url)
                update_data['profilePictureUrl'] = image_url
            except Exception as e:
                return Response({'error': f"Failed to upload profile picture: {str(e)}"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        # Fetch user information from Firestore
        user_ref = db.collection('users').document(uid)
        user_ref.update(update_data)  # Update with the provided profile data
        # Send the profile data back to the client
        user_dict = user_ref.get().to_dict()
        return Response(user_dict, status=status.HTTP_200_OK)
    except Exception as e:
        return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
