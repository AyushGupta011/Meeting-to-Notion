"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import {
  API_BASE,
  DEFAULT_MEETING_TEMPLATES,
  formatSourceLabel,
  getAuthToken,
  type MeetingListItem,
  type MeetingTemplate,
} from "@/lib/api";
import {
  ArrowRightIcon,
  CalendarIcon,
  CheckIcon,
  CheckSquareIcon,
  LinkIcon,
  MicIcon,
  SearchIcon,
  SparklesIcon,
  UploadIcon,
  VideoIcon,
} from "@/components/Icons";
import styles from "./home.module.css";

interface NoteCardData {
  id: string;
  title: string;
  time: string;
  duration: string;
  sourceLabel: string;
  templateLabel?: string;
  status: string;
  summary: string;
  isReal: boolean;
  notionUrl?: string | null;
  isPublic?: boolean;
}

const SAMPLE_NOTES: NoteCardData[] = [
  {
    id: "sample-1",
    title: "Q4 Product Sync & Launch Checklist",
    time: "Sample",
    duration: "38 min",
    sourceLabel: "Google Meet",
    status: "completed",
    summary: "Finalized Notion OAuth database mapping and rollout timeline for beta users.",
    isReal: false,
  },
  {
    id: "sample-2",
    title: "Customer Discovery — Fintech Onboarding",
    time: "Sample",
    duration: "24 min",
    sourceLabel: "Zoom",
    status: "completed",
    summary: "Collected top 3 friction points around calendar permissions and meeting recaps.",
    isReal: false,
  },
];

const INITIAL_TASKS = [
  { id: 1, text: "Connect Notion Meetings & Tasks databases", done: false },
  { id: 2, text: "Upload a recording to test live SSE progress", done: false },
  { id: 3, text: "Ask AI Chat a question with meeting citations", done: false },
];

type RightTab = "chat" | "meetings" | "tasks";

function toCardData(item: MeetingListItem): NoteCardData {
  const time = item.start_time
    ? new Date(item.start_time).toLocaleString([], {
        month: "short",
        day: "numeric",
        hour: "numeric",
        minute: "2-digit",
      })
    : "Recent";
  const duration = item.duration_minutes
    ? `${Math.max(1, Math.round(item.duration_minutes))} min`
    : item.status === "completed"
      ? ""
      : item.status;
  return {
    id: item.meeting_id,
    title: item.title,
    time,
    duration,
    sourceLabel: formatSourceLabel(item.source),
    templateLabel: item.template_label || undefined,
    status: item.status,
    summary:
      item.tldr ||
      (item.status === "completed"
        ? "Meeting summary processed."
        : item.status === "failed"
          ? item.errors?.[0] || "Processing failed — check server logs."
          : "Processing in background…"),
    isReal: true,
    notionUrl: item.notion_url,
    isPublic: Boolean(item.is_public),
  };
}

