"use client";

import { useState, useEffect, useCallback, Suspense } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import styles from "./integrations.module.css";

const API_BASE =
  process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000";

interface NotionDatabase {
  id: string;
  title: string;
  url?: string;
  icon?: string;
}

export default function Integrations() {
  return (
    <Suspense>
      <IntegrationsContent />
    </Suspense>
  );
}

function IntegrationsContent() {
  // --- Notion state ---
  const [notionConnected, setNotionConnected] = useState(false);
  const [notionWorkspace, setNotionWorkspace] = useState("");
  const [notionLoading, setNotionLoading] = useState(false);

  const [databases, setDatabases] = useState<NotionDatabase[]>([]);
  const [dbLoading, setDbLoading] = useState(false);
  const [meetingsDbId, setMeetingsDbId] = useState("");
  const [tasksDbId, setTasksDbId] = useState("");
  const [dbSaved, setDbSaved] = useState(false);
  const [dbSaving, setDbSaving] = useState(false);
  const [showDbPicker, setShowDbPicker] = useState(false);

  const searchParams = useSearchParams();

  // Helper: get auth token from localStorage
  const getToken = useCallback(() => {
    if (typeof window === "undefined") return "";
    return localStorage.getItem("auth_token") || "";
  }, []);

  // --- 1. Check if Notion is already connected ---
  const checkNotionStatus = useCallback(async () => {
    const token = getToken();
    if (!token) return;
    try {
      const res = await fetch(`${API_BASE}/api/auth/notion/credentials`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.ok) {
        const data = await res.json();
        setNotionConnected(data.is_connected);
        setNotionWorkspace(data.notion_workspace_name || "");
      }
    } catch {
      /* ignore */
    }
  }, [getToken]);

  useEffect(() => {
    checkNotionStatus();
  }, [checkNotionStatus]);

  // --- 2. Handle OAuth callback redirect ---
  useEffect(() => {
    const provider = searchParams.get("provider");
    if (provider === "notion") {
      setNotionConnected(true);
      setNotionWorkspace(searchParams.get("notion_workspace_name") || "");
      // Clean up URL
      window.history.replaceState({}, "", "/integrations");
    }
  }, [searchParams]);

  // --- 3. Start Notion OAuth ---
  const connectNotion = () => {
    const token = getToken();
    if (!token) {
      alert("You must be logged in to connect Notion.");
      return;
    }
    setNotionLoading(true);
    const redirectTo = encodeURIComponent(window.location.origin + "/integrations");
    window.location.href = `${API_BASE}/api/auth/notion/start?redirect_to=${redirectTo}&token=${encodeURIComponent(token)}`;
  };

  // --- 4. Load databases from Notion ---
  const loadDatabases = async () => {
    setDbLoading(true);
    setShowDbPicker(true);
    const token = getToken();
    try {
      const res = await fetch(`${API_BASE}/api/auth/notion/databases`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.ok) {
        const data = await res.json();
        setDatabases(data.databases || []);
      }
    } catch {
      /* ignore */
    } finally {
      setDbLoading(false);
    }
  };

  // --- 5. Save database selection ---
  const saveDatabases = async () => {
    const token = getToken();
    if (!meetingsDbId || !tasksDbId) {
      alert("Please select both databases.");
      return;
    }
    setDbSaving(true);
    try {
      const res = await fetch(`${API_BASE}/api/auth/notion/set-databases`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          notion_meetings_db_id: meetingsDbId,
          notion_tasks_db_id: tasksDbId,
        }),
      });
      if (res.ok) {
        setDbSaved(true);
        setTimeout(() => setDbSaved(false), 3000);
      }
    } catch {
      alert("Failed to save databases.");
    } finally {
      setDbSaving(false);
    }
  };

  // --- Static integrations ---
  const integrationList = [
    {
      name: "Slack",
      badge: "NEW",
      badgeType: "new",
      description:
        "Connect Slack to your Yukt Workspace to easily invite contacts, share conversations, and get notifications.",
      action: "Add",
      actionType: "primary",
    },
    {
      name: "Salesforce",
      badge: "Pro",
      badgeType: "pro",
      description:
        "Connect Salesforce to sync your notes and insights to Salesforce contacts, enrich your CRM records, and stay on top of your deals.",
      action: "Upgrade",
      actionSecondary: "Schedule demo",
      actionType: "upgrade",
    },
    {
      name: "HubSpot",
      badge: "Pro",
      badgeType: "pro",
      description:
        "Connect HubSpot to your Yukt Workspace to automatically enrich deals and prospects with insights from every call, boosting sales productivity.",
      action: "Upgrade",
      actionSecondary: "Schedule demo",
      actionType: "upgrade",
    },
    {
      name: "Zoom",
      badge: "",
      badgeType: "",
      description: "For Zoom.us Pro, Business or Enterprise.",
      action: "Add",
      actionType: "primary",
    },
  ];

  return (
    <div className={styles.integrationsLayout}>
      {/* Top Header */}
      <div className={styles.header}>
        <h1 className={styles.pageTitle}>Account Settings</h1>
      </div>

      {/* Tabs */}
      <div className={styles.tabsContainer}>
        <div className={styles.tab}>General</div>
        <div className={styles.tab}>Meetings</div>
        <Link href="/plans" className={styles.tab} style={{ textDecoration: 'none' }}>Plans</Link>
        <div className={`${styles.tab} ${styles.activeTab}`}>Integrations</div>
        <div className={styles.tab}>Notifications</div>
        <div className={styles.tab}>Templates</div>
        <div className={styles.tab}>Security</div>
      </div>

      {/* Main Content */}
      <div className={styles.content}>
        <div className={styles.sectionHeading}>
          <h2 className={styles.sectionTitle}>
            <span className={styles.icon}>🔌</span> Integrations
          </h2>
          <p className={styles.sectionSubTitle}>
            Supercharge your workflow by connecting our platform with your
            favorite apps.
          </p>
        </div>

        <div className={styles.integrationsList}>
          {/* ====== NOTION CARD ====== */}
          <div className={`${styles.integrationCard} ${styles.notionCard}`}>
            <div className={styles.logoWrapper}>
              <div className={`${styles.tempLogo} ${styles.notionLogo}`}>
                <svg width="22" height="22" viewBox="0 0 100 100" fill="none">
                  <path
                    d="M6.017 4.313l55.333-4.087c6.797-.583 8.543-.19 12.817 2.917l17.663 12.443c2.913 2.14 3.883 2.723 3.883 5.053v68.243c0 4.277-1.553 6.807-6.99 7.193L24.467 99.967c-4.08.193-6.023-.39-8.16-3.113L3.3 79.94c-2.333-3.113-3.3-5.443-3.3-8.167V11.113c0-3.497 1.553-6.413 6.017-6.8z"
                    fill="#fff"
                  />
                  <path
                    fillRule="evenodd"
                    clipRule="evenodd"
                    d="M61.35.227L6.017 4.313C1.553 4.7 0 7.617 0 11.113v60.66c0 2.723.967 5.053 3.3 8.167l13.007 16.913c2.137 2.723 4.08 3.307 8.16 3.113l64.257-3.89c5.433-.387 6.99-2.917 6.99-7.193V20.64c0-2.21-.873-2.847-3.443-4.733L74.167 3.14C69.893.14 68.147-.357 61.35.227zM25.92 19.523c-5.247.353-6.437.433-9.417-1.99L8.927 11.507c-.77-.78-.383-1.753 1.557-1.947l53.193-3.887c4.467-.39 6.793 1.167 8.543 2.527l9.123 6.61c.39.193 1.36 1.36.193 1.36l-54.933 3.16-.683.193zM19.803 88.3V30.367c0-2.53.777-3.697 3.103-3.893L86 22.78c2.14-.193 3.107 1.167 3.107 3.693v57.547c0 2.53-.39 4.67-3.883 4.863l-60.377 3.5c-3.493.193-5.043-.973-5.043-4.083zm59.6-54.827c.387 1.75 0 3.5-1.75 3.7l-2.91.577v42.773c-2.527 1.36-4.853 2.137-6.797 2.137-3.11 0-3.883-.973-6.21-3.887l-19.03-29.94v28.967l6.077 1.363s0 3.5-4.853 3.5l-13.39.777c-.39-.78 0-2.723 1.357-3.11l3.497-.973v-38.3l-4.853-.39c-.387-1.75.583-4.277 3.3-4.473l14.367-.967 19.8 30.327V37.4l-5.047-.577c-.39-2.143 1.163-3.7 3.103-3.89l14.34-.46z"
                    fill="#000"
                  />
                </svg>
              </div>
            </div>

            <div className={styles.cardContent}>
              <div className={styles.nameRow}>
                <h3 className={styles.name}>Notion</h3>
                {notionConnected && (
                  <span className={`${styles.badge} ${styles.connected}`}>
                    ✓ Connected
                  </span>
                )}
              </div>
              <p className={styles.description}>
                {notionConnected
                  ? `Connected to workspace "${notionWorkspace || "Notion"}". Your meeting notes and tasks will be automatically synced.`
                  : "Connect Notion to automatically save your meeting notes, summaries, and action items directly to your Notion workspace."}
              </p>

              {/* Database Picker (after connected) */}
              {notionConnected && showDbPicker && (
                <div className={styles.dbPicker}>
                  <div className={styles.dbPickerRow}>
                    <label className={styles.dbLabel}>Meetings Database</label>
                    <select
                      className={styles.dbSelect}
                      value={meetingsDbId}
                      onChange={(e) => setMeetingsDbId(e.target.value)}
                      disabled={dbLoading}
                    >
                      <option value="">
                        {dbLoading ? "Loading..." : "Select a database"}
                      </option>
                      {databases.map((db) => (
                        <option key={db.id} value={db.id}>
                          {db.icon ? `${db.icon} ` : ""}
                          {db.title}
                        </option>
                      ))}
                    </select>
                  </div>

                  <div className={styles.dbPickerRow}>
                    <label className={styles.dbLabel}>Tasks Database</label>
                    <select
                      className={styles.dbSelect}
                      value={tasksDbId}
                      onChange={(e) => setTasksDbId(e.target.value)}
                      disabled={dbLoading}
                    >
                      <option value="">
                        {dbLoading ? "Loading..." : "Select a database"}
                      </option>
                      {databases.map((db) => (
                        <option key={db.id} value={db.id}>
                          {db.icon ? `${db.icon} ` : ""}
                          {db.title}
                        </option>
                      ))}
                    </select>
                  </div>

                  <button
                    className={styles.saveDbBtn}
                    onClick={saveDatabases}
                    disabled={dbSaving || !meetingsDbId || !tasksDbId}
                  >
                    {dbSaving
                      ? "Saving..."
                      : dbSaved
                        ? "✓ Saved!"
                        : "Save Selection"}
                  </button>
                </div>
              )}
            </div>

            <div className={styles.actions}>
              {notionConnected ? (
                <button
                  className={`${styles.addBtn} ${styles.configureBtn}`}
                  onClick={loadDatabases}
                >
                  {showDbPicker ? "Refresh" : "Configure"}
                </button>
              ) : (
                <button
                  className={styles.addBtn}
                  onClick={connectNotion}
                  disabled={notionLoading}
                >
                  {notionLoading ? "Connecting..." : "Connect"}
                </button>
              )}
            </div>
          </div>

          {/* ====== OTHER INTEGRATIONS ====== */}
          {integrationList.map((item, index) => (
            <div key={index} className={styles.integrationCard}>
              <div className={styles.logoWrapper}>
                <div className={styles.tempLogo}>{item.name[0]}</div>
              </div>

              <div className={styles.cardContent}>
                <div className={styles.nameRow}>
                  <h3 className={styles.name}>{item.name}</h3>
                  {item.badge && (
                    <span
                      className={`${styles.badge} ${styles[item.badgeType]}`}
                    >
                      {item.badge}
                    </span>
                  )}
                </div>
                <p className={styles.description}>{item.description}</p>
              </div>

              <div className={styles.actions}>
                {item.actionType === "primary" ? (
                  <button className={styles.addBtn}>{item.action}</button>
                ) : (
                  <div className={styles.upgradeActions}>
                    <button className={styles.upgradeBtn}>
                      {item.action}
                    </button>
                    {item.actionSecondary && (
                      <button className={styles.demoBtn}>
                        {item.actionSecondary}
                      </button>
                    )}
                  </div>
                )}
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
