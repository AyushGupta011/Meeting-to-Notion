const apiBaseInput = document.getElementById("api-base");
const extensionKeyInput = document.getElementById("extension-key");
const micSourceSelect = document.getElementById("mic-source");
const notifyToggle = document.getElementById("notify-toggle");
const includeMicToggle = document.getElementById("include-mic-toggle");
const authStateEl = document.getElementById("auth-state");
const authFormEl = document.getElementById("auth-form");
const authNameInput = document.getElementById("auth-name");
const authEmailInput = document.getElementById("auth-email");
const authPasswordInput = document.getElementById("auth-password");
const signupBtn = document.getElementById("signup-btn");
const loginBtn = document.getElementById("login-btn");
const googleLoginBtn = document.getElementById("google-login-btn");
const subscriptionPanelEl = document.getElementById("subscription-panel");
const subscriptionPlanSelect = document.getElementById("subscription-plan");
const paymentMethodInput = document.getElementById("payment-method");
const updateSubscriptionBtn = document.getElementById("update-subscription-btn");

const connectNotionBtn = document.getElementById("connect-notion-btn");
const connectGoogleBtn = document.getElementById("connect-google-btn");
const connectZoomBtn = document.getElementById("connect-zoom-btn");

const backBtn = document.getElementById("back-btn");
const logoutBtn = document.getElementById("logout-btn");
const editableSettingsEl = document.getElementById("editable-settings");
const saveButton = document.getElementById("save");
const statusEl = document.getElementById("status");
const notionApiKeyInput = document.getElementById("notion-api-key");
const notionMeetingsDbInput = document.getElementById("notion-meetings-db");
const notionTasksDbInput = document.getElementById("notion-tasks-db");

const DEFAULT_PLAN_DISPLAY = {
  free: { price_label: "₹0", notes_label: "3 notes/week" },
  weekly: { price_label: "Shown at checkout", notes_label: "14 notes/week" },
  monthly: { price_label: "Shown at checkout", notes_label: "80 notes/month" },
  yearly: { price_label: "Shown at checkout", notes_label: "Unlimited/year" },
};

function isProductionApiBaseUrl(apiBaseUrl) {
  try {
    const parsed = new URL(apiBaseUrl);
    const host = parsed.hostname.toLowerCase();
    const isLocalHost = host === "localhost" || host === "127.0.0.1";
    return parsed.protocol === "https:" && !isLocalHost;
  } catch {
    return false;
  }
}

function normalizeApiBase(apiBaseUrl) {
  return String(apiBaseUrl || "").trim().replace(/\/$/, "");
}

function formatNotesLimit(limit) {
  return limit === null || limit === undefined ? "unlimited" : String(limit);
}

function updatePaymentMethodState() {
  const isFreePlan = String(subscriptionPlanSelect?.value || "free") === "free";
  if (!paymentMethodInput) {
    return;
  }
  paymentMethodInput.disabled = true;
  paymentMethodInput.value = isFreePlan ? "Not required for free plan" : "Handled securely by Razorpay Checkout";
}

function applyPlanOptionLabels(planDisplay) {
  if (!subscriptionPlanSelect) {
    return;
  }

  for (const option of subscriptionPlanSelect.options) {
    const planKey = String(option.value || "").trim();
    const display = planDisplay[planKey] || DEFAULT_PLAN_DISPLAY[planKey];
    if (!display) {
      continue;
    }

    const title = planKey.charAt(0).toUpperCase() + planKey.slice(1);
    option.textContent = `${title} (${display.notes_label}) - ${display.price_label}`;
  }
}

