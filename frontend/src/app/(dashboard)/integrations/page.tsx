"use client";

import { useState, useEffect, Suspense } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { API_BASE, getAuthToken } from "@/lib/api";
import { CheckIcon, PlugIcon } from "@/components/Icons";
import styles from "./integrations.module.css";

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
  const searchParams = useSearchParams();
  const isNotionCallback = searchParams.get("provider") === "notion";
  const callbackWorkspace = searchParams.get("notion_workspace_name") || "";

  const [notionConnected, setNotionConnected] = useState(isNotionCallback);
  const [notionWorkspace, setNotionWorkspace] = useState(
    isNotionCallback ? callbackWorkspace : ""
  );
  const [notionLoading, setNotionLoading] = useState(false);

  const [databases, setDatabases] = useState<NotionDatabase[]>([]);
  const [dbLoading, setDbLoading] = useState(false);
  const [meetingsDbId, setMeetingsDbId] = useState("");
  const [tasksDbId, setTasksDbId] = useState("");
  const [dbSaved, setDbSaved] = useState(false);
  const [dbSaving, setDbSaving] = useState(false);
  const [showDbPicker, setShowDbPicker] = useState(false);
  const [feedback, setFeedback] = useState<{
    type: "success" | "error" | "info";
    text: string;
  } | null>(
    isNotionCallback
      ? {
          type: "success",
          text: "Notion workspace connected! Click Configure to select your databases.",
        }
      : null
  );

  useEffect(() => {
    let active = true;
    const token = getAuthToken();
    if (!token) return;

    fetch(`${API_BASE}/api/auth/notion/credentials`, {
      headers: { Authorization: `Bearer ${token}` },
    })
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (!active || !data) return;
        setNotionConnected(Boolean(data.is_connected));
        setNotionWorkspace(data.notion_workspace_name || "");
      })
      .catch(() => {
        /* backend offline — keep default state */
      });

    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (isNotionCallback) {
      window.history.replaceState({}, "", "/integrations");
    }
  }, [isNotionCallback]);

  const connectNotion = () => {
    const token = getAuthToken();
    if (!token) {
      setFeedback({
        type: "error",
        text: "Please sign in first to connect your Notion workspace.",
      });
      return;
    }
    setNotionLoading(true);
    const redirectTo = encodeURIComponent(window.location.origin + "/integrations");
    window.location.href = `${API_BASE}/api/auth/notion/start?redirect_to=${redirectTo}&token=${encodeURIComponent(token)}`;
  };

  const loadDatabases = async () => {
    setDbLoading(true);
    setShowDbPicker(true);
    setFeedback(null);
    const token = getAuthToken();
    try {
      const res = await fetch(`${API_BASE}/api/auth/notion/databases`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || "Could not load Notion databases.");
      }
      const data = await res.json();
      setDatabases(data.databases || []);
      if ((data.databases || []).length === 0) {
        setFeedback({
          type: "info",
          text: "No shared databases found yet. Share a Meetings & Tasks database with the Yukt integration in Notion.",
        });
      }
    } catch (error) {
      setFeedback({
        type: "error",
        text: error instanceof Error ? error.message : "Failed to load databases.",
      });
    } finally {
      setDbLoading(false);
    }
  };

  const saveDatabases = async () => {
    const token = getAuthToken();
    if (!meetingsDbId || !tasksDbId) {
      setFeedback({
        type: "error",
        text: "Please select both a Meetings database and a Tasks database.",
      });
      return;
    }
    setDbSaving(true);
    setFeedback(null);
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
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || "Failed to save database selection.");
      }
      setDbSaved(true);
      setFeedback({
        type: "success",
        text: "Database selection saved. New meeting summaries will sync automatically.",
      });
      setTimeout(() => setDbSaved(false), 3000);
    } catch (error) {
      setFeedback({
        type: "error",
        text: error instanceof Error ? error.message : "Failed to save databases.",
      });
    } finally {
      setDbSaving(false);
    }
  };

  const notifyComingSoon = (name: string) => {
    setFeedback({
      type: "info",
      text: `${name} integration is on the roadmap and coming soon.`,
    });
  };

  const integrationList = [
    {
      name: "Zoom",
      initials: "ZM",
      tint: "#1d63b8",
      badge: "WEBHOOK",
      badgeType: "new",
      description:
        "Receive recording.completed webhooks directly from Zoom Pro, Business, or Enterprise accounts.",
      action: "Setup Guide",
      actionType: "primary",
    },
    {
      name: "Slack",
      initials: "SL",
      tint: "#6d28d9",
      badge: "SOON",
      badgeType: "soon",
      description:
        "Share meeting recaps, decisions, and action items straight into your team channels.",
      action: "Notify me",
      actionType: "primary",
    },
    {
      name: "Salesforce",
      initials: "SF",
      tint: "#0284c7",
      badge: "PRO",
      badgeType: "pro",
      description:
        "Sync discovery call summaries and deal next steps automatically to Salesforce records.",
      action: "Upgrade",
      actionType: "upgrade",
    },
    {
      name: "HubSpot",
      initials: "HS",
      tint: "#ea580c",
      badge: "PRO",
      badgeType: "pro",
      description:
        "Enrich contacts and deals with structured insights extracted from every sales call.",
      action: "Upgrade",
      actionType: "upgrade",
    },
  ];

  return (
    <div className={styles.integrationsLayout}>
      <div className={styles.header}>
        <h1 className={styles.pageTitle}>Account Settings</h1>
      </div>

      <div className={styles.tabsContainer}>
        <Link href="/plans" className={styles.tab}>
          Plans
        </Link>
        <div className={`${styles.tab} ${styles.activeTab}`}>Integrations</div>
        <Link href="/home" className={styles.tab}>
          Workspace
        </Link>
        <Link href="/chat" className={styles.tab}>
          AI Chat
        </Link>
      </div>

      <div className={styles.content}>
        <div className={styles.sectionHeading}>
          <h2 className={styles.sectionTitle}>
            <PlugIcon width={20} height={20} className={styles.icon} />
            Integrations
          </h2>
          <p className={styles.sectionSubTitle}>
            Connect Yukt to Notion and your meeting tools so summaries sync automatically.
          </p>
        </div>

        {feedback && (
          <div
            className={`${styles.feedbackBanner} ${styles[`feedback_${feedback.type}`]}`}
            role="status"
          >
            <span>{feedback.text}</span>
            <button
              type="button"
              onClick={() => setFeedback(null)}
              className={styles.feedbackClose}
              aria-label="Dismiss"
            >
              ×
            </button>
          </div>
        )}

        <div className={styles.integrationsList}>
          {/* Notion Card */}
          <div className={`${styles.integrationCard} ${styles.notionCard}`}>
            <div className={styles.logoWrapper}>
              <div className={`${styles.tempLogo} ${styles.notionLogo}`}>
                <svg width="22" height="22" viewBox="0 0 100 100" fill="none" aria-hidden="true">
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
                    <CheckIcon width={11} height={11} /> Connected
                  </span>
                )}
              </div>
              <p className={styles.description}>
                {notionConnected
                  ? `Connected to workspace "${notionWorkspace || "Notion"}". Meeting notes and tasks sync directly to your chosen databases.`
                  : "Connect Notion via OAuth to automatically save meeting summaries, decisions, and action items."}
              </p>

              {notionConnected && showDbPicker && (
                <div className={styles.dbPicker}>
                  <div className={styles.dbPickerRow}>
                    <label className={styles.dbLabel} htmlFor="meetings-db">
                      Meetings Database
                    </label>
                    <select
                      id="meetings-db"
                      className={styles.dbSelect}
                      value={meetingsDbId}
                      onChange={(e) => setMeetingsDbId(e.target.value)}
                      disabled={dbLoading}
                    >
                      <option value="">
                        {dbLoading ? "Loading databases…" : "Select a database"}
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
                    <label className={styles.dbLabel} htmlFor="tasks-db">
                      Tasks Database
                    </label>
                    <select
                      id="tasks-db"
                      className={styles.dbSelect}
                      value={tasksDbId}
                      onChange={(e) => setTasksDbId(e.target.value)}
                      disabled={dbLoading}
                    >
                      <option value="">
                        {dbLoading ? "Loading databases…" : "Select a database"}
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
                    type="button"
                    className={styles.saveDbBtn}
                    onClick={() => void saveDatabases()}
                    disabled={dbSaving || !meetingsDbId || !tasksDbId}
                  >
                    {dbSaving ? "Saving…" : dbSaved ? "Saved!" : "Save Selection"}
                  </button>
                </div>
              )}
            </div>

            <div className={styles.actions}>
              {notionConnected ? (
                <button
                  type="button"
                  className={`${styles.addBtn} ${styles.configureBtn}`}
                  onClick={() => void loadDatabases()}
                >
                  {showDbPicker ? "Refresh DBs" : "Configure"}
                </button>
              ) : (
                <button
                  type="button"
                  className={styles.addBtn}
                  onClick={connectNotion}
                  disabled={notionLoading}
                >
                  {notionLoading ? "Connecting…" : "Connect"}
                </button>
              )}
            </div>
          </div>

          {/* Other Integrations */}
          {integrationList.map((item) => (
            <div key={item.name} className={styles.integrationCard}>
              <div className={styles.logoWrapper}>
                <div
                  className={styles.tempLogo}
                  style={{
                    color: item.tint,
                    backgroundColor: `${item.tint}12`,
                    borderColor: `${item.tint}30`,
                  }}
                >
                  {item.initials}
                </div>
              </div>

              <div className={styles.cardContent}>
                <div className={styles.nameRow}>
                  <h3 className={styles.name}>{item.name}</h3>
                  {item.badge && (
                    <span className={`${styles.badge} ${styles[item.badgeType]}`}>
                      {item.badge}
                    </span>
                  )}
                </div>
                <p className={styles.description}>{item.description}</p>
              </div>

              <div className={styles.actions}>
                {item.actionType === "primary" ? (
                  <button
                    type="button"
                    className={`${styles.addBtn} ${styles.configureBtn}`}
                    onClick={() => notifyComingSoon(item.name)}
                  >
                    {item.action}
                  </button>
                ) : (
                  <Link href="/plans" className={styles.upgradeBtn}>
                    {item.action}
                  </Link>
                )}
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
