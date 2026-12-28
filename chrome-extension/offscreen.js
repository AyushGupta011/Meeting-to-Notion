let activeStream = null;
let activeRecordingStream = null;
let activeMicStream = null;
let activeAudioContext = null;
let activeMonitorAudioContext = null;
let activeMonitorElement = null;
let activeRecorder = null;
let chunks = [];
let activeMeetingId = "";
let activeMimeType = "audio/webm";
let pendingStopPromise = null;
let resolvePendingStop = null;
const RECORDING_TIMESLICE_MS = 250;

function cleanupStream() {
  if (activeAudioContext) {
    try {
      activeAudioContext.close();
    } catch {
      // Ignore cleanup errors.
    }
    activeAudioContext = null;
  }

  if (activeMonitorAudioContext) {
    try {
      activeMonitorAudioContext.close();
    } catch {
      // Ignore cleanup errors.
    }
    activeMonitorAudioContext = null;
  }

  if (activeMonitorElement) {
    try {
      activeMonitorElement.pause();
      activeMonitorElement.srcObject = null;
    } catch {
      // Ignore cleanup errors.
    }
    activeMonitorElement = null;
  }

  if (activeMicStream) {
    for (const track of activeMicStream.getTracks()) {
      track.stop();
    }
    activeMicStream = null;
  }

  if (activeRecordingStream) {
    for (const track of activeRecordingStream.getTracks()) {
      track.stop();
    }
    activeRecordingStream = null;
  }

  if (!activeStream) {
    return;
  }

  for (const track of activeStream.getTracks()) {
    track.stop();
  }
  activeStream = null;
}

function monitorTabAudio(tabAudioTracks) {
  if (!tabAudioTracks.length) {
    return;
  }

  // Chrome can suppress local tab playback while tab capture is active.
  // Route captured tab audio back to output so users continue hearing playback.
  const tabAudioStream = new MediaStream(tabAudioTracks);

  const audioEl = document.createElement("audio");
  audioEl.autoplay = true;
  audioEl.muted = false;
  audioEl.playsInline = true;
  audioEl.srcObject = tabAudioStream;
  activeMonitorElement = audioEl;

  audioEl.play().catch(() => {
    try {
      const monitorContext = new AudioContext();
      activeMonitorAudioContext = monitorContext;
      const source = monitorContext.createMediaStreamSource(tabAudioStream);
      source.connect(monitorContext.destination);
      monitorContext.resume().catch(() => {});
    } catch {
      // If monitoring setup fails, recording can still continue.
    }
  });
}

async function sendEvent(payload) {
  await chrome.runtime.sendMessage({
    type: "OFFSCREEN_EVENT",
    payload,
  });
}

async function safeSendEvent(payload) {
  const maxRetries = 3;
  let lastError;
  
  for (let attempt = 1; attempt <= maxRetries; attempt++) {
    try {
      await sendEvent(payload);
      return; // Success
    } catch (error) {
      lastError = error;
      console.warn(`Failed to send event (attempt ${attempt}/${maxRetries}):`, payload.event, error);
      
      // Wait before retrying (except on last attempt)
      if (attempt < maxRetries) {
        await new Promise(resolve => setTimeout(resolve, 500 * attempt));
      }
    }
  }
  
  // Log final error but don't block
  console.error(`Failed to send event after ${maxRetries} attempts:`, payload.event, lastError);
}

