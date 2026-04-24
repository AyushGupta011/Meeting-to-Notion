function detectMeetingState() {
  const host = window.location.hostname;
  const href = window.location.href;

  if (host.includes("meet.google.com")) {
    const inCall = Boolean(
      document.querySelector('[aria-label*="Leave call" i]') ||
      document.querySelector('[aria-label*="End call" i]') ||
      document.querySelector('[data-call-ended="false"]')
    );

    return {
      platform: "google_meet",
      inMeeting: inCall,
      title: document.title || "Google Meet",
      url: href,
    };
  }

  if (host.includes("zoom.us")) {
    const text = document.body ? document.body.innerText : "";
    const inCall = /Leave|End meeting|Mute|Participants/i.test(text);

    return {
      platform: "zoom",
      inMeeting: inCall,
      title: document.title || "Zoom Meeting",
      url: href,
    };
  }

  if (host.includes("youtube.com") || host.includes("youtu.be")) {
    const hasPlayer = Boolean(document.querySelector("video"));
    return {
      platform: "youtube",
      inMeeting: hasPlayer,
      title: document.title || "YouTube",
      url: href,
    };
  }

  return {
    platform: "unknown",
    inMeeting: false,
    title: document.title || "Meeting",
    url: href,
  };
}

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  if (message?.type === "GET_MEETING_CONTEXT") {
    sendResponse({ ok: true, context: detectMeetingState() });
    return true;
  }
  return false;
});