export default function Home() {
  const [meetings, setMeetings] = useState<NoteCardData[]>([]);
  const [meetingsLoaded, setMeetingsLoaded] = useState(false);
  const [isSignedIn, setIsSignedIn] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const [sourceFilter, setSourceFilter] = useState<string>("All");
  const [rightTab, setRightTab] = useState<RightTab>("meetings");
  const [meetingUrl, setMeetingUrl] = useState("");
  const [templates, setTemplates] = useState<MeetingTemplate[]>(DEFAULT_MEETING_TEMPLATES);
  const [selectedTemplate, setSelectedTemplate] = useState<string>("general");
  const [tasks, setTasks] = useState(INITIAL_TASKS);
  const [statusBanner, setStatusBanner] = useState<{
    type: "success" | "error" | "info";
    text: string;
  } | null>(null);
  const [uploading, setUploading] = useState(false);
  const [liveProgress, setLiveProgress] = useState<{
    meetingId: string;
    status: string;
    message: string;
  } | null>(null);

  const fileInputRef = useRef<HTMLInputElement>(null);
  const searchInputRef = useRef<HTMLInputElement>(null);
  const eventSourceRef = useRef<EventSource | null>(null);

  const fetchMeetings = async () => {
    const token = getAuthToken();
    if (!token) {
      setIsSignedIn(false);
      setMeetingsLoaded(true);
      return;
    }
    setIsSignedIn(true);
    try {
      const res = await fetch(`${API_BASE}/api/meetings`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) {
        if (res.status === 401) setIsSignedIn(false);
        return;
      }
      const data = await res.json();
      const rows: MeetingListItem[] = data.meetings || [];
      setMeetings(rows.map(toCardData));
    } catch {
      /* backend offline */
    } finally {
      setMeetingsLoaded(true);
    }
  };

  useEffect(() => {
    let active = true;
    fetch(`${API_BASE}/api/templates`)
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (active && Array.isArray(data?.templates) && data.templates.length > 0) {
          setTemplates(data.templates as MeetingTemplate[]);
        }
      })
      .catch(() => {
        /* keep fallback templates */
      });

    const token = getAuthToken();
    if (!token) {
      return () => {
        active = false;
      };
    }

    fetch(`${API_BASE}/api/meetings`, {
      headers: { Authorization: `Bearer ${token}` },
    })
      .then((res) => {
        if (!active) return null;
        if (res.status === 401) {
          setIsSignedIn(false);
          return null;
        }
        setIsSignedIn(true);
        return res.ok ? res.json() : null;
      })
      .then((data) => {
        if (!active || !data) return;
        const rows: MeetingListItem[] = data.meetings || [];
        setMeetings(rows.map(toCardData));
      })
      .catch(() => {
        /* backend offline */
      })
      .finally(() => {
        if (active) setMeetingsLoaded(true);
      });

    return () => {
      active = false;
      eventSourceRef.current?.close();
    };
  }, []);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        searchInputRef.current?.focus();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const watchMeetingStream = (meetingId: string) => {
    eventSourceRef.current?.close();
    const es = new EventSource(`${API_BASE}/api/stream/${meetingId}`);
    eventSourceRef.current = es;

    setLiveProgress({
      meetingId,
      status: "queued",
      message: "Connected to live pipeline updates…",
    });

    es.addEventListener("status", (event) => {
      try {
        const data = JSON.parse((event as MessageEvent).data);
        setLiveProgress({
          meetingId,
          status: data.status || "processing",
          message: `Stage: ${String(data.status || "processing").replace("_", " ")}`,
        });
      } catch {
        /* ignore malformed event */
      }
    });

    es.addEventListener("partial_summary", (event) => {
      try {
        const data = JSON.parse((event as MessageEvent).data);
        if (data.tldr) {
          setLiveProgress({
            meetingId,
            status: "processing",
            message: `Draft ready: ${data.tldr}`,
          });
        }
      } catch {
        /* ignore */
      }
    });

    es.addEventListener("completed", () => {
      setLiveProgress({
        meetingId,
        status: "completed",
        message: "Processing finished! Refreshing your meetings…",
      });
      es.close();
      void fetchMeetings();
    });

    es.addEventListener("timeout", () => {
      es.close();
    });

    es.onerror = () => {
      es.close();
    };
  };

  const displayNotes = meetings.length > 0 ? meetings : SAMPLE_NOTES;
  const showingSamples = meetings.length === 0;

  const filteredNotes = useMemo(() => {
    return displayNotes.filter((note) => {
      const matchesSource = sourceFilter === "All" || note.sourceLabel === sourceFilter;
      const q = searchQuery.trim().toLowerCase();
      const matchesQuery =
        !q ||
        note.title.toLowerCase().includes(q) ||
        note.summary.toLowerCase().includes(q) ||
        note.sourceLabel.toLowerCase().includes(q);
      return matchesSource && matchesQuery;
    });
  }, [displayNotes, searchQuery, sourceFilter]);

  const handleUploadChange = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    if (!file) return;
    event.target.value = "";

    setUploading(true);
    setStatusBanner({ type: "info", text: `Uploading "${file.name}" to processing queue…` });

    try {
      const formData = new FormData();
      formData.append("file", file);
      formData.append("title", file.name.replace(/\.[^/.]+$/, ""));
      formData.append("template", selectedTemplate);

      const token = getAuthToken();
      const headers: Record<string, string> = {};
      if (token) {
        headers["Authorization"] = `Bearer ${token}`;
      }

      const res = await fetch(`${API_BASE}/api/upload`, {
        method: "POST",
        headers,
        body: formData,
      });

      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || `Upload failed (${res.status})`);
      }

      const data = await res.json();
      const meetingId: string = data.meeting_id || String(Date.now());
      const nowLabel = new Date().toLocaleTimeString([], {
        hour: "numeric",
        minute: "2-digit",
      });

      const chosenTemplateLabel =
        templates.find((tpl) => tpl.id === selectedTemplate)?.label || "Executive Brief";
      setMeetings((prev) => [
        {
          id: meetingId,
          title: file.name.replace(/\.[^/.]+$/, ""),
          time: nowLabel,
          duration: "Queued",
          sourceLabel: "Upload",
          templateLabel: chosenTemplateLabel,
          status: "queued",
          summary: `Job ${meetingId} queued with ${chosenTemplateLabel} template. Live status updates will appear above.`,
          isReal: true,
        },
        ...prev,
      ]);
      setStatusBanner({
        type: "success",
        text: `Uploaded! Meeting ID: ${meetingId} — live progress tracking started.`,
      });
      watchMeetingStream(meetingId);
    } catch (error) {
      const message = error instanceof Error ? error.message : "Could not reach backend server.";
      setStatusBanner({
        type: "error",
        text: `${message} Make sure the backend is running at ${API_BASE}.`,
      });
    } finally {
      setUploading(false);
    }
  };

  const handleMeetingUrlSubmit = (event: React.FormEvent) => {
    event.preventDefault();
    if (!meetingUrl.trim()) return;
    setStatusBanner({
      type: "info",
      text: "Live bot join is planned next. For now, capture Meet/Zoom audio via the Chrome extension or upload a recording with Import.",
    });
    setMeetingUrl("");
  };

  const toggleTask = (id: number) => {
    setTasks((prev) =>
      prev.map((task) => (task.id === id ? { ...task, done: !task.done } : task))
    );
  };

  const stageClass = (status: string) => {
    if (status === "completed") return styles.statusDone;
    if (status === "failed") return styles.statusFailed;
    return styles.statusQueued;
  };

  return (
    <div className={styles.homeLayout}>
      {/* Center Panel */}
      <div className={styles.centerPanel}>
        <div className={styles.topBar}>
          <div className={styles.searchContainer}>
            <SearchIcon width={16} height={16} className={styles.searchIcon} />
            <input
              ref={searchInputRef}
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search meetings or summaries…"
              className={styles.searchInput}
              aria-label="Search meetings"
            />
            <span className={styles.searchShortcut}>Ctrl K</span>
          </div>

          <div className={styles.topActions}>
            <select
              value={selectedTemplate}
              onChange={(e) => setSelectedTemplate(e.target.value)}
              className={styles.templateSelect}
              aria-label="Summary template for imported recordings"
              title="Choose summary template before importing"
            >
              {templates.map((tpl) => (
                <option key={tpl.id} value={tpl.id}>
                  {tpl.label}
                </option>
              ))}
            </select>
            <input
              ref={fileInputRef}
              type="file"
              accept="audio/mpeg,audio/mp4,audio/wav,video/mp4,audio/webm,video/webm,audio/x-m4a"
              onChange={handleUploadChange}
              hidden
            />
            <button
              type="button"
              className={`${styles.utilityBtn} ${styles.importBtn}`}
              onClick={() => fileInputRef.current?.click()}
              disabled={uploading}
            >
              <UploadIcon width={15} height={15} />
              <span>{uploading ? "Uploading…" : "Import"}</span>
            </button>
            <Link href="/integrations" className={styles.recordBtn}>
              <MicIcon width={15} height={15} />
              <span>Capture</span>
            </Link>
          </div>
        </div>

        {statusBanner && (
          <div
            className={`${styles.banner} ${styles[`banner_${statusBanner.type}`]}`}
            role="status"
          >
            <span>{statusBanner.text}</span>
            <button
              type="button"
              className={styles.bannerClose}
              onClick={() => setStatusBanner(null)}
              aria-label="Dismiss message"
            >
              ×
            </button>
          </div>
        )}

        {liveProgress && (
          <div className={styles.liveCard} role="status">
            <div className={styles.liveTop}>
              <span className={styles.liveDot} aria-hidden="true" />
              <strong>Live Pipeline — {liveProgress.meetingId}</strong>
              <span className={`${styles.statusBadge} ${stageClass(liveProgress.status)}`}>
                {liveProgress.status}
              </span>
              <button
                type="button"
                className={styles.bannerClose}
                onClick={() => setLiveProgress(null)}
                aria-label="Close live tracker"
              >
                ×
              </button>
            </div>
            <p className={styles.liveMessage}>{liveProgress.message}</p>
            <div className={styles.stageRow}>
              {["queued", "transcribing", "processing", "completed"].map((step) => (
                <span
                  key={step}
                  className={`${styles.stageChip} ${
                    liveProgress.status === step || liveProgress.status === "completed"
                      ? styles.stageChipActive
                      : ""
                  }`}
                >
                  {step}
                </span>
              ))}
            </div>
          </div>
        )}

        <div className={styles.notesHeader}>
          <div>
            <h1 className={styles.dateTitle}>Meeting Notes</h1>
            <p className={styles.dateSubtitle}>
              {showingSamples
                ? isSignedIn && meetingsLoaded
                  ? "No uploaded meetings yet — showing sample preview cards"
                  : "Sign in & upload a recording to see your real meeting history"
                : `${meetings.length} meeting${meetings.length === 1 ? "" : "s"} synced from your workspace`}
            </p>
          </div>

          <select
            className={styles.filterSelect}
            value={sourceFilter}
            onChange={(e) => setSourceFilter(e.target.value)}
            aria-label="Filter notes by source"
          >
            <option value="All">All sources</option>
            <option value="Google Meet">Google Meet</option>
            <option value="Zoom">Zoom</option>
            <option value="Upload">Uploads</option>
          </select>
        </div>

        <div className={styles.notesList}>
          {filteredNotes.length === 0 ? (
            <div className={styles.emptyNotes}>
              <VideoIcon width={28} height={28} />
              <h3>No matching notes</h3>
              <p>Try clearing your filter or upload an audio recording to get started.</p>
            </div>
          ) : (
            filteredNotes.map((note) => {
              const inner = (
                <>
                  <div className={styles.noteAvatar}>
                    {note.sourceLabel === "Upload" ? (
                      <UploadIcon width={17} height={17} />
                    ) : (
                      <VideoIcon width={17} height={17} />
                    )}
                  </div>
                  <div className={styles.noteContent}>
                    <div className={styles.noteTitleRow}>
                      <h2 className={styles.noteTitle}>{note.title}</h2>
                      <span className={`${styles.statusBadge} ${stageClass(note.status)}`}>
                        {note.status}
                      </span>
                    </div>
                    <p className={styles.noteSummary}>{note.summary}</p>
                    <div className={styles.noteMeta}>
                      <span>{note.sourceLabel}</span>
                      {note.templateLabel && (
                        <>
                          <span>•</span>
                          <span className={styles.templatePill}>{note.templateLabel}</span>
                        </>
                      )}
                      {note.isPublic && (
                        <>
                          <span>•</span>
                          <span className={styles.sharedPill}>Shared</span>
                        </>
                      )}
                      <span>•</span>
                      <span>{note.time}</span>
                      {note.duration && (
                        <>
                          <span>•</span>
                          <span>{note.duration}</span>
                        </>
                      )}
                      {note.isReal && (
                        <>
                          <span>•</span>
                          <span className={styles.viewDetailLink}>View notes →</span>
                        </>
                      )}
                    </div>
                  </div>
                </>
              );

              if (note.isReal) {
                return (
                  <Link
                    key={note.id}
                    href={`/meetings/${encodeURIComponent(note.id)}`}
                    className={styles.noteCard}
                  >
                    {inner}
                  </Link>
                );
              }
              return (
                <article key={note.id} className={styles.noteCard}>
                  {inner}
                </article>
              );
            })
          )}
        </div>
      </div>

      {/* Right Sidebar */}
      <aside className={styles.rightPanel}>
        <div className={styles.tabsHeader} role="tablist" aria-label="Workspace panel">
          <button
            type="button"
            role="tab"
            aria-selected={rightTab === "chat"}
            className={`${styles.tab} ${rightTab === "chat" ? styles.activeTab : ""}`}
            onClick={() => setRightTab("chat")}
          >
            Chat
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={rightTab === "meetings"}
            className={`${styles.tab} ${rightTab === "meetings" ? styles.activeTab : ""}`}
            onClick={() => setRightTab("meetings")}
          >
            Meetings
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={rightTab === "tasks"}
            className={`${styles.tab} ${rightTab === "tasks" ? styles.activeTab : ""}`}
            onClick={() => setRightTab("tasks")}
          >
            Tasks
          </button>
        </div>

        <div className={styles.rightContent}>
          {rightTab === "meetings" && (
            <>
              <form className={styles.actionSection} onSubmit={handleMeetingUrlSubmit}>
                <h2 className={styles.sectionTitle}>Record a live meeting</h2>
                <p className={styles.sectionDesc}>
                  Paste a Zoom or Google Meet URL, or import an audio file directly.
                </p>
                <div className={styles.urlInputContainer}>
                  <LinkIcon width={15} height={15} className={styles.linkIcon} />
                  <input
                    type="url"
                    value={meetingUrl}
                    onChange={(e) => setMeetingUrl(e.target.value)}
                    placeholder="https://meet.google.com/…"
                    className={styles.urlInput}
                  />
                </div>
                <button type="submit" className={styles.panelActionBtn}>
                  Queue meeting link
                </button>
              </form>

              <div className={styles.actionSection}>
                <h2 className={styles.sectionTitle}>Connect your workspace</h2>
                <p className={styles.sectionDesc}>
                  Sync finished summaries and extracted tasks automatically.
                </p>
                <div className={styles.calendarButtons}>
                  <Link href="/integrations" className={styles.calendarBtn}>
                    <CalendarIcon width={15} height={15} />
                    <span>Notion Sync</span>
                  </Link>
                  <button
                    type="button"
                    className={styles.calendarBtn}
                    onClick={() => fileInputRef.current?.click()}
                  >
                    <UploadIcon width={15} height={15} />
                    <span>Upload File</span>
                  </button>
                </div>
              </div>
            </>
          )}

          {rightTab === "chat" && (
            <div className={styles.actionSection}>
              <div className={styles.chatPromoCard}>
                <SparklesIcon width={20} height={20} className={styles.chatPromoIcon} />
                <h2 className={styles.sectionTitle}>Ask Yukt AI</h2>
                <p className={styles.sectionDesc}>
                  Query past meeting summaries with per-user memory isolation and clickable source citations.
                </p>
                <Link href="/chat" className={styles.panelActionBtn}>
                  Open AI Chat
                  <ArrowRightIcon width={14} height={14} />
                </Link>
              </div>
            </div>
          )}

          {rightTab === "tasks" && (
            <div className={styles.actionSection}>
              <h2 className={styles.sectionTitle}>
                <CheckSquareIcon width={15} height={15} /> Quick checklist
              </h2>
              <p className={styles.sectionDesc}>
                Track setup steps before your next call.
              </p>
              <div className={styles.taskList}>
                {tasks.map((task) => (
                  <button
                    key={task.id}
                    type="button"
                    onClick={() => toggleTask(task.id)}
                    className={`${styles.taskItem} ${task.done ? styles.taskDone : ""}`}
                  >
                    <span className={styles.taskCheck}>
                      {task.done && <CheckIcon width={12} height={12} />}
                    </span>
                    <span>{task.text}</span>
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      </aside>
    </div>
  );
}
