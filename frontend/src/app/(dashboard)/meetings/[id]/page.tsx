"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import {
  API_BASE,
  DEFAULT_MEETING_TEMPLATES,
  formatSourceLabel,
  getAuthToken,
  type MeetingDetail,
  type MeetingTemplate,
} from "@/lib/api";
import {
  ArrowRightIcon,
  CheckIcon,
  CopyIcon,
  LinkIcon,
  SparklesIcon,
  TrashIcon,
} from "@/components/Icons";
import styles from "./meeting.module.css";

function buildMarkdown(meeting: MeetingDetail): string {
  const lines: string[] = [
    `# ${meeting.title}`,
    "",
    `- **Source:** ${formatSourceLabel(meeting.source)}`,
    `- **Status:** ${meeting.status}`,
    meeting.start_time ? `- **Date:** ${new Date(meeting.start_time).toLocaleString()}` : "",
    meeting.sentiment ? `- **Sentiment:** ${meeting.sentiment}` : "",
    meeting.key_topics?.length ? `- **Topics:** ${meeting.key_topics.join(", ")}` : "",
    meeting.notion_url ? `- **Notion:** ${meeting.notion_url}` : "",
    "",
  ];

  if (meeting.tldr) {
    lines.push("## TL;DR", "", meeting.tldr, "");
  }
  if (meeting.full_summary) {
    lines.push("## Summary", "", meeting.full_summary, "");
  }
  if (meeting.action_items?.length) {
    lines.push("## Action Items", "");
    for (const item of meeting.action_items) {
      const meta = [item.owner, item.deadline, item.priority].filter(Boolean).join(" • ");
      lines.push(`- [ ] ${item.description}${meta ? ` (${meta})` : ""}`);
    }
    lines.push("");
  }
  if (meeting.decisions?.length) {
    lines.push("## Decisions", "");
    for (const dec of meeting.decisions) {
      lines.push(`- **${dec.description}**${dec.rationale ? ` — ${dec.rationale}` : ""}`);
    }
    lines.push("");
  }
  if (meeting.transcript) {
    lines.push("## Transcript", "", meeting.transcript, "");
  }

  return lines.filter((line) => line !== undefined).join("\n");
}