async function loadSubscriptionPricing(apiBaseUrl) {
  const normalizedBase = normalizeApiBase(apiBaseUrl);
  if (!normalizedBase) {
    applyPlanOptionLabels(DEFAULT_PLAN_DISPLAY);
    return;
  }

  try {
    const response = await fetch(`${normalizedBase}/api/billing/plans`);
    if (!response.ok) {
      applyPlanOptionLabels(DEFAULT_PLAN_DISPLAY);
      return;
    }

    const json = await response.json().catch(() => ({}));
    const plans = json?.plans && typeof json.plans === "object" ? json.plans : {};
    applyPlanOptionLabels({
      ...DEFAULT_PLAN_DISPLAY,
      ...plans,
    });
  } catch {
    applyPlanOptionLabels(DEFAULT_PLAN_DISPLAY);
  }
}

async function saveAuthSession(accessToken, user) {
  await chrome.storage.sync.set({
    authToken: accessToken,
    authUser: user || null,
  });
}

async function refreshAuthProfile() {
  const values = await chrome.storage.sync.get({
    apiBaseUrl: "http://localhost:8000",
    authToken: "",
  });
  const apiBaseUrl = normalizeApiBase(values.apiBaseUrl);
  const token = String(values.authToken || "").trim();

  if (!apiBaseUrl || !token) {
    return;
  }

  const response = await fetch(`${apiBaseUrl}/api/auth/me`, {
    headers: {
      Authorization: `Bearer ${token}`,
    },
  });

  if (!response.ok) {
    return;
  }

  const user = await response.json().catch(() => null);
  if (user) {
    await saveAuthSession(token, user);
  }
}

function cleanAuthRedirectParams() {
  const current = new URL(window.location.href);
  ["auth_token", "user_email", "user_name", "provider", "billing_session_id", "billing_status", "notion_access_token", "notion_workspace_id", "notion_workspace_name"].forEach((key) => {
    current.searchParams.delete(key);
  });
  const next = `${current.pathname}${current.search ? `?${current.searchParams.toString()}` : ""}`;
  window.history.replaceState({}, "", next || "options.html");
}

