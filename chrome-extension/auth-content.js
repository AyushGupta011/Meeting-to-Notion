// Listens for authentication success messages from the web frontend
window.addEventListener("message", (event) => {
  // Only accept messages from the same window
  if (event.source !== window) return;

  const data = event.data;
  if (data && data.type === "YUKT_AUTH_SUCCESS" && data.token) {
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

function extractExtensionCallbackParams(anchor) {
  const rawHref = anchor?.getAttribute("href") || "";
  if (!rawHref.startsWith("chrome-extension://")) {
    return null;
  }

  let parsed;
  try {
    parsed = new URL(rawHref);
  } catch {
    return null;
  }

  if (parsed.pathname !== "/options.html") {
    return null;
  }

  const params = parsed.searchParams;
  const authToken = params.get("auth_token");
  const notionToken = params.get("notion_access_token");
  if (!authToken && !notionToken) {
    return null;
  }

  const safeParams = {};
  [
    "auth_token",
    "user_email",
    "user_name",
    "provider",
    "notion_access_token",
    "notion_workspace_id",
    "notion_workspace_name",
  ].forEach((key) => {
    const val = params.get(key);
    if (val !== null && val !== "") {
      safeParams[key] = val;
    }
  });

  return safeParams;
}

function forwardCallbackToExtension(anchor) {
  const safeParams = extractExtensionCallbackParams(anchor);
  if (!safeParams) return false;

  chrome.runtime.sendMessage(
    { type: "OAUTH_CALLBACK_RETURN", params: safeParams },
    () => {
      if (chrome.runtime.lastError) {
        console.warn("[Yukt] Failed to notify extension:", chrome.runtime.lastError.message);
      }
    }
  );
  return true;
}

// Intercept "Return to Extension" button clicks on OAuth callback pages.
// Avoids Chrome MV3 blocking web-to-extension top-level navigation and works
// even if the callback link references a stale extension ID.
document.addEventListener(
  "click",
  (event) => {
    const el = event.target instanceof Element ? event.target : event.target?.parentElement;
    const anchor = el?.closest?.(
      'a[data-yukt-extension-redirect="true"], a[href^="chrome-extension://"]'
    );
    if (!anchor) return;

    if (forwardCallbackToExtension(anchor)) {
      event.preventDefault();
      event.stopPropagation();
    }
  },
  true
);

// Also auto-save auth/Notion credentials as soon as the callback page renders.
function tryAutoCapture() {
  const path = window.location.pathname || "";
  if (!/^\/api\/auth\/(google|notion)\/callback/.test(path)) return;

  const anchor = document.querySelector(
    'a[data-yukt-extension-redirect="true"], a[href^="chrome-extension://"]'
  );
  if (!anchor) return;

  const safeParams = extractExtensionCallbackParams(anchor);
  if (!safeParams) return;

  chrome.runtime.sendMessage({
    type: "OAUTH_CALLBACK_CAPTURE_ONLY",
    params: safeParams,
  });
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", tryAutoCapture, { once: true });
} else {
  tryAutoCapture();
}