export default function MeetingDetailPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const meetingId = params?.id ? decodeURIComponent(params.id) : "";

  const [meeting, setMeeting] = useState<MeetingDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [actionMsg, setActionMsg] = useState<{ type: "success" | "error"; text: string } | null>(null);
  const [copied, setCopied] = useState(false);
  const [copiedShare, setCopiedShare] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [exportingFormat, setExportingFormat] = useState<"md" | "txt" | "srt" | null>(null);
  const [templates, setTemplates] = useState<MeetingTemplate[]>(DEFAULT_MEETING_TEMPLATES);
  const [selectedTemplate, setSelectedTemplate] = useState("general");
  const [regenerating, setRegenerating] = useState(false);
  const [shareOpen, setShareOpen] = useState(false);
  const [shareSaving, setShareSaving] = useState(false);
  const [transcriptQuery, setTranscriptQuery] = useState("");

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
      Promise.resolve().then(() => {
        if (!active) return;
        setErrorMsg("Please sign in to view meeting details.");
        setLoading(false);
      });
      return () => {
        active = false;
      };
    }

    fetch(`${API_BASE}/api/meetings/${encodeURIComponent(meetingId)}`, {
      headers: { Authorization: `Bearer ${token}` },
    })
      .then(async (res) => {
        if (!res.ok) {
          const err = await res.json().catch(() => ({}));
          throw new Error(err.detail || "Could not load meeting.");
        }
        return res.json();
      })
      .then((data: MeetingDetail) => {
        if (!active) return;
        setMeeting(data);
        setSelectedTemplate(data.template || "general");
      })
      .catch((err) => {
        if (active) {
          setErrorMsg(err instanceof Error ? err.message : "Failed to load meeting.");
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [meetingId]);

  useEffect(() => {
    const activeStatuses = new Set(["queued", "ingesting", "transcribing", "processing", "writing_notion"]);
    if (!meeting?.meeting_id || !activeStatuses.has(meeting.status)) {
      return;
    }
    const token = getAuthToken();
    if (!token) return;

    let cancelled = false;
    const poll = () => {
      fetch(`${API_BASE}/api/meetings/${encodeURIComponent(meeting.meeting_id)}`, {
        headers: { Authorization: `Bearer ${token}` },
      })
        .then((res) => (res.ok ? res.json() : null))
        .then((data: MeetingDetail | null) => {
          if (!cancelled && data) {
            setMeeting(data);
          }
        })
        .catch(() => {
          /* retry on next interval */
        });
    };

    const timer = window.setInterval(poll, 4000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [meeting?.meeting_id, meeting?.status]);

  const handleCopyMarkdown = async () => {
    if (!meeting) return;
    try {
      await navigator.clipboard.writeText(buildMarkdown(meeting));
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      /* ignore clipboard error */
    }
  };

  const handleExport = async (format: "md" | "txt" | "srt") => {
    if (!meeting || exportingFormat) return;
    const token = getAuthToken();
    if (!token) return;
    setExportingFormat(format);
    setActionMsg(null);
    try {
      const res = await fetch(
        `${API_BASE}/api/meetings/${encodeURIComponent(meeting.meeting_id)}/export?format=${format}`,
        { headers: { Authorization: `Bearer ${token}` } }
      );
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || `Failed to export .${format}`);
      }
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      const baseName = meeting.title.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "meeting";
      a.download = `${baseName}.${format}`;
      a.click();
      URL.revokeObjectURL(url);
      setActionMsg({ type: "success", text: `Downloaded ${baseName}.${format}` });
    } catch (err) {
      if (format === "md") {
        const blob = new Blob([buildMarkdown(meeting)], { type: "text/markdown;charset=utf-8" });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = `${meeting.title.toLowerCase().replace(/[^a-z0-9]+/g, "-") || "meeting"}.md`;
        a.click();
        URL.revokeObjectURL(url);
      } else {
        setActionMsg({
          type: "error",
          text: err instanceof Error ? err.message : `Could not export .${format}.`,
        });
      }
    } finally {
      setExportingFormat(null);
    }
  };

  const handleRegenerate = async () => {
    if (!meeting || regenerating) return;
    const token = getAuthToken();
    if (!token) return;
    setRegenerating(true);
    setActionMsg(null);
    try {
      const res = await fetch(
        `${API_BASE}/api/meetings/${encodeURIComponent(meeting.meeting_id)}/regenerate`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Authorization: `Bearer ${token}`,
          },
          body: JSON.stringify({ template: selectedTemplate }),
        }
      );
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || "Could not regenerate summary.");
      }
      const updated = (await res.json()) as MeetingDetail;
      setMeeting(updated);
      setSelectedTemplate(updated.template || selectedTemplate);
      setActionMsg({
        type: "success",
        text: `Regenerated with "${updated.template_label || selectedTemplate}" template.`,
      });
    } catch (err) {
      setActionMsg({
        type: "error",
        text: err instanceof Error ? err.message : "Failed to regenerate summary.",
      });
    } finally {
      setRegenerating(false);
    }
  };

  const updateShareSettings = async (patch: {
    is_public: boolean;
    include_transcript: boolean;
    include_tasks: boolean;
    rotate_slug?: boolean;
  }) => {
    if (!meeting || shareSaving) return;
    const token = getAuthToken();
    if (!token) return;
    setShareSaving(true);
    setActionMsg(null);
    try {
      const res = await fetch(
        `${API_BASE}/api/meetings/${encodeURIComponent(meeting.meeting_id)}/share`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Authorization: `Bearer ${token}`,
          },
          body: JSON.stringify(patch),
        }
      );
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || "Failed to update share settings.");
      }
      const data = await res.json();
      setMeeting((prev) => (prev ? { ...prev, ...data } : prev));
      setActionMsg({
        type: "success",
        text: patch.rotate_slug
          ? "Generated a fresh share link."
          : data.is_public
            ? "Public recap link is live."
            : "Public recap link disabled.",
      });
    } catch (err) {
      setActionMsg({
        type: "error",
        text: err instanceof Error ? err.message : "Failed to update share settings.",
      });
    } finally {
      setShareSaving(false);
    }
  };

  const handleCopyShareUrl = async () => {
    if (!meeting?.share_slug) return;
    const fullUrl = `${window.location.origin}/share/${meeting.share_slug}`;
    try {
      await navigator.clipboard.writeText(fullUrl);
      setCopiedShare(true);
      setTimeout(() => setCopiedShare(false), 1800);
    } catch {
      /* ignore clipboard error */
    }
  };

  const handleDelete = async () => {
    if (!meeting || deleting) return;
    const token = getAuthToken();
    if (!token) return;
    setDeleting(true);
    try {
      const res = await fetch(`${API_BASE}/api/meetings/${encodeURIComponent(meeting.meeting_id)}`, {
        method: "DELETE",
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || "Failed to delete meeting.");
      }
      router.push("/home");
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to delete meeting.");
      setDeleting(false);
    }
  };

  const filteredTranscript = meeting?.transcript
    ? meeting.transcript
        .split("\n")
        .filter((line) =>
          !transcriptQuery.trim()
            ? true
            : line.toLowerCase().includes(transcriptQuery.trim().toLowerCase())
        )
        .join("\n")
    : "";

  if (loading) {
    return (
      <div className={styles.page}>
        <p className={styles.loadingText}>Loading meeting notes…</p>
      </div>
    );
  }

  if (errorMsg || !meeting) {
    return (
      <div className={styles.page}>
        <Link href="/home" className={styles.backLink}>← Back to Meeting Notes</Link>
        <div className={styles.errorCard}>
          <h1>Unable to load meeting</h1>
          <p>{errorMsg || "Meeting not found."}</p>
          <Link href="/signin" className={styles.primaryBtn}>Sign in</Link>
        </div>
      </div>
    );
  }

  const shareFullUrl =
    meeting.share_slug && typeof window !== "undefined"
      ? `${window.location.origin}/share/${meeting.share_slug}`
      : meeting.share_slug
        ? `/share/${meeting.share_slug}`
        : "";

  return (
    <div className={styles.page}>
      <div className={styles.topRow}>
        <Link href="/home" className={styles.backLink}>← Back to Meeting Notes</Link>
        <div className={styles.actions}>
          <button type="button" className={styles.secondaryBtn} onClick={() => void handleCopyMarkdown()}>
            {copied ? <CheckIcon width={14} height={14} /> : <CopyIcon width={14} height={14} />}
            <span>{copied ? "Copied MD" : "Copy MD"}</span>
          </button>
          <button
            type="button"
            className={styles.secondaryBtn}
            onClick={() => void handleExport("md")}
            disabled={exportingFormat !== null}
          >
            {exportingFormat === "md" ? "Exporting…" : "Export .md"}
          </button>
          <button
            type="button"
            className={styles.secondaryBtn}
            onClick={() => void handleExport("txt")}
            disabled={exportingFormat !== null}
          >
            {exportingFormat === "txt" ? "Exporting…" : "Export .txt"}
          </button>
          <button
            type="button"
            className={styles.secondaryBtn}
            onClick={() => void handleExport("srt")}
            disabled={exportingFormat !== null}
          >
            {exportingFormat === "srt" ? "Exporting…" : "Export .srt"}
          </button>
          <button
            type="button"
            className={meeting.is_public ? styles.shareActiveBtn : styles.secondaryBtn}
            onClick={() => setShareOpen((open) => !open)}
          >
            <LinkIcon width={14} height={14} />
            <span>{meeting.is_public ? "Shared" : "Share"}</span>
          </button>
          {meeting.notion_url && (
            <a
              href={meeting.notion_url}
              target="_blank"
              rel="noreferrer"
              className={styles.primaryBtn}
            >
              Open in Notion <ArrowRightIcon width={14} height={14} />
            </a>
          )}
          <button
            type="button"
            className={styles.deleteBtn}
            onClick={() => void handleDelete()}
            disabled={deleting}
          >
            <TrashIcon width={14} height={14} />
            <span>{deleting ? "Deleting…" : "Delete"}</span>
          </button>
        </div>
      </div>

      {actionMsg && (
        <div
          className={`${styles.feedbackBanner} ${
            actionMsg.type === "error" ? styles.feedbackError : styles.feedbackSuccess
          }`}
          role="status"
        >
          <span>{actionMsg.text}</span>
          <button type="button" onClick={() => setActionMsg(null)} aria-label="Dismiss">×</button>
        </div>
      )}

      {shareOpen && (
        <section className={styles.sharePanel} aria-label="Share recap settings">
          <div className={styles.shareHeader}>
            <div>
              <h2>Public Recap Link</h2>
              <p className={styles.shareSub}>
                Share a read-only Yukt.ai summary page with teammates or clients — no sign-in needed.
              </p>
            </div>
            <button
              type="button"
              className={meeting.is_public ? styles.revokeBtn : styles.primaryBtn}
              disabled={shareSaving}
              onClick={() =>
                void updateShareSettings({
                  is_public: !meeting.is_public,
                  include_transcript: Boolean(meeting.share_include_transcript),
                  include_tasks: meeting.share_include_tasks !== false,
                })
              }
            >
              {shareSaving
                ? "Saving…"
                : meeting.is_public
                  ? "Disable link"
                  : "Enable public link"}
            </button>
          </div>

          <div className={styles.shareToggles}>
            <label className={styles.toggleLabel}>
              <input
                type="checkbox"
                checked={meeting.share_include_tasks !== false}
                disabled={shareSaving}
                onChange={(e) =>
                  void updateShareSettings({
                    is_public: Boolean(meeting.is_public),
                    include_transcript: Boolean(meeting.share_include_transcript),
                    include_tasks: e.target.checked,
                  })
                }
              />
              <span>Include action items</span>
            </label>
            <label className={styles.toggleLabel}>
              <input
                type="checkbox"
                checked={Boolean(meeting.share_include_transcript)}
                disabled={shareSaving}
                onChange={(e) =>
                  void updateShareSettings({
                    is_public: Boolean(meeting.is_public),
                    include_transcript: e.target.checked,
                    include_tasks: meeting.share_include_tasks !== false,
                  })
                }
              />
              <span>Include transcript</span>
            </label>
          </div>

          {meeting.is_public && meeting.share_slug && (
            <div className={styles.shareLinkRow}>
              <input
                type="text"
                readOnly
                value={shareFullUrl}
                className={styles.shareInput}
                aria-label="Public recap URL"
              />
              <button type="button" className={styles.secondaryBtn} onClick={() => void handleCopyShareUrl()}>
                {copiedShare ? <CheckIcon width={14} height={14} /> : <CopyIcon width={14} height={14} />}
                <span>{copiedShare ? "Copied" : "Copy link"}</span>
              </button>
              <a
                href={`/share/${meeting.share_slug}`}
                target="_blank"
                rel="noreferrer"
                className={styles.secondaryBtn}
              >
                Open preview <ArrowRightIcon width={13} height={13} />
              </a>
              <button
                type="button"
                className={styles.secondaryBtn}
                disabled={shareSaving}
                onClick={() =>
                  void updateShareSettings({
                    is_public: true,
                    include_transcript: Boolean(meeting.share_include_transcript),
                    include_tasks: meeting.share_include_tasks !== false,
                    rotate_slug: true,
                  })
                }
              >
                Rotate link
              </button>
            </div>
          )}
        </section>
      )}

      <header className={styles.heroCard}>
        <div className={styles.metaRow}>
          <span className={styles.sourcePill}>{formatSourceLabel(meeting.source)}</span>
          <span className={styles.templateHeroPill}>
            {meeting.template_label || "Executive Brief"}
          </span>
          <span
            className={`${styles.statusPill} ${
              meeting.status === "completed"
                ? styles.statusDone
                : meeting.status === "failed"
                  ? styles.statusFailed
                  : styles.statusPending
            }`}
          >
            {meeting.status}
          </span>
          {meeting.sentiment && <span className={styles.metaText}>Sentiment: {meeting.sentiment}</span>}
          {meeting.start_time && (
            <span className={styles.metaText}>{new Date(meeting.start_time).toLocaleString()}</span>
          )}
        </div>
        <h1 className={styles.title}>{meeting.title}</h1>
        {meeting.tldr && <p className={styles.tldr}>{meeting.tldr}</p>}
        {meeting.key_topics && meeting.key_topics.length > 0 && (
          <div className={styles.topics}>
            {meeting.key_topics.map((topic) => (
              <span key={topic} className={styles.topicChip}>{topic}</span>
            ))}
          </div>
        )}
      </header>

      <div className={styles.templateBar}>
        <div className={styles.templateBarText}>
          <strong>Summary Template</strong>
          <span>
            Switch formats and re-extract notes directly from the stored transcript — no re-upload needed.
          </span>
        </div>
        <div className={styles.templateControls}>
          <select
            value={selectedTemplate}
            onChange={(e) => setSelectedTemplate(e.target.value)}
            className={styles.templateSelect}
            aria-label="Choose template to regenerate summary"
          >
            {templates.map((tpl) => (
              <option key={tpl.id} value={tpl.id}>
                {tpl.label}
              </option>
            ))}
          </select>
          <button
            type="button"
            className={styles.primaryBtn}
            onClick={() => void handleRegenerate()}
            disabled={regenerating || !meeting.transcript}
            title={!meeting.transcript ? "Transcript required to regenerate" : "Re-run AI extraction"}
          >
            <SparklesIcon width={14} height={14} />
            <span>{regenerating ? "Regenerating…" : "Regenerate"}</span>
          </button>
        </div>
      </div>

      {meeting.errors && meeting.errors.length > 0 && (
        <div className={styles.warnBox}>
          <strong>Pipeline notes:</strong> {meeting.errors.join(" • ")}
        </div>
      )}

      <div className={styles.grid}>
        <section className={styles.card}>
          <h2><SparklesIcon width={16} height={16} /> Full Summary</h2>
          <p className={styles.bodyText}>
            {meeting.full_summary || meeting.tldr || "No summary stored yet."}
          </p>
        </section>

        <section className={styles.card}>
          <h2>Decisions ({meeting.decisions?.length || 0})</h2>
          {meeting.decisions && meeting.decisions.length > 0 ? (
            <ul className={styles.list}>
              {meeting.decisions.map((dec, idx) => (
                <li key={dec.decision_id || idx} className={styles.listItem}>
                  <strong>{dec.description}</strong>
                  {dec.rationale && <span className={styles.itemMeta}>{dec.rationale}</span>}
                </li>
              ))}
            </ul>
          ) : (
            <p className={styles.emptyText}>No decisions captured for this meeting.</p>
          )}
        </section>
      </div>

      <section className={styles.card}>
        <h2>Action Items ({meeting.action_items?.length || 0})</h2>
        {meeting.action_items && meeting.action_items.length > 0 ? (
          <div className={styles.taskGrid}>
            {meeting.action_items.map((item, idx) => (
              <div key={item.task_id || idx} className={styles.taskRow}>
                <span className={styles.taskTitle}>{item.description}</span>
                <div className={styles.taskMeta}>
                  {item.owner && <span>Owner: {item.owner}</span>}
                  {item.deadline && <span>Due: {item.deadline}</span>}
                  {item.priority && <span className={styles.priorityChip}>{item.priority}</span>}
                </div>
              </div>
            ))}
          </div>
        ) : (
          <p className={styles.emptyText}>No action items extracted for this meeting.</p>
        )}
      </section>

      <section className={styles.card}>
        <div className={styles.transcriptHeader}>
          <h2>Transcript</h2>
          <input
            type="text"
            value={transcriptQuery}
            onChange={(e) => setTranscriptQuery(e.target.value)}
            placeholder="Filter transcript…"
            className={styles.transcriptSearch}
          />
        </div>
        {meeting.transcript ? (
          <pre className={styles.transcriptBox}>
            {filteredTranscript || "No matching lines."}
          </pre>
        ) : (
          <p className={styles.emptyText}>
            No transcript stored yet. Transcripts appear once batch processing completes.
          </p>
        )}
      </section>
    </div>
  );
}