async function captureBillingRedirectIfPresent() {
  const params = new URLSearchParams(window.location.search);
  const billingStatus = params.get("billing_status");
  const billingSessionId = params.get("billing_session_id");
  if (!billingStatus) {
    return;
  }

  if (billingStatus === "cancelled") {
    statusEl.textContent = "Payment cancelled.";
    cleanAuthRedirectParams();
    return;
  }

  if (billingStatus !== "success" || !billingSessionId) {
    statusEl.textContent = "Billing redirect was incomplete.";
    cleanAuthRedirectParams();
    return;
  }

  const values = await chrome.storage.sync.get({
    apiBaseUrl: "http://localhost:8000",
    authToken: "",
  });
  const apiBaseUrl = normalizeApiBase(values.apiBaseUrl);
  const authToken = String(values.authToken || "").trim();

  if (!authToken || !apiBaseUrl) {
    statusEl.textContent = "Payment succeeded but auth session is missing. Please log in again.";
    cleanAuthRedirectParams();
    return;
  }

  const response = await fetch(`${apiBaseUrl}/api/billing/confirm`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${authToken}`,
    },
    body: JSON.stringify({ session_id: billingSessionId }),
  });

  const json = await response.json().catch(() => ({}));
  if (!response.ok) {
    statusEl.textContent = json?.detail || "Payment confirmation failed.";
    cleanAuthRedirectParams();
    return;
  }

  await saveAuthSession(authToken, json);
  statusEl.textContent = `Payment successful. ${json.subscription_plan} plan is active.`;
  cleanAuthRedirectParams();
}

async function captureAuthRedirectIfPresent() {
  const params = new URLSearchParams(window.location.search);
  const authToken = params.get("auth_token");
  if (!authToken) {
    return;
  }

  const email = params.get("user_email") || "";
  const fullName = params.get("user_name") || "";
  const provider = params.get("provider") || "google";

  await chrome.storage.sync.set({
    authToken,
    authUser: {
      email,
      full_name: fullName,
      provider,
      subscription_plan: "free",
      notes_used_in_period: 0,
      notes_limit: 3,
    },
  });

  await refreshAuthProfile();
  cleanAuthRedirectParams();
  statusEl.textContent = "Logged in with Google.";
}

async function captureNotionAuthRedirectIfPresent() {
  const params = new URLSearchParams(window.location.search);
  const notionAccessToken = params.get("notion_access_token");
  if (!notionAccessToken) {
    return;
  }

  const notionWorkspaceId = params.get("notion_workspace_id");
  const notionWorkspaceName = params.get("notion_workspace_name");

  await chrome.storage.local.set({
    notionApiKey: notionAccessToken,
    notionAuthToken: notionAccessToken,
    notionAccessToken: notionAccessToken,
    notionWorkspaceId: notionWorkspaceId || "",
    notionWorkspaceName: notionWorkspaceName || "",
  });

  await saveNotionSettingsOnly();
  cleanAuthRedirectParams();
  connectNotionBtn.textContent = "Connected";
  const workspace = notionWorkspaceName ? ` (${notionWorkspaceName})` : "";
  statusEl.textContent = `Notion connected${workspace}. Enter your meetings and tasks database IDs, then save settings.`;
}

async function renderAuthState() {
  const values = await chrome.storage.sync.get({ authToken: "", authUser: null });
  const token = String(values.authToken || "").trim();
  const user = values.authUser || null;

  if (!token) {
    authStateEl.textContent = "Not logged in";
    authFormEl.classList.remove("hidden");
    subscriptionPanelEl.classList.add("hidden");
    return;
  }

  const email = user?.email || "user";
  const provider = user?.provider || "manual";
  const plan = user?.subscription_plan || "free";
  const used = Number(user?.notes_used_in_period || 0);
  const limit = formatNotesLimit(user?.notes_limit);
  authStateEl.textContent = `Logged in as ${email} (${provider}) | plan: ${plan} | used: ${used}/${limit}`;
  authFormEl.classList.add("hidden");
  // subscriptionPanelEl.classList.remove("hidden"); // Temporarily hidden for free-for-all mode

  subscriptionPlanSelect.value = plan;
  paymentMethodInput.value = user?.payment_method || "";
  updatePaymentMethodState();
}

async function runManualAuth(mode) {
  const apiBaseUrl = normalizeApiBase(apiBaseInput.value);
  const email = String(authEmailInput.value || "").trim();
  const password = String(authPasswordInput.value || "").trim();
  const fullName = String(authNameInput.value || "").trim();

  if (!apiBaseUrl) {
    statusEl.textContent = "API Base URL is required.";
    return;
  }

  if (!email || !password) {
    statusEl.textContent = "Email and password are required.";
    return;
  }

  const endpoint = mode === "signup" ? "/api/auth/signup" : "/api/auth/login";
  const payload = { email, password, full_name: fullName };

  const response = await fetch(`${apiBaseUrl}${endpoint}`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify(payload),
  });

  const json = await response.json().catch(() => ({}));
  if (!response.ok) {
    statusEl.textContent = json?.detail || "Authentication failed.";
    return;
  }

  await saveAuthSession(json.access_token, json.user || null);

  authPasswordInput.value = "";
  statusEl.textContent = mode === "signup" ? "Account created and logged in." : "Logged in.";
  await refreshAuthProfile();
  await renderAuthState();
}

async function startGoogleLogin() {
  const apiBaseUrl = normalizeApiBase(apiBaseInput.value);
  if (!apiBaseUrl) {
    statusEl.textContent = "API Base URL is required.";
    return;
  }

  const redirectTo = chrome.runtime.getURL("options.html");
  const startUrl = `${apiBaseUrl}/api/auth/google/start?redirect_to=${encodeURIComponent(redirectTo)}`;
  await chrome.tabs.create({ url: startUrl });
  statusEl.textContent = "Google sign-in opened in a new tab. Complete sign-in to continue.";
}

function applyMode(values) {
  const apiBaseUrl = normalizeApiBase(values.apiBaseUrl);
  const productionMode = isProductionApiBaseUrl(apiBaseUrl);

  if (productionMode) {
    editableSettingsEl.classList.add("hidden");
    return;
  }

  editableSettingsEl.classList.remove("hidden");
}

function updateIntegrationButtons(localValues = {}) {
  const hasNotionCreds = Boolean(
    String(localValues.notionApiKey || "").trim() ||
    String(localValues.notionAuthToken || "").trim() ||
    String(localValues.notionAuthCode || "").trim(),
  );
  if (connectNotionBtn) {
    connectNotionBtn.textContent = hasNotionCreds ? "Connected" : "Connect";
  }

  const hasGoogleCreds = Boolean(String(localValues.googleAuthToken || "").trim());
  if (connectGoogleBtn) {
    connectGoogleBtn.textContent = hasGoogleCreds ? "Connected" : "Connect";
  }

  const hasZoomCreds = Boolean(String(localValues.zoomAuthCode || "").trim());
  if (connectZoomBtn) {
    connectZoomBtn.textContent = hasZoomCreds ? "Connected" : "Connect";
  }
}

function getNotionInputValues() {
  return {
    notionApiKey: notionApiKeyInput ? notionApiKeyInput.value.trim() : "",
    notionMeetingsDbId: notionMeetingsDbInput ? notionMeetingsDbInput.value.trim() : "",
    notionTasksDbId: notionTasksDbInput ? notionTasksDbInput.value.trim() : "",
  };
}

async function saveNotionSettingsOnly() {
  const notionValues = getNotionInputValues();
  // Keep local as primary, with sync as a fallback copy across extension contexts.
  await chrome.storage.local.set(notionValues);
  await chrome.storage.sync.set({
    notionMeetingsDbId: notionValues.notionMeetingsDbId,
    notionTasksDbId: notionValues.notionTasksDbId,
  });
  updateIntegrationButtons(notionValues);
}

async function loadSavedNotionCredentials() {
  try {
    const values = await chrome.storage.sync.get({ authToken: "", apiBaseUrl: "" });
    const authToken = String(values.authToken || "").trim();
    const apiBaseUrl = normalizeApiBase(values.apiBaseUrl || "");

    if (!authToken || !apiBaseUrl) {
      return; // User not logged in or no API configured
    }

    const response = await fetch(`${apiBaseUrl}/api/auth/notion/credentials`, {
      headers: {
        "Authorization": `Bearer ${authToken}`,
      },
    });

    if (response.ok) {
      const credentials = await response.json();
      if (credentials.is_connected) {
        // Save to local storage for extension use
        await chrome.storage.local.set({
          notionAccessToken: credentials.notion_access_token,
          notionWorkspaceId: credentials.notion_workspace_id,
          notionWorkspaceName: credentials.notion_workspace_name,
        });

        connectNotionBtn.textContent = "Connected";
        const workspace = credentials.notion_workspace_name ? ` (${credentials.notion_workspace_name})` : "";
        statusEl.textContent = `Notion connected${workspace}.`;
        
        // Load available databases and show selector
        await loadNotionDatabases(apiBaseUrl, authToken);
      }
    }
  } catch (err) {
    console.debug("Could not load saved Notion credentials:", err);
    // Silently fail - not critical
  }
}

async function loadNotionDatabases(apiBaseUrl, authToken) {
  try {
    const dbSelectorEl = document.getElementById("notion-db-selector");
    const meetingsSelectEl = document.getElementById("notion-meetings-db-select");
    const tasksSelectEl = document.getElementById("notion-tasks-db-select");
    
    if (!meetingsSelectEl || !tasksSelectEl) return;
    
    // Show selector
    if (dbSelectorEl) dbSelectorEl.style.display = "block";
    
    const response = await fetch(`${apiBaseUrl}/api/auth/notion/databases`, {
      headers: {
        "Authorization": `Bearer ${authToken}`,
      },
    });

    if (!response.ok) {
      console.debug("Could not fetch Notion databases:", response.status);
      return;
    }

    const data = await response.json();
    const databases = data.databases || [];
    
    if (databases.length === 0) {
      meetingsSelectEl.innerHTML = '<option value="">No databases found</option>';
      tasksSelectEl.innerHTML = '<option value="">No databases found</option>';
      return;
    }

    // Populate both selects
    const options = databases.map(db => 
      `<option value="${db.id}">${db.icon || '📄'} ${db.title}</option>`
    ).join('');
    
    meetingsSelectEl.innerHTML = `<option value="">Select meetings database...</option>${options}`;
    tasksSelectEl.innerHTML = `<option value="">Select tasks database...</option>${options}`;
    
    // Load saved selections if available
    const saved = await chrome.storage.sync.get({
      notionMeetingsDbId: "",
      notionTasksDbId: "",
    });
    
    if (saved.notionMeetingsDbId) meetingsSelectEl.value = saved.notionMeetingsDbId;
    if (saved.notionTasksDbId) tasksSelectEl.value = saved.notionTasksDbId;
  } catch (err) {
    console.debug("Error loading Notion databases:", err);
  }
}

async function loadSettings() {
  const values = await chrome.storage.sync.get({
    apiBaseUrl: "http://localhost:8000",
    extensionKey: "",
    includeMicAudio: true,
    notificationsEnabled: true,
    preferredMicDeviceId: "default",
  });

  const localValues = await chrome.storage.local.get({
    notionApiKey: "",
    notionAuthToken: "",
    notionAuthCode: "",
    notionMeetingsDbId: "",
    notionTasksDbId: "",
    googleAuthToken: "",
    zoomAuthCode: "",
  });

  const syncNotionValues = await chrome.storage.sync.get({
    notionApiKey: "",
    notionMeetingsDbId: "",
    notionTasksDbId: "",
  });

  const mergedNotionValues = {
    notionApiKey: String(localValues.notionApiKey || syncNotionValues.notionApiKey || ""),
    notionMeetingsDbId: String(localValues.notionMeetingsDbId || syncNotionValues.notionMeetingsDbId || ""),
    notionTasksDbId: String(localValues.notionTasksDbId || syncNotionValues.notionTasksDbId || ""),
  };

  if (notionApiKeyInput) notionApiKeyInput.value = mergedNotionValues.notionApiKey;
  if (notionMeetingsDbInput) notionMeetingsDbInput.value = mergedNotionValues.notionMeetingsDbId;
  if (notionTasksDbInput) notionTasksDbInput.value = mergedNotionValues.notionTasksDbId;
  updateIntegrationButtons({
    ...localValues,
    ...mergedNotionValues,
  });

  const apiBaseUrl = normalizeApiBase(values.apiBaseUrl);
  apiBaseInput.value = apiBaseUrl;
  await loadSubscriptionPricing(apiBaseUrl);
  extensionKeyInput.value = values.extensionKey;
  includeMicToggle.checked = Boolean(values.includeMicAudio);
  notifyToggle.checked = Boolean(values.notificationsEnabled);
  applyMode({ apiBaseUrl });

  await loadMicrophoneDevices(values.preferredMicDeviceId || "default");
  await refreshAuthProfile();
  await renderAuthState();
}

async function updateSubscription() {
  const values = await chrome.storage.sync.get({
    apiBaseUrl: "http://localhost:8000",
    authToken: "",
  });
  const apiBaseUrl = normalizeApiBase(values.apiBaseUrl);
  const token = String(values.authToken || "").trim();

  if (!apiBaseUrl || !token) {
    statusEl.textContent = "You need to be logged in to update your subscription.";
    return;
  }

  const plan = String(subscriptionPlanSelect.value || "free");

  if (plan === "free") {
    const response = await fetch(`${apiBaseUrl}/api/auth/subscribe`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify({ plan: "free" }),
    });

    const json = await response.json().catch(() => ({}));
    if (!response.ok) {
      statusEl.textContent = json?.detail || "Could not switch to free plan.";
      return;
    }

    await saveAuthSession(token, json);
    await renderAuthState();
    statusEl.textContent = "Switched to free plan.";
    return;
  }

  const redirectTo = chrome.runtime.getURL("options.html");
  const checkoutResponse = await fetch(`${apiBaseUrl}/api/billing/checkout-session`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
    body: JSON.stringify({
      plan,
      redirect_to: redirectTo,
    }),
  });

  const checkoutJson = await checkoutResponse.json().catch(() => ({}));
  if (!checkoutResponse.ok) {
    statusEl.textContent = checkoutJson?.detail || "Could not start Razorpay checkout.";
    return;
  }

  const checkoutUrl = String(checkoutJson.checkout_url || "").trim();
  if (!checkoutUrl) {
    statusEl.textContent = "Razorpay checkout URL missing from server response.";
    return;
  }

  statusEl.textContent = "Opening secure Razorpay checkout...";
  await chrome.tabs.create({ url: checkoutUrl });
}

async function loadMicrophoneDevices(selectedDeviceId) {
  micSourceSelect.innerHTML = "";

  const defaultOption = document.createElement("option");
  defaultOption.value = "default";
  defaultOption.textContent = "Default Microphone";
  micSourceSelect.appendChild(defaultOption);

  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true, video: false });
    for (const track of stream.getTracks()) {
      track.stop();
    }

    const devices = await navigator.mediaDevices.enumerateDevices();
    const mics = devices.filter((d) => d.kind === "audioinput");
    for (const mic of mics) {
      const option = document.createElement("option");
      option.value = mic.deviceId;
      option.textContent = mic.label || "Microphone";
      micSourceSelect.appendChild(option);
    }
  } catch {
    statusEl.textContent = "Microphone permission not granted. Using default source.";
  }

  const hasPreferred = Array.from(micSourceSelect.options).some((o) => o.value === selectedDeviceId);
  micSourceSelect.value = hasPreferred ? selectedDeviceId : "default";
}

async function saveSettings() {
  const apiBaseUrl = normalizeApiBase(apiBaseInput.value);
  const extensionKey = String(extensionKeyInput.value || "").trim();
  const includeMicAudio = includeMicToggle.checked;
  const notificationsEnabled = notifyToggle.checked;
  const preferredMicDeviceId = micSourceSelect.value || "default";

  if (!apiBaseUrl) {
    statusEl.textContent = "API Base URL is required.";
    return;
  }

  await saveNotionSettingsOnly();

  await chrome.storage.sync.set({
    apiBaseUrl,
    extensionKey,
    includeMicAudio,
    notificationsEnabled,
    preferredMicDeviceId,
  });
  applyMode({ apiBaseUrl });
  statusEl.textContent = isProductionApiBaseUrl(apiBaseUrl)
    ? "Settings saved. Managed mode enabled."
    : "Settings saved.";
}

async function saveCapturePrefsOnly() {
  await chrome.storage.sync.set({
    includeMicAudio: includeMicToggle.checked,
    notificationsEnabled: notifyToggle.checked,
    preferredMicDeviceId: micSourceSelect.value || "default",
  });
}

saveButton.addEventListener("click", () => {
  saveSettings().catch((err) => {
    statusEl.textContent = `Failed to save: ${err?.message || "unknown error"}`;
  });
});

backBtn.addEventListener("click", () => {
  if (window.history.length > 1) {
    window.history.back();
    return;
  }

  window.location.href = "popup.html";
});

logoutBtn.addEventListener("click", async () => {
  await chrome.storage.sync.set({
    extensionKey: "",
    authToken: "",
    authUser: null,
  });
  extensionKeyInput.value = "";
  authPasswordInput.value = "";
  statusEl.textContent = "Logged out.";
  await renderAuthState();
});

subscriptionPlanSelect?.addEventListener("change", () => {
  updatePaymentMethodState();
});

updateSubscriptionBtn?.addEventListener("click", () => {
  updateSubscription().catch((err) => {
    statusEl.textContent = err?.message || "Could not update subscription";
  });
});

signupBtn.addEventListener("click", () => {
  runManualAuth("signup").catch((err) => {
    statusEl.textContent = err?.message || "Could not sign up";
  });
});

loginBtn.addEventListener("click", () => {
  runManualAuth("login").catch((err) => {
    statusEl.textContent = err?.message || "Could not log in";
  });
});

googleLoginBtn.addEventListener("click", () => {
  startGoogleLogin().catch((err) => {
    statusEl.textContent = err?.message || "Could not start Google login";
  });
});

// OAuth Client configurations
// These are the Developer Client IDs used by the extension to trigger the Login popups. 
// Do NOT ask end-users to provide these. Replace "YOUR_..._HERE" with your actual OAuth Client IDs.
const OAUTH_CLIENTS = {
  notion: {
    clientId: "347d872b-594c-81b2-9c4a-00378b39a294",
    authUrl: "https://api.notion.com/v1/oauth/authorize",
  },
  zoom: {
    clientId: "YOUR_ZOOM_CLIENT_ID_HERE",
    authUrl: "https://zoom.us/oauth/authorize",
  },
  google: {
    clientId: "630553151836-rrqv4ke424m0p2v9skcv93milquft87m.apps.googleusercontent.com",
    authUrl: "https://accounts.google.com/o/oauth2/auth",
  },
};

const REDIRECT_URL = typeof chrome.identity !== 'undefined' ? chrome.identity.getRedirectURL() : "";

connectNotionBtn?.addEventListener("click", async () => {
  try {
    const apiBaseUrl = normalizeApiBase(apiBaseInput.value);
    if (!apiBaseUrl) {
      statusEl.textContent = "API Base URL is required.";
      return;
    }

    const values = await chrome.storage.sync.get({ authToken: "" });
    const authToken = String(values.authToken || "").trim();
    
    if (!authToken) {
      statusEl.textContent = "You must be logged in to connect Notion. Please sign in first.";
      return;
    }

    connectNotionBtn.textContent = "Connecting...";
    const redirectTo = chrome.runtime.getURL("options.html");
    const startUrl = `${apiBaseUrl}/api/auth/notion/start?redirect_to=${encodeURIComponent(redirectTo)}`;
    
    // Note: The auth token will be passed as a Bearer token by the extension via webRequest API
    // This is handled by making the API call through a fetch with Authorization header
    // For now, we'll open the tab which will handle the OAuth flow
    await chrome.tabs.create({ url: startUrl });
    statusEl.textContent = "Notion sign-in opened in a new tab. Complete auth to continue.";
  } catch (err) {
    connectNotionBtn.textContent = "Connect";
    alert(`Notion connection failed: ${err.message}`);
    statusEl.textContent = `Notion connection failed: ${err.message}`;
  }
});

connectGoogleBtn?.addEventListener("click", async () => {
  try {
    const clientId = OAUTH_CLIENTS.google.clientId;
    if (!clientId || clientId.includes("YOUR_")) {
      alert("Developer Setup Required: Please hardcode your Google Client ID in options.js first.");
      return;
    }

    const state = Math.random().toString(36).substring(2);
    const authUrl = `${OAUTH_CLIENTS.google.authUrl}?client_id=${clientId}&response_type=token&redirect_uri=${encodeURIComponent(REDIRECT_URL)}&scope=email%20profile%20https://www.googleapis.com/auth/calendar.readonly&state=${state}`;

    connectGoogleBtn.textContent = "Connecting...";
    const redirectUrl = await chrome.identity.launchWebAuthFlow({
      url: authUrl,
      interactive: true,
    });

    if (chrome.runtime.lastError || !redirectUrl) {
      throw new Error(chrome.runtime.lastError?.message || "Auth flow failed");
    }

    const params = new URL(redirectUrl.replace("#", "?")).searchParams;
    const token = params.get("access_token");

    if (token) {
      await chrome.storage.local.set({ googleAuthToken: token });
      connectGoogleBtn.textContent = "Connected";
      statusEl.textContent = "Successfully connected to Google!";
    }
  } catch (err) {
    connectGoogleBtn.textContent = "Connect";
    alert(`Google connection failed: ${err.message}`);
    statusEl.textContent = `Google connection failed: ${err.message}`;
  }
});