async function uploadBlob({ blob, apiBaseUrl, extensionKey, authToken, title, sourceUrl, meetingId, template, notionAccessToken, notionMeetingsDbId, notionTasksDbId }) {
  const form = new FormData();
  form.append("file", blob, `${meetingId}.webm`);
  form.append("title", title || "Meeting recording");
  form.append("meeting_id", meetingId);
  form.append("source_url", sourceUrl || "");
  form.append("template", template || "general");

  const headers = {};
  if (extensionKey) {
    headers["X-Extension-Key"] = extensionKey;
  }
  if (authToken) {
    headers.Authorization = `Bearer ${authToken}`;
  }
  
  // Notion credentials are now managed server-side (fetched from user's DB record).
  // No need to send them from the extension.

  const response = await fetch(`${apiBaseUrl}/api/extension/upload`, {
    method: "POST",
    headers,
    body: form,
  });

  if (!response.ok) {
    const text = await response.text();
    throw new Error(`Upload failed (${response.status}): ${text}`);
  }

  const json = await response.json();
  return {
    backendStatus: json.status || "queued",
    meetingId: json.meeting_id || meetingId,
  };
}

function buildMediaConstraints(streamId) {
  return {
    audio: {
      mandatory: {
        chromeMediaSource: "tab",
        chromeMediaSourceId: streamId,
      },
    },
    video: {
      mandatory: {
        chromeMediaSource: "tab",
        chromeMediaSourceId: streamId,
      },
    },
  };
}

async function tryGetMicrophoneStream(includeMicAudio, preferredMicDeviceId) {
  if (!includeMicAudio) {
    return null;
  }

  try {
    const audioConstraint = {
      echoCancellation: true,
      noiseSuppression: true,
    };

    if (preferredMicDeviceId) {
      audioConstraint.deviceId = { exact: preferredMicDeviceId };
    }

    const stream = await navigator.mediaDevices.getUserMedia({
      audio: audioConstraint,
      video: false,
    });
    return stream;
  } catch {
    return null;
  }
}

function buildMixedRecordingStream(tabAudioTracks, micAudioTracks) {
  const allTracks = [...tabAudioTracks, ...micAudioTracks];
  if (!allTracks.length) {
    throw new Error("No audio tracks available to record.");
  }

  if (allTracks.length === 1) {
    return new MediaStream(allTracks);
  }

  const audioContext = new AudioContext();
  activeAudioContext = audioContext;
  const destination = audioContext.createMediaStreamDestination();

  if (tabAudioTracks.length) {
    const tabAudioStream = new MediaStream(tabAudioTracks);
    const tabSource = audioContext.createMediaStreamSource(tabAudioStream);
    tabSource.connect(destination);
  }

  if (micAudioTracks.length) {
    const micAudioStream = new MediaStream(micAudioTracks);
    const micSource = audioContext.createMediaStreamSource(micAudioStream);
    micSource.connect(destination);
  }

  return destination.stream;
}

function selectPreferredMimeType(preferredType) {
  if (typeof MediaRecorder === "undefined") {
    throw new Error("MediaRecorder is not available in offscreen context.");
  }

  const candidates = [
    preferredType,
    "audio/webm;codecs=opus",
    "audio/webm",
    "video/webm;codecs=vp8,opus",
    "video/webm",
    "",
  ].filter((value, index, arr) => Boolean(value) && arr.indexOf(value) === index);

  for (const type of candidates) {
    if (type === "" || MediaRecorder.isTypeSupported(type)) {
      return type;
    }
  }

  return "";
}

