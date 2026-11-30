import os
from flask import Flask, redirect, request, session, send_from_directory, jsonify
from dotenv import load_dotenv
from google_auth_oauthlib.flow import Flow

load_dotenv()

# Allows OAuth over http://localhost during local development
os.environ["OAUTHLIB_INSECURE_TRANSPORT"] = "1"

app = Flask(__name__, static_folder="static", static_url_path="")
app.secret_key = os.getenv("FLASK_SECRET_KEY", "dev-secret-key")

SCOPES = [
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
]
REDIRECT_URI = "http://localhost:5000/auth/callback"

def get_oauth_flow(state=None):
    client_config = {
        "web": {
            "client_id": os.getenv("GOOGLE_CLIENT_ID"),
            "client_secret": os.getenv("GOOGLE_CLIENT_SECRET"),
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "redirect_uris": [REDIRECT_URI],
        }
    }
    return Flow.from_client_config(
        client_config, scopes=SCOPES, state=state, redirect_uri=REDIRECT_URI
    )

@app.route("/")
def index():
    return send_from_directory("static", "index.html")

@app.route("/auth/login")
def auth_login():
    flow = get_oauth_flow()
    auth_url, state = flow.authorization_url(
        access_type="offline", include_granted_scopes="true", prompt="consent"
    )
    session["state"] = state
    return redirect(auth_url)

@app.route("/auth/callback")
def auth_callback():
    flow = get_oauth_flow(state=session.get("state"))
    flow.fetch_token(authorization_response=request.url)
    creds = flow.credentials
    session["credentials"] = {
        "token": creds.token,
        "refresh_token": creds.refresh_token,
        "token_uri": creds.token_uri,
        "client_id": creds.client_id,
        "client_secret": creds.client_secret,
        "scopes": creds.scopes,
    }
    return redirect("/?connected=true")

@app.route("/api/status")
def api_status():
    return jsonify({"connected": "credentials" in session})

if __name__ == "__main__":
    app.run(port=5000, debug=True)