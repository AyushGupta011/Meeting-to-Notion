// Listens for authentication success messages from the web frontend
window.addEventListener("message", (event) => {
  // Only accept messages from the same window
  if (event.source !== window) return;

  const data = event.data;
  if (data && data.type === "YUKT_AUTH_SUCCESS" && data.token) {
    console.log("[Yukt] Received Auth Token from website!");
    // Send token to background service worker
    chrome.runtime.sendMessage(
      { type: "auth_success", token: data.token, user: data.user },
      (response) => {
        if (response && response.success) {
          console.log("[Yukt] Auth token saved in extension.");
        }
      }
    );
  }
});
