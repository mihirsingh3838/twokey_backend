from __future__ import print_function
import time
import sib_api_v3_sdk
from sib_api_v3_sdk.rest import ApiException
from pprint import pprint
import secrets
import string
import resend
from backend.settings import BREVO_KEY,DEPLOY_URL, RESEND_API_KEY

resend.api_key = RESEND_API_KEY

configuration = sib_api_v3_sdk.Configuration()

configuration.api_key['api-key'] = BREVO_KEY

# Initialize the SendinBlue API instance
api_instance = sib_api_v3_sdk.TransactionalEmailsApi(sib_api_v3_sdk.ApiClient(configuration))


def generate_strong_password(length=8):
    # Define character sets for different types of characters
    lowercase_letters = string.ascii_lowercase
    uppercase_letters = string.ascii_uppercase
    digits = string.digits
    special_characters = string.punctuation

    # Combine all character sets
    all_characters = lowercase_letters + uppercase_letters + digits + special_characters

    # Ensure at least one character from each set
    password = (secrets.choice(lowercase_letters) +
                secrets.choice(uppercase_letters) +
                secrets.choice(digits) +
                secrets.choice(special_characters))

    # Fill the remaining length with random characters from all sets
    password += ''.join(secrets.choice(all_characters) for _ in range(length - 4))

    # Shuffle the password to make it more random
    password_list = list(password)
    secrets.SystemRandom().shuffle(password_list)
    password = ''.join(password_list)

    return password


def generate_confirmation_token(length=27):
    token_bytes = secrets.token_bytes(length)
    token_hex = token_bytes.hex()
    return str(token_hex)



def send_email(to_address, password, link):
    sender = "TwoKey Admin <admin@twokey.net>"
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
          <h2 style="color: #9487DD;">Welcome to TwoKey</h2>
          <p>Hi,</p>
          <p>Your account has been created successfully. Here are your login credentials:</p>
          <p><strong>Email:</strong> {to_address}</p>
          <p><strong>Password:</strong> {password}</p>
          <p>Please click the link below to verify your email address:</p>
          <a href="{link}" style="display: inline-block; margin: 10px 0; padding: 10px 20px; background-color: #9487DD; color: #fff; text-decoration: none; border-radius: 4px;">Verify Email</a>
          <p>Regards,<br>TwoKey Team</p>
        </div>
      </body>
    </html>
    """
    # send_smtp_email = sib_api_v3_sdk.SendSmtpEmail(
    #     sender=sender, 
    #     to=[{"email": to_address}], 
    #     subject="Account credentials for your new TwoKey Account", 
    #     html_content=html_content
    # )
    
    # Set up email parameters
    params: resend.Emails.SendParams = {
        "from": sender,
        "to": [to_address],
        "subject": "Account credentials for your new TwoKey Account",
        "html": html_content
    }

    try:
        email = resend.Emails.send(params)
        print(email)
        return {"message": "Email sent successfully!"}
    except Exception as e:
        print(f"Exception when sending email: {e}")
        return {"message": "Failed to send email"}



