# YouTube Data API v3 OAuth Setup

EMC² uses **official OAuth 2.0** for user-account uploads. No password scraping, no unofficial upload endpoints.

1. Open [Google Cloud Console](https://console.cloud.google.com/) → create/select a project → enable **YouTube Data API v3**.
2. **OAuth consent screen** → External → add your Google account as a Test User → add scopes:
   - `https://www.googleapis.com/auth/youtube.upload`
   - `https://www.googleapis.com/auth/youtube.readonly`
3. **Credentials → Create Credentials → OAuth client ID → Desktop app**.
4. Copy Client ID and Client Secret into `.env`:
   ```env
   YOUTUBE_CLIENT_ID=...
   YOUTUBE_CLIENT_SECRET=...
   YOUTUBE_REDIRECT_URI=http://localhost:8000/api/publish/oauth/callback
   ```
5. In EMC² → **Automation** → **Connect YouTube OAuth** → approve consent. Tokens are encrypted locally with Windows DPAPI in `data/emc2.db` and never written to git.

## Quota & limits (verified against Google's docs)

- `videos.insert` uses the **dedicated Video Uploads quota bucket**: **1 unit per call**, default **100 uploads/day** and **100/minute per project**.
- `paidProductPlacementDetails.hasPaidProductPlacement` is explicitly set in every upload (default `false`).
- `quotaExceeded` / `uploadLimitExceeded` (HTTP 403) is handled gracefully: the queue item records the error and an **Export Bundle ZIP** (media + metadata) is produced for manual upload.
- Statistics polling uses `videos.list?part=statistics&id=...` (up to 50 IDs per call). **There is no `videos.batchGetStats` method in YouTube Data API v3.**
- Metrics not exposed by the API (shares, watch time, retention, subscriber delta) are written literally as `N/A` — never zero or guessed.

## Rights & ethics

Only upload content you have rights to clip. Auto mode refuses to queue unless `rights_confirmed` is checked for the project. Watermarks are strictly optional and are never forced onto a customer's clip.
