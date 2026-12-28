const DEFAULT_API_BASE = "http://localhost:8000";

const state = {
  status: "idle",
  tabId: null,
  title: "",
  sourceUrl: "",
  meetingId: "",
  startedAt: null,
  lastUpload: null,
  error: null,
};

// Keep-alive mechanism: prevents Chrome MV3 service worker from dying
// during long recordings (supports 30+ minute recordings)
let keepAliveInterval = null;

function startKeepAlive() {
  stopKeepAlive();
  // Ping every 20 seconds to keep the service worker alive
  keepAliveInterval = setInterval(() => {
    if (state.status === "recording" || state.status === "uploading") {
      chrome.runtime.getPlatformInfo(() => {});
    } else {
      stopKeepAlive();
    }
  }, 20000);
}

function stopKeepAlive() {
  if (keepAliveInterval) {
    clearInterval(keepAliveInterval);
    keepAliveInterval = null;
  }
}

function buildMeetingId() {
  return `ext_${Date.now().toString(36)}`;
}

async function ensureOffscreenDocument() {
  if (await chrome.offscreen.hasDocument()) {
    return;
  }

  await chrome.offscreen.createDocument({
    url: "offscreen.html",
    reasons: ["USER_MEDIA"],
    justification: "Capture and record meeting tab media in MV3.",
  });
}

async function getSettings() {
  const syncValues = await chrome.storage.sync.get({
    apiBaseUrl: DEFAULT_API_BASE,
    extensionKey: "",
    authToken: "",
    includeMicAudio: true,
    preferredMicDeviceId: "",
    notionMeetingsDbId: "",
    notionTasksDbId: "",
  });

  const localValues = await chrome.storage.local.get({
    notionAuthCode: "",
    notionAuthToken: "",
    notionMeetingsDbId: "",
    notionTasksDbId: "",
  });

  return {
    apiBaseUrl: String(syncValues.apiBaseUrl || DEFAULT_API_BASE).replace(/\/$/, ""),
    extensionKey: String(syncValues.extensionKey || ""),
    authToken: String(syncValues.authToken || ""),
    includeMicAudio: Boolean(syncValues.includeMicAudio),
    preferredMicDeviceId: String(syncValues.preferredMicDeviceId || ""),
    notionAccessToken: String(localValues.notionAuthToken || ""),
    notionMeetingsDbId: String(localValues.notionMeetingsDbId || syncValues.notionMeetingsDbId || ""),
    notionTasksDbId: String(localValues.notionTasksDbId || syncValues.notionTasksDbId || ""),
  };
}

function getBadgeColor(status) {
  if (status === "recording") {
    return "#b91c1c";
  }
  if (status === "uploading") {
    return "#1d63b8";
  }
  if (status === "error") {
    return "#64748b";
  }
  return "#0f766e";
}

async function refreshBadge() {
  const textMap = {
    idle: "",
    recording: "REC",
    uploading: "UP",
    done: "OK",
    error: "ERR",
  };

  await chrome.action.setBadgeBackgroundColor({ color: getBadgeColor(state.status) });
  await chrome.action.setBadgeText({ text: textMap[state.status] || "" });
}

function resetRecorderState() {
  state.tabId = null;
  state.title = "";
  state.sourceUrl = "";
  state.meetingId = "";
  state.startedAt = null;
  stopKeepAlive();
}

async function notifyPopup() {
  await chrome.runtime.sendMessage({ type: "STATE_CHANGED", payload: getPublicState() }).catch(() => {});
}

function getPublicState() {
  return {
    status: state.status,
    tabId: state.tabId,
    title: state.title,
    meetingId: state.meetingId,
    startedAt: state.startedAt,
    lastUpload: state.lastUpload,
    error: state.error,
  };
}

async function setState(nextStatus, error = null) {
  state.status = nextStatus;
  state.error = error;
  await refreshBadge();
  await notifyPopup();
}