connectZoomBtn?.addEventListener("click", async () => {
  try {
    const clientId = OAUTH_CLIENTS.zoom.clientId;
    if (!clientId || clientId.includes("YOUR_")) {
      alert("Developer Setup Required: Please hardcode your Zoom Client ID in options.js first.");
      return;
    }

    const state = Math.random().toString(36).substring(2);
    const authUrl = `${OAUTH_CLIENTS.zoom.authUrl}?response_type=code&client_id=${clientId}&redirect_uri=${encodeURIComponent(REDIRECT_URL)}&state=${state}`;

    connectZoomBtn.textContent = "Connecting...";
    const redirectUrl = await chrome.identity.launchWebAuthFlow({
      url: authUrl,
      interactive: true,
    });

    if (chrome.runtime.lastError || !redirectUrl) {
      throw new Error(chrome.runtime.lastError?.message || "Auth flow failed");
    }

    const params = new URL(redirectUrl).searchParams;
    const code = params.get("code");

    if (code) {
      await chrome.storage.local.set({ zoomAuthCode: code });
      connectZoomBtn.textContent = "Connected";
      statusEl.textContent = "Successfully connected to Zoom!";
    }
  } catch (err) {
    connectZoomBtn.textContent = "Connect";
    alert(`Zoom connection failed: ${err.message}`);
    statusEl.textContent = `Zoom connection failed: ${err.message}`;
  }
});

