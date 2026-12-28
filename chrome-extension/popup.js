const contextEl = document.getElementById("meeting-context");
const statusEl = document.getElementById("status");
const uploadInfoEl = document.getElementById("upload-info");
const recordingIndicatorEl = document.getElementById("recording-indicator");
const recordingTextEl = document.getElementById("recording-text");
const recordingTimerEl = document.getElementById("recording-timer");
const includeMicToggleEl = document.getElementById("include-mic-toggle");
const micNoteEl = document.getElementById("mic-note");
const templateSelectEl = document.getElementById("template-select");
const closePopupBtn = document.getElementById("close-popup");
const startBtn = document.getElementById("start-btn");
const stopBtn = document.getElementById("stop-btn");
const openOptionsBtn = document.getElementById("open-options");

const unauthenticatedViewEl = document.getElementById("unauthenticated-view");
const authenticatedViewEl = document.getElementById("authenticated-view");
const loginBtn = document.getElementById("login-btn");
const signupBtn = document.getElementById("signup-btn");

let activeTab = null;
let meetingContext = null;
let currentState = { status: "idle" };
let timerInterval = null;
let includeMicAudio = true;
let selectedTemplate = "general";
let hasUploadAuth = false;

function formatDurationSeconds(totalSeconds) {
  const seconds = Math.max(0, Number(totalSeconds || 0));
  const mins = Math.floor(seconds / 60);
  const secs = seconds % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

function getElapsedSeconds(startedAt) {
  if (!startedAt) {
    return 0;
  }

  const started = new Date(startedAt).getTime();
  if (Number.isNaN(started)) {
    return 0;
  }

  return Math.floor((Date.now() - started) / 1000);
}

function stopTimer() {
  if (timerInterval) {
    clearInterval(timerInterval);
    timerInterval = null;
  }
}

function startTimer() {
  stopTimer();
  timerInterval = setInterval(() => {
    if (currentState?.status !== "recording") {
      stopTimer();
      return;
    }
    recordingTimerEl.textContent = formatDurationSeconds(getElapsedSeconds(currentState.startedAt));
  }, 1000);
}

function updateRecordingIndicator(state) {
  const recording = state?.status === "recording";

  if (recording) {
    recordingIndicatorEl.classList.add("active");
    recordingTextEl.textContent = "Recording in progress";
    recordingTimerEl.textContent = formatDurationSeconds(getElapsedSeconds(state.startedAt));
    startTimer();
    return;
  }

  stopTimer();
  recordingIndicatorEl.classList.remove("active");

  if (state?.status === "uploading") {
    recordingTextEl.textContent = "Uploading recording";
    recordingTimerEl.textContent = "...";
  } else if (state?.status === "done") {
    recordingTextEl.textContent = "Recording complete";
    recordingTimerEl.textContent = "00:00";
  } else if (state?.status === "error") {
    recordingTextEl.textContent = "Recording error";
    recordingTimerEl.textContent = "00:00";
  } else {
    recordingTextEl.textContent = "Not recording";
    recordingTimerEl.textContent = "00:00";
  }
}

async function loadCapturePrefs() {
  const result = await chrome.storage.sync.get({
    includeMicAudio: true,
    selectedTemplate: "general",
  });
  includeMicAudio = Boolean(result.includeMicAudio);
  includeMicToggleEl.checked = includeMicAudio;
  selectedTemplate = String(result.selectedTemplate || "general");
  if (templateSelectEl) {
    templateSelectEl.value = selectedTemplate;
  }
}

async function saveCapturePrefs() {
  includeMicAudio = includeMicToggleEl.checked;
  const platform = getPlatformFromUrl(activeTab?.url || "");
  if (platform !== "youtube") {
    await chrome.storage.sync.set({ includeMicAudio });
  }
}

async function saveTemplatePref() {
  selectedTemplate = String(templateSelectEl?.value || "general");
  const platform = getPlatformFromUrl(activeTab?.url || "");
  if (platform !== "youtube") {
    await chrome.storage.sync.set({ selectedTemplate });
  }
}

function getPlatformFromUrl(url) {
  if (!url) {
    return "unknown";
  }

  if (url.includes("meet.google.com")) {
    return "google_meet";
  }

  if (url.includes("zoom.us")) {
    return "zoom";
  }

  if (url.includes("youtube.com") || url.includes("youtu.be")) {
    return "youtube";
  }

  return "unknown";
}

function isSupportedHost(url) {
  return getPlatformFromUrl(url) !== "unknown";
}

async function loadAuthState() {
  const values = await chrome.storage.sync.get({
    extensionKey: "",
    authToken: "",
  });

  const extensionKey = String(values.extensionKey || "").trim();
  const authToken = String(values.authToken || "").trim();
  hasUploadAuth = Boolean(extensionKey || authToken);
}

function setStatusText(state) {
  currentState = state || { status: "idle" };
  const err = state?.error ? ` | ${state.error}` : "";
  statusEl.textContent = `Status: ${state?.status || "idle"}${err}`;

  if (state?.lastUpload) {
    uploadInfoEl.textContent = `Uploaded: ${state.lastUpload.meetingId} (${state.lastUpload.backendStatus})`;
  } else {
    uploadInfoEl.textContent = "";
  }

  const recording = state?.status === "recording";
  const busy = recording || state?.status === "uploading";
  startBtn.disabled = busy || !activeTab || !isSupportedHost(activeTab.url) || !hasUploadAuth;
  stopBtn.disabled = !recording;

  startBtn.textContent = recording ? "Recording..." : "Start Recording";
  updateRecordingIndicator(currentState);

  if (!hasUploadAuth) {
    unauthenticatedViewEl.style.display = "flex";
    authenticatedViewEl.style.display = "none";
    if (!recording) {
      statusEl.textContent = "Status: login required | open settings and sign in";
    }
  } else {
    unauthenticatedViewEl.style.display = "none";
    authenticatedViewEl.style.display = "block";
  }
}

async function getBackgroundState() {
  const response = await chrome.runtime.sendMessage({ type: "GET_STATE" });
  return response?.state || { status: "idle" };
}

async function readMeetingContext(tabId) {
  try {
    const response = await chrome.tabs.sendMessage(tabId, { type: "GET_MEETING_CONTEXT" });
    return response?.context || null;
  } catch {
    return null;
  }
}

async function initPopup() {
  const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
  activeTab = tabs[0] || null;

  if (!activeTab) {
    contextEl.textContent = "No active tab";
    startBtn.disabled = true;
    return;
  }

  if (!isSupportedHost(activeTab.url || "")) {
    contextEl.textContent = "Open Google Meet, Zoom, or YouTube in this tab.";
    startBtn.disabled = true;
  }

  meetingContext = await readMeetingContext(activeTab.id);
  if (!meetingContext) {
    meetingContext = {
      platform: getPlatformFromUrl(activeTab.url || ""),
      inMeeting: false,
      title: activeTab.title || "Tab recording",
      url: activeTab.url || "",
    };
  }

  const platform = meetingContext?.platform || "unknown";
  const inMeeting = meetingContext?.inMeeting ? "meeting detected" : "tab ready";
  contextEl.textContent = `${platform} | ${inMeeting}`;

  // On YouTube tabs, default mic OFF (cleaner tab-only audio) and template to Lecture Outline.
  if (platform === "youtube") {
    includeMicAudio = false;
    includeMicToggleEl.checked = false;
    if (micNoteEl) {
      micNoteEl.textContent = "Auto-turned off for YouTube to keep tab audio clean.";
    }
    selectedTemplate = "lecture";
    if (templateSelectEl) {
      templateSelectEl.value = "lecture";
    }
  }

  const state = await getBackgroundState();
  setStatusText(state);
}

startBtn.addEventListener("click", async () => {
  if (!activeTab) {
    return;
  }

  if (!hasUploadAuth) {
    statusEl.textContent = "Status: login required | open settings and sign in";
    startBtn.disabled = true;
    return;
  }

  startBtn.disabled = true;

  const payload = {
    tabId: activeTab.id,
    title: (meetingContext?.title || activeTab.title || "Meeting recording").trim(),
    sourceUrl: activeTab.url || "",
    includeMicAudio: Boolean(includeMicToggleEl.checked),
    template: String(templateSelectEl?.value || selectedTemplate || "general"),
  };

  const response = await chrome.runtime.sendMessage({
    type: "START_RECORDING",
    payload,
  });

  if (!response?.ok) {
    statusEl.textContent = `Status: error | ${response?.error || "Could not start"}`;
    startBtn.disabled = false;
    return;
  }

  setStatusText(response.state);
});

stopBtn.addEventListener("click", async () => {
  stopBtn.disabled = true;
  const response = await chrome.runtime.sendMessage({ type: "STOP_RECORDING" });
  if (!response?.ok) {
    statusEl.textContent = `Status: error | ${response?.error || "Could not stop"}`;
  } else {
    setStatusText(response.state);
  }
});

openOptionsBtn.addEventListener("click", () => {
  window.location.href = "options.html";
});

if (loginBtn) {
  loginBtn.addEventListener("click", () => {
    chrome.tabs.create({ url: "http://localhost:3000" });
  });
}

if (signupBtn) {
  signupBtn.addEventListener("click", () => {
    chrome.tabs.create({ url: "http://localhost:3000" });
  });
}

includeMicToggleEl.addEventListener("change", () => {
  saveCapturePrefs().catch((err) => {
    statusEl.textContent = `Status: error | ${err?.message || "Could not save preferences"}`;
  });
});

templateSelectEl?.addEventListener("change", () => {
  saveTemplatePref().catch((err) => {
    statusEl.textContent = `Status: error | ${err?.message || "Could not save template"}`;
  });
});

closePopupBtn.addEventListener("click", () => {
  window.close();
});

chrome.runtime.onMessage.addListener((message) => {
  if (message?.type === "STATE_CHANGED") {
    setStatusText(message.payload);
  }
});

chrome.storage.onChanged.addListener((changes, areaName) => {
  if (areaName !== "sync") {
    return;
  }

  if (changes.extensionKey || changes.authToken) {
    loadAuthState()
      .then(() => setStatusText(currentState))
      .catch(() => {});
  }
});

window.addEventListener("unload", () => {
  stopTimer();
});

Promise.all([loadAuthState(), loadCapturePrefs()])
  .then(() => initPopup())
  .catch((err) => {
    includeMicAudio = true;
    includeMicToggleEl.checked = true;
    statusEl.textContent = `Status: error | ${err?.message || "Init failed"}`;
  });
