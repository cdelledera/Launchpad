import os
import statistics
import traceback
from datetime import date, timedelta
from dotenv import load_dotenv
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build

load_dotenv()
os.environ["OAUTHLIB_INSECURE_TRANSPORT"] = "1"
os.environ["OAUTHLIB_RELAX_TOKEN_SCOPE"] = "1"

SCOPES = [
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
]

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
    if not all((os.getenv(name) or "").strip() for name in ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET")):
        message = (
            "YouTube connection needs Google OAuth credentials. "
            "Add GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET to the .env file beside run.py, "
            f"register {origin}/auth/callback as an authorized redirect URI, "
            "then restart Launchpad and select Connect YouTube again."
        )
        return 503, [("Content-Type", "text/plain; charset=utf-8")], [message.encode()]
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

def fetch_analytics():
    if not CREDENTIALS:
        return {"connected": False, "error": "Not connected to YouTube."}

    creds = Credentials(**CREDENTIALS)
    youtube = build("youtube", "v3", credentials=creds)

    # 1. Get channel info & uploads playlist
    ch_res = youtube.channels().list(
        part="snippet,statistics,contentDetails", mine=True
    ).execute()
    items = ch_res.get("items", [])
    if not items:
        return {"connected": True, "channel_title": "No Channel Found", "median_views": 0, "retention": 0, "subscribers": 0, "recent_videos": []}

    channel = items[0]
    channel_title = channel["snippet"]["title"]
    subscribers = int(channel["statistics"].get("subscriberCount", 0))
    uploads_id = channel["contentDetails"]["relatedPlaylists"]["uploads"]

    # 2. Get up to 30 recent videos & their view counts
    pl_res = youtube.playlistItems().list(
        part="contentDetails", playlistId=uploads_id, maxResults=30
    ).execute()
    video_ids = [item["contentDetails"]["videoId"] for item in pl_res.get("items", [])]

    recent_videos = []
    view_counts = []
    if video_ids:
        vid_res = youtube.videos().list(
            part="snippet,statistics", id=",".join(video_ids)
        ).execute()
        for v in vid_res.get("items", []):
            views = int(v["statistics"].get("viewCount", 0))
            view_counts.append(views)
            recent_videos.append({
                "title": v["snippet"]["title"],
                "views": views,
            })

    median_views = int(statistics.median(view_counts)) if view_counts else 0

    # 3. Get 90-day average retention from YouTube Analytics API
    retention = 0.0
    try:
        yt_analytics = build("youtubeAnalytics", "v2", credentials=creds)
        end_date = date.today().isoformat()
        start_date = (date.today() - timedelta(days=90)).isoformat()
        report = yt_analytics.reports().query(
            ids="channel==MINE",
            startDate=start_date,
            endDate=end_date,
            metrics="averageViewPercentage",
        ).execute()
        rows = report.get("rows", [])
        if rows and rows[0]:
            retention = round(float(rows[0][0]), 1)
    except Exception:
        traceback.print_exc()

    return {
        "connected": True,
        "channel_title": channel_title,
        "subscribers": subscribers,
        "median_views": median_views,
        "retention": retention,
        "recent_videos": recent_videos[:10],
    }