async function startOffscreenRecording(payload) {
  if (activeRecorder && activeRecorder.state === "recording") {
    throw new Error("A recording is already active.");
  }

  chunks = [];
  activeMeetingId = payload.meetingId;

  activeStream = await navigator.mediaDevices.getUserMedia(buildMediaConstraints(payload.streamId));
  const audioTracks = activeStream.getAudioTracks();
  monitorTabAudio(audioTracks);
  activeMicStream = await tryGetMicrophoneStream(
    payload.includeMicAudio,
    payload.preferredMicDeviceId,
  );
  const micTracks = activeMicStream ? activeMicStream.getAudioTracks() : [];

  // Record audio-only stream; mix tab + mic when both exist.
  activeRecordingStream = buildMixedRecordingStream(audioTracks, micTracks);

  activeMimeType = selectPreferredMimeType(payload.mimeType);

  let recorder;
  if (activeMimeType) {
    try {
      recorder = new MediaRecorder(activeRecordingStream, { mimeType: activeMimeType });
    } catch {
      activeMimeType = "";
    }
  }

  if (!recorder) {
    recorder = new MediaRecorder(activeRecordingStream);
  }

  activeRecorder = recorder;

  activeRecorder.ondataavailable = (event) => {
    if (event.data && event.data.size > 0) {
      chunks.push(event.data);
    }
  };

  activeRecorder.onstop = async () => {
    try {
      await safeSendEvent({ event: "uploading" });
      if (chunks.length === 0) {
        await new Promise((resolve) => setTimeout(resolve, 300));
      }

      if (chunks.length === 0) {
        throw new Error("Recording captured no audio. Check tab audio permissions and try again.");
      }

      const blob = new Blob(chunks, { type: activeMimeType || "audio/webm" });
      const upload = await uploadBlob({
        blob,
        apiBaseUrl: payload.apiBaseUrl,
        extensionKey: payload.extensionKey,
        authToken: payload.authToken,
        title: payload.title,
        sourceUrl: payload.sourceUrl,
        meetingId: payload.meetingId,
        template: payload.template || "general",
        notionAccessToken: payload.notionAccessToken,
        notionMeetingsDbId: payload.notionMeetingsDbId,
        notionTasksDbId: payload.notionTasksDbId,
      });

      await safeSendEvent({
        event: "uploaded",
        backendStatus: upload.backendStatus,
        meetingId: upload.meetingId,
      });
    } catch (error) {
      await safeSendEvent({
        event: "error",
        message: error instanceof Error ? error.message : "Upload failed",
      });
    } finally {
      cleanupStream();
      activeRecorder = null;
      chunks = [];
      activeMeetingId = "";
      if (resolvePendingStop) {
        resolvePendingStop();
        resolvePendingStop = null;
      }
      pendingStopPromise = null;
    }
  };

  try {
    activeRecorder.start(RECORDING_TIMESLICE_MS);
  } catch (error) {
    cleanupStream();
    activeRecorder = null;
    throw new Error(error instanceof Error ? error.message : "Failed to start MediaRecorder");
  }
  await safeSendEvent({ event: "recording_started", meetingId: activeMeetingId });
}

async function stopOffscreenRecording() {
  if (!activeRecorder || activeRecorder.state !== "recording") {
    return;
  }

  if (!pendingStopPromise) {
    pendingStopPromise = new Promise((resolve) => {
      resolvePendingStop = resolve;
    });
  }

  try {
    activeRecorder.requestData();
  } catch {
    // Some recorder implementations can throw here; safe to continue to stop.
  }
  activeRecorder.stop();
  await pendingStopPromise;
}

async function resetOffscreenRecording() {
  try {
    if (activeRecorder && activeRecorder.state === "recording") {
      activeRecorder.stop();
    }
  } catch {
    // Ignore and continue cleanup.
  }

  activeRecorder = null;
  chunks = [];
  activeMeetingId = "";
  activeMimeType = "audio/webm";
  cleanupStream()
}

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  if (message?.type === "OFFSCREEN_START") {
    startOffscreenRecording(message.payload)
      .then(() => sendResponse({ ok: true }))
      .catch((error) => {
        sendResponse({
          ok: false,
          error: error instanceof Error ? error.message : "Failed to start recording",
        });
      });
    return true;
  }

  if (message?.type === "OFFSCREEN_STOP") {
    stopOffscreenRecording()
      .then(() => sendResponse({ ok: true }))
      .catch((error) => {
        sendResponse({
          ok: false,
          error: error instanceof Error ? error.message : "Failed to stop recording",
        });
      });
    return true;
  }

  if (message?.type === "OFFSCREEN_RESET") {
    resetOffscreenRecording()
      .then(() => sendResponse({ ok: true }))
      .catch((error) => {
        sendResponse({
          ok: false,
          error: error instanceof Error ? error.message : "Failed to reset recording state",
        });
      });
    return true;
  }

  return false;
});
