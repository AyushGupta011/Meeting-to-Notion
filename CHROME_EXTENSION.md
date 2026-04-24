# Chrome Extension Integration

This project now includes a Chrome extension in `chrome-extension/` that captures meeting tab audio and sends it to your FastAPI backend, which then writes notes to Notion.

The extension uses an MV3-safe architecture:

- `background.js` coordinates state and permissions
- `offscreen.js` handles media capture + recording using tab stream ID
- Backend upload happens via `/api/extension/upload`

## 1. Backend setup

Add this optional key to `.env`:

```env
EXTENSION_SHARED_SECRET=your_strong_random_secret
```

- If this is set, the extension must send the same value in settings.
- If empty, extension uploads are accepted without this extra check.

Run the API as usual:

```bash
uvicorn src.main:app --reload
```

The extension uploads to:

- `POST /api/extension/upload`

## 2. Load the extension in Chrome

1. Open `chrome://extensions`
2. Enable **Developer mode**
3. Click **Load unpacked**
4. Select the `chrome-extension` folder from this repo

## 3. Configure extension settings

1. Open extension popup and click **Settings**
2. Set:
   - **API Base URL**: for local dev use `http://localhost:8000`
   - **Extension Shared Key**: same value as `EXTENSION_SHARED_SECRET` (if used)
3. Save settings

## 4. Record a meeting

1. Open a Google Meet or Zoom tab
2. Click extension icon
3. (Optional) edit meeting title
4. Click **Start Recording**
5. Click **Stop** when done

The extension uploads audio to the backend. The backend queues processing and writes summary/action items to Notion via your existing pipeline.

## Notes and constraints

- Chrome requires tab capture permissions approval on first use.
- Recording quality depends on tab audio output.
- Keep your API reachable from Chrome (localhost or deployed URL).
- Do not put Notion API keys inside extension code; all Notion writes happen on backend only.
- For production, restrict `host_permissions` in `manifest.json` to your exact API domain.
