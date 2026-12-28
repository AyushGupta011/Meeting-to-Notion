"use client";

import { useEffect, useState } from "react";
import Image from "next/image";
import Link from "next/link";
import { useParams } from "next/navigation";
import { API_BASE, formatSourceLabel, type SharedMeeting } from "@/lib/api";
import { ArrowRightIcon, SparklesIcon } from "@/components/Icons";
import Footer from "@/components/Footer";
import styles from "./share.module.css";

export default function SharedMeetingPage() {
  const params = useParams<{ slug: string }>();
  const slug = params?.slug ? decodeURIComponent(params.slug) : "";

  const [data, setData] = useState<SharedMeeting | null>(null);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [transcriptQuery, setTranscriptQuery] = useState("");

  useEffect(() => {
    let active = true;
    fetch(`${API_BASE}/api/share/${encodeURIComponent(slug)}`)
      .then(async (res) => {
        if (!res.ok) {
          const err = await res.json().catch(() => ({}));
          throw new Error(err.detail || "This shared recap is unavailable or has been disabled.");
        }
        return res.json();
      })
      .then((payload: SharedMeeting) => {
        if (active) setData(payload);
      })
      .catch((err) => {
        if (active) {
          setErrorMsg(
            err instanceof Error ? err.message : "Could not load this shared recap."
          );
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [slug]);

  const filteredTranscript = data?.transcript
    ? data.transcript
        .split("\n")
        .filter((line) =>
          !transcriptQuery.trim()
            ? true
            : line.toLowerCase().includes(transcriptQuery.trim().toLowerCase())
        )
        .join("\n")
    : "";

  return (
    <div className={styles.shell}>
      <header className={styles.navbar}>
        <Link href="/" className={styles.brand}>
          <span className={styles.logoBadge}>
            <Image src="/logo.png" alt="Yukt" width={24} height={24} />
          </span>
          <span className={styles.brandText}>yukt</span>
        </Link>

        <span className={styles.sharedBadge}>
          <SparklesIcon width={13} height={13} />
          Summarized with Yukt.ai
        </span>

        <div className={styles.navActions}>
          <Link href="/signin" className={styles.loginLink}>Log in</Link>
          <Link href="/signup" className={styles.ctaBtn}>Start for free</Link>
        </div>
      </header>

      <main className={styles.main}>
        {loading ? (
          <div className={styles.stateCard}>
            <p className={styles.loadingText}>Loading shared meeting recap…</p>
          </div>
        ) : errorMsg || !data ? (
          <div className={styles.stateCard}>
            <h1 className={styles.errorTitle}>Recap unavailable</h1>
            <p className={styles.errorText}>
              {errorMsg || "This link may have been disabled or expired."}
            </p>
            <Link href="/" className={styles.ctaBtn}>
              Explore Yukt.ai <ArrowRightIcon width={14} height={14} />
            </Link>
          </div>
        ) : (
          <div className={styles.content}>
            <section className={styles.heroCard}>
              <div className={styles.metaRow}>
                <span className={styles.sourcePill}>{formatSourceLabel(data.source)}</span>
                <span className={styles.templatePill}>{data.template_label}</span>
                {data.sentiment && (
                  <span className={styles.metaText}>Sentiment: {data.sentiment}</span>
                )}
                {data.start_time && (
                  <span className={styles.metaText}>
                    {new Date(data.start_time).toLocaleString([], {
                      month: "short",
                      day: "numeric",
                      year: "numeric",
                      hour: "numeric",
                      minute: "2-digit",
                    })}
                  </span>
                )}
                {data.duration_minutes ? (
                  <span className={styles.metaText}>
                    {Math.max(1, Math.round(data.duration_minutes))} min
                  </span>
                ) : null}
              </div>

              <h1 className={styles.title}>{data.title}</h1>
              {data.tldr && <p className={styles.tldr}>{data.tldr}</p>}

              {data.key_topics && data.key_topics.length > 0 && (
                <div className={styles.topics}>
                  {data.key_topics.map((topic) => (
                    <span key={topic} className={styles.topicChip}>{topic}</span>
                  ))}
                </div>
              )}
            </section>

            <div className={styles.grid}>
              <section className={styles.card}>
                <h2>
                  <SparklesIcon width={16} height={16} /> Full Summary
                </h2>
                <p className={styles.bodyText}>
                  {data.full_summary || data.tldr || "No summary available."}
                </p>
              </section>

              <section className={styles.card}>
                <h2>Decisions ({data.decisions?.length || 0})</h2>
                {data.decisions && data.decisions.length > 0 ? (
                  <ul className={styles.list}>
                    {data.decisions.map((dec, idx) => (
                      <li key={dec.decision_id || idx} className={styles.listItem}>
                        <strong>{dec.description}</strong>
                        {dec.rationale && (
                          <span className={styles.itemMeta}>{dec.rationale}</span>
                        )}
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className={styles.emptyText}>No decisions captured for this meeting.</p>
                )}
              </section>
            </div>

            {data.includes_tasks && (
              <section className={styles.card}>
                <h2>Action Items ({data.action_items?.length || 0})</h2>
                {data.action_items && data.action_items.length > 0 ? (
                  <div className={styles.taskGrid}>
                    {data.action_items.map((item, idx) => (
                      <div key={item.task_id || idx} className={styles.taskRow}>
                        <span className={styles.taskTitle}>{item.description}</span>
                        <div className={styles.taskMeta}>
                          {item.owner && <span>Owner: {item.owner}</span>}
                          {item.deadline && <span>Due: {item.deadline}</span>}
                          {item.priority && (
                            <span className={styles.priorityChip}>{item.priority}</span>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                ) : (
                  <p className={styles.emptyText}>No action items listed.</p>
                )}
              </section>
            )}

            {data.includes_transcript && (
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
                {data.transcript ? (
                  <pre className={styles.transcriptBox}>
                    {filteredTranscript || "No matching lines."}
                  </pre>
                ) : (
                  <p className={styles.emptyText}>No transcript available.</p>
                )}
              </section>
            )}

            <section className={styles.promoBox}>
              <div>
                <h3>Turn every call into clean notes &amp; Notion tasks</h3>
                <p>
                  Record Meet, Zoom, or upload recordings with templates, exports, and AI chat citations.
                </p>
              </div>
              <Link href="/signup" className={styles.promoBtn}>
                Try Yukt.ai free <ArrowRightIcon width={14} height={14} />
              </Link>
            </section>
          </div>
        )}
      </main>

      <Footer />
    </div>
  );
}