async function startRecording({ tabId, title, sourceUrl, includeMicAudio, template }) {
  if (state.status === "recording" || state.status === "uploading") {
    throw new Error("A recording is already active.");
  }

  state.tabId = tabId;
  state.title = title || "Meeting recording";
  state.sourceUrl = sourceUrl || "";
  state.meetingId = buildMeetingId();
  state.startedAt = new Date().toISOString();

  const settings = await getSettings();
  const effectiveIncludeMic =
    typeof includeMicAudio === "boolean" ? includeMicAudio : settings.includeMicAudio;
  const effectiveTemplate = String(template || "general");

  await ensureOffscreenDocument();

  // Defensive cleanup: stale streams can survive popup/service-worker lifecycle
  // and cause "Cannot capture a tab with an active stream" on next start.
  await chrome.runtime.sendMessage({ type: "OFFSCREEN_RESET" }).catch(() => {});

  const streamId = await chrome.tabCapture.getMediaStreamId({
    targetTabId: tabId,
  });

  const response = await chrome.runtime.sendMessage({
    type: "OFFSCREEN_START",
    payload: {
      streamId,
      title: state.title,
      sourceUrl: state.sourceUrl,
      meetingId: state.meetingId,
      template: effectiveTemplate,
      apiBaseUrl: settings.apiBaseUrl,
      extensionKey: settings.extensionKey,
      authToken: settings.authToken,
      includeMicAudio: effectiveIncludeMic,
      preferredMicDeviceId: settings.preferredMicDeviceId,
      notionAccessToken: settings.notionAccessToken,
      notionMeetingsDbId: settings.notionMeetingsDbId,
      notionTasksDbId: settings.notionTasksDbId,
    },
  });

  if (!response?.ok) {
    resetRecorderState();
    throw new Error(response?.error || "Failed to start offscreen recorder.");
  }

  await setState("recording", null);

  // Start keep-alive to prevent service worker from dying during long recordings
  startKeepAlive();

  // Open the popup so the user can see recording status
  try {
    await chrome.action.openPopup();
  } catch {
    // openPopup() may not be available in all contexts; ignore
  }
}

async function stopRecording() {
  if (state.status !== "recording") {
    return;
  }

  await setState("uploading", null);

  const response = await chrome.runtime.sendMessage({ type: "OFFSCREEN_STOP" });
  if (!response?.ok) {
    await setState("error", response?.error || "Failed to stop offscreen recorder.");
    throw new Error(response?.error || "Failed to stop offscreen recorder.");
  }

  // Wait for the upload to actually complete before returning
  // The "uploaded" event from offscreen will set state to "done"
  const maxWaitMs = 300000; // 5 minute timeout for large recordings
  const startTime = Date.now();
  
  while (state.status === "uploading" && Date.now() - startTime < maxWaitMs) {
    await new Promise(resolve => setTimeout(resolve, 500));
  }
  
  if (state.status === "uploading") {
    console.warn("Upload timeout - state still uploading after 5 minutes");
  }
}

