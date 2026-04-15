import os
import sys
from google.oauth2 import service_account
from googleapiclient.discovery import build

def list_files():
    creds_path = "./credentials/google_service_account.json"
    scopes = ["https://www.googleapis.com/auth/drive.readonly"]
    
    if not os.path.exists(creds_path):
        print(f"Error: {creds_path} not found")
        return

    credentials = service_account.Credentials.from_service_account_file(
        creds_path,
        scopes=scopes,
    )
    service = build("drive", "v3", credentials=credentials)
    
    print("Listing ALL files visible to service account...")
    results = service.files().list(
        pageSize=20,
        fields="nextPageToken, files(id, name, mimeType, createdTime)"
    ).execute()
    items = results.get("files", [])

    if not items:
        print("No files found. (Did you share the folder with the service account email?)")
    else:
        for item in items:
            print(f"{item['name']} ({item['id']}) - {item['mimeType']} - {item['createdTime']}")

if __name__ == "__main__":
    list_files()
