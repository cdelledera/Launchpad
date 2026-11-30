import os
import traceback
from dotenv import load_dotenv
from google_auth_oauthlib.flow import Flow

load_dotenv()
os.environ["OAUTHLIB_INSECURE_TRANSPORT"] = "1"
os.environ["OAUTHLIB_RELAX_TOKEN_SCOPE"] = "1"

SCOPES = [
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
]

# In-memory store for local dev (we can move this to SQLite later)
_ACTIVE_FLOW = None
CREDENTIALS = None

def _get_flow(origin, state=None):
    redirect_uri = f"{origin}/auth/callback"
    client_config = {
        "web": {
            "client_id": os.getenv("GOOGLE_CLIENT_ID"),
            "client_secret": os.getenv("GOOGLE_CLIENT_SECRET"),
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "redirect_uris": [redirect_uri],
        }
    }
    return Flow.from_client_config(
        client_config, scopes=SCOPES, state=state, redirect_uri=redirect_uri
    )

def start_login(origin):
    global _ACTIVE_FLOW
    flow = _get_flow(origin)
    auth_url, _ = flow.authorization_url(
        access_type="offline", include_granted_scopes="true", prompt="consent"
    )
    _ACTIVE_FLOW = flow
    return 302, [("Location", auth_url)], [b""]

def finish_callback(env, origin):
    global CREDENTIALS, _ACTIVE_FLOW
    try:
        flow = _ACTIVE_FLOW or _get_flow(origin)
        qs = env.get("QUERY_STRING", "")
        full_url = f"{origin}{env.get('PATH_INFO', '/auth/callback')}?{qs}"
        flow.fetch_token(authorization_response=full_url)
        creds = flow.credentials
        CREDENTIALS = {
            "token": creds.token,
            "refresh_token": creds.refresh_token,
            "token_uri": creds.token_uri,
            "client_id": creds.client_id,
            "client_secret": creds.client_secret,
            "scopes": creds.scopes,
        }
        return 302, [("Location", "/?connected=true")], [b""]
    except Exception:
        traceback.print_exc()
        raise

def is_connected():
    return CREDENTIALS is not None