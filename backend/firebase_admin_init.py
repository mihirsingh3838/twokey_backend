import firebase_admin
import os
from firebase_admin import credentials, auth, firestore

cred = credentials.Certificate(os.environ.get("FIREBASE_CREDENTIALS"))
bucket = os.environ.get("FIREBASE_BUCKET")

firebase_admin.initialize_app(cred, {
    'storageBucket': bucket
})

db = firestore.client()