// Save Notion database selection
document.getElementById("save-notion-dbs-btn")?.addEventListener("click", async () => {
  try {
    const meetingsDbId = document.getElementById("notion-meetings-db-select")?.value || "";
    const tasksDbId = document.getElementById("notion-tasks-db-select")?.value || "";
    
    if (!meetingsDbId || !tasksDbId) {
      statusEl.textContent = "Please select both meetings and tasks databases.";
      return;
    }

    // Save to sync storage
    await chrome.storage.sync.set({
      notionMeetingsDbId: meetingsDbId,
      notionTasksDbId: tasksDbId,
    });

    // Also save to manual input fields for consistency
    await chrome.storage.sync.set({
      notionValues: {
        notionMeetingsDbId: meetingsDbId,
        notionTasksDbId: tasksDbId,
      },
    });

    statusEl.textContent = "Notion databases saved successfully!";
    setTimeout(() => {
      statusEl.textContent = "";
    }, 3000);
  } catch (err) {
    statusEl.textContent = `Failed to save databases: ${err.message}`;
  }
});

notifyToggle.addEventListener("change", () => {
  saveCapturePrefsOnly().catch(() => { });
});

includeMicToggle.addEventListener("change", () => {
  saveCapturePrefsOnly().catch(() => { });
});

micSourceSelect.addEventListener("change", () => {
  saveCapturePrefsOnly().catch(() => { });
});

[notionApiKeyInput, notionMeetingsDbInput, notionTasksDbInput].forEach((input) => {
  if (!input) {
    return;
  }
  const persist = () => {
    saveNotionSettingsOnly().catch(() => { });
  };
  input.addEventListener("change", persist);
  input.addEventListener("blur", persist);
});

captureAuthRedirectIfPresent()
  .then(() => captureNotionAuthRedirectIfPresent())
  .then(() => captureBillingRedirectIfPresent())
  .then(() => loadSettings())
  .then(() => loadSavedNotionCredentials())
  .catch((err) => {
    statusEl.textContent = `Failed to load settings: ${err?.message || "unknown error"}`;
  });