async function handleOffscreenEvent(payload) {
  const eventType = payload?.event;

  if (eventType === "recording_started") {
    await setState("recording", null);
    return;
  }

  if (eventType === "uploading") {
    await setState("uploading", null);
    return;
  }

  if (eventType === "uploaded") {
    state.lastUpload = {
      at: new Date().toISOString(),
      meetingId: payload.meetingId || state.meetingId,
      backendStatus: payload.backendStatus || "queued",
    };
    await setState("done", null);
    resetRecorderState();
    return;
  }

  if (eventType === "error") {
    await setState("error", payload.message || "Recording failed");
    resetRecorderState();
    return;
  }
}

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  if (message?.type === "OFFSCREEN_EVENT") {
    handleOffscreenEvent(message.payload)
      .then(() => sendResponse({ ok: true }))
      .catch((err) => {
        const messageText = err instanceof Error ? err.message : "Failed to handle offscreen event";
        sendResponse({ ok: false, error: messageText });
      });
    return true;
  }

  if (message?.type === "GET_STATE") {
    sendResponse({ ok: true, state: getPublicState() });
    return true;
  }

  if (message?.type === "START_RECORDING") {
    startRecording(message.payload)
      .then(() => sendResponse({ ok: true, state: getPublicState() }))
      .catch((err) => {
        const messageText = err instanceof Error ? err.message : "Failed to start recording";
        sendResponse({ ok: false, error: messageText, state: getPublicState() });
      });
    return true;
  }

  if (message?.type === "STOP_RECORDING") {
    stopRecording()
      .then(() => sendResponse({ ok: true, state: getPublicState() }))
      .catch((err) => {
        const messageText = err instanceof Error ? err.message : "Failed to stop recording";
        sendResponse({ ok: false, error: messageText, state: getPublicState() });
      });
    return true;
  }

  if (
    message?.type === "OAUTH_CALLBACK_RETURN" ||
    message?.type === "OAUTH_CALLBACK_CAPTURE_ONLY"
  ) {
    const params = message.params && typeof message.params === "object" ? message.params : {};
    const optionsUrl = new URL(chrome.runtime.getURL("options.html"));
    const allowedKeys = [
      "auth_token",
      "user_email",
      "user_name",
      "provider",
      "notion_access_token",
      "notion_workspace_id",
      "notion_workspace_name",
    ];
    for (const key of allowedKeys) {
      if (params[key]) {
        optionsUrl.searchParams.set(key, String(params[key]));
      }
    }

    const persistTasks = [];
    if (params.auth_token) {
      persistTasks.push(
        chrome.storage.sync.set({
          authToken: String(params.auth_token),
          authUser: {
            email: String(params.user_email || ""),
            full_name: String(params.user_name || ""),
            provider: String(params.provider || "google"),
          },
        })
      );
    }
    if (params.notion_access_token) {
      persistTasks.push(
        chrome.storage.local.set({
          notionConnected: true,
          notionWorkspaceId: String(params.notion_workspace_id || ""),
          notionWorkspaceName: String(params.notion_workspace_name || ""),
        })
      );
    }

    Promise.all(persistTasks)
      .then(async () => {
        notifyPopup();
        if (message.type === "OAUTH_CALLBACK_RETURN") {
          const target = optionsUrl.toString();
          const tabId = _sender?.tab?.id;
          if (tabId) {
            await chrome.tabs.update(tabId, { url: target });
          } else {
            await chrome.tabs.create({ url: target });
          }
        }
        sendResponse({ ok: true });
      })
      .catch((err) => {
        sendResponse({
          ok: false,
          error: err instanceof Error ? err.message : "Failed to complete extension redirect",
        });
      });
    return true;
  }

  if (message?.type === "OPEN_EXTENSION_URL" && typeof message.url === "string") {
    const allowedPrefix = chrome.runtime.getURL("options.html");
    if (!message.url.startsWith(allowedPrefix)) {
      sendResponse({ ok: false, error: "Disallowed extension redirect URL" });
      return false;
    }

    const tabId = _sender?.tab?.id;
    const navigate = tabId
      ? chrome.tabs.update(tabId, { url: message.url })
      : chrome.tabs.create({ url: message.url });

    navigate
      .then(() => sendResponse({ ok: true }))
      .catch((err) => {
        sendResponse({
          ok: false,
          error: err instanceof Error ? err.message : "Failed to open extension page",
        });
      });
    return true;
  }

  if (message?.type === "auth_success" && message.token) {
    const payload = { authToken: message.token };
    if (message.user) {
      payload.authUser = message.user;
    }
    chrome.storage.sync.set(payload, () => {
      sendResponse({ success: true });
      notifyPopup();
    });
    return true;
  }

  return false;
});

chrome.tabs.onRemoved.addListener((tabId) => {
  if (state.tabId && tabId === state.tabId && state.status === "recording") {
    stopRecording().catch(() => {});
  }
});

refreshBadge().catch(() => {});
