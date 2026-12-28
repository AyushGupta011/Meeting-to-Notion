"use client";

import Link from "next/link";
import { useState } from "react";
import { ArrowRightIcon, CheckIcon, SparklesIcon } from "./Icons";
import ScrambleText from "./ScrambleText";
import styles from "./PromoAccordion.module.css";

interface PromoOption {
  id: string;
  title: string;
  description: string;
  highlight: string;
  href: string;
  ctaLabel: string;
}

const PROMO_OPTIONS: PromoOption[] = [
  {
    id: "live-transcription",
    title: "Live Transcription",
    description:
      "Capture every word in real time with multi-language speaker detection across Google Meet, Zoom, and uploaded audio or video files.",
    highlight: "Powered by Deepgram & AssemblyAI",
    href: "/home",
    ctaLabel: "Open workspace",
  },
  {
    id: "ai-summaries",
    title: "Instant AI Summaries",
    description:
      "LangGraph extraction agents turn hour-long calls into crisp TL;DR briefs, key topics, sentiment signals, and structured decisions.",
    highlight: "Decisions & TL;DR extracted automatically",
    href: "/home",
    ctaLabel: "See dashboard",
  },
  {
    id: "notion-sync",
    title: "Notion Sync",
    description:
      "Connect your Notion account via OAuth and pick your exact Meetings and Tasks databases so notes land right where your team works.",
    highlight: "Multi-database OAuth integration",
    href: "/integrations",
    ctaLabel: "Connect Notion",
  },
  {
    id: "action-items",
    title: "Action Item Tracking",
    description:
      "Automatically spot follow-ups, assign owners from recurring meeting context, and keep every team deliverable visible after the call.",
    highlight: "Smart recurring owner matching",
    href: "/home",
    ctaLabel: "View action items",
  },
  {
    id: "cross-meeting-chat",
    title: "AI Meeting Chat",
    description:
      "Search across past meeting summaries with vector memory and ask Yukt AI anything — from sprint blockers to client commitments.",
    highlight: "Context-aware Q&A from past calls",
    href: "/chat",
    ctaLabel: "Launch AI Chat",
  },
  {
    id: "chrome-extension",
    title: "Chrome Capture",
    description:
      "Record browser tab meetings with one click, sync auth seamlessly with your web account, and queue processing in the background.",
    highlight: "Supports mp4, m4a, mp3, wav & webm",
    href: "/signup",
    ctaLabel: "Get started free",
  },
];

export default function PromoAccordion() {
  // Open the first row by default (matching the reference showcase); click + to toggle any option.
  const [openIds, setOpenIds] = useState<string[]>([
    "live-transcription",
    "ai-summaries",
    "notion-sync",
  ]);

  const toggleItem = (id: string) => {
    setOpenIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]
    );
  };

  const allExpanded = openIds.length === PROMO_OPTIONS.length;

  const toggleAll = () => {
    setOpenIds(allExpanded ? [] : PROMO_OPTIONS.map((item) => item.id));
  };

  return (
    <section id="promo" className={styles.promoSection} aria-labelledby="promo-heading">
      {/* Dynamic diagonal accent backdrop matching reference energy */}
      <div className={styles.limeAccent} aria-hidden="true" />
      <svg
        className={styles.swooshLines}
        viewBox="0 0 1200 520"
        preserveAspectRatio="none"
        aria-hidden="true"
      >
        <path
          d="M520 510 C560 320, 620 120, 690 -20"
          fill="none"
          stroke="rgba(255,255,255,0.28)"
          strokeWidth="2.5"
        />
        <path
          d="M585 520 C650 280, 740 80, 810 -15"
          fill="none"
          stroke="rgba(255,255,255,0.22)"
          strokeWidth="2"
        />
        <path
          d="M660 520 C750 260, 880 70, 960 -10"
          fill="none"
          stroke="rgba(255,255,255,0.18)"
          strokeWidth="2"
        />
        <path
          d="M910 520 C1000 310, 1085 170, 1180 40"
          fill="none"
          stroke="rgba(29,99,184,0.45)"
          strokeWidth="4"
        />
        <path
          d="M990 520 C1070 330, 1140 205, 1220 90"
          fill="none"
          stroke="rgba(29,99,184,0.3)"
          strokeWidth="3"
        />
      </svg>

      <div className={styles.inner}>
        {/* Top Promo Banner */}
        <div className={styles.heroGrid}>
          <div className={styles.heroCopy}>
            <span className={styles.eyebrow}>
              <SparklesIcon width={14} height={14} />
              All-in-one meeting workflow
            </span>
            <h2 id="promo-heading" className={styles.headline}>
              <span className={styles.headlineDark}>
                <ScrambleText text="Meetings" speed={0.45} />
              </span>
              <br />
              <span className={styles.headlineLight}>
                <ScrambleText text="Made Easy." speed={0.45} />
              </span>
            </h2>
            <p className={styles.description}>
              Live transcription. AI summaries. Action items. Notion sync and
              cross-meeting chat. Run a high-impact meeting workflow built to save
              your team hours every week.
            </p>
            <div className={styles.ctaRow}>
              <Link href="/pricing" className={styles.promoCta}>
                Choose your plan
              </Link>
              <Link href="/signup" className={styles.promoSecondary}>
                Start free
                <ArrowRightIcon width={16} height={16} />
              </Link>
            </div>
          </div>

          {/* Right visual showcase card */}
          <div className={styles.visualCol} aria-hidden="true">
            <div className={styles.showcaseCard}>
              <div className={styles.showcaseTop}>
                <span className={styles.liveBadge}>
                  <span className={styles.liveDot} />
                  LIVE PIPELINE
                </span>
                <span className={styles.durationTag}>42:18</span>
              </div>
              <div className={styles.showcaseTitle}>Product Sync — Q4 Launch</div>
              <div className={styles.transcriptPreview}>
                <p>
                  <strong>Maya:</strong> Let&apos;s ship the Notion sync picker first
                  and verify OAuth callbacks.
                </p>
                <p>
                  <strong>Arjun:</strong> Agreed — I&apos;ll update CORS origins and
                  push the staging build today.
                </p>
              </div>
              <div className={styles.showcaseChips}>
                <span className={styles.chipItem}>
                  <CheckIcon width={12} height={12} /> 3 action items
                </span>
                <span className={styles.chipItem}>
                  <CheckIcon width={12} height={12} /> Notion synced
                </span>
              </div>
            </div>

            <div className={styles.floatingStat}>
              <span className={styles.statValue}>6×</span>
              <span className={styles.statLabel}>Faster follow-ups</span>
            </div>
          </div>
        </div>

        {/* Rounded Dark-Teal Accordion Panel */}
        <div className={styles.accordionPanel}>
          <div className={styles.panelMeta}>
            <span className={styles.panelEyebrow}>
              Click + on any option to explore details
            </span>
            <button
              type="button"
              onClick={toggleAll}
              className={styles.toggleAllBtn}
            >
              {allExpanded ? "Collapse all" : "Expand all"}
            </button>
          </div>

          <div className={styles.accordionGrid}>
            {PROMO_OPTIONS.map((item) => {
              const isOpen = openIds.includes(item.id);
              const contentId = `promo-panel-${item.id}`;
              const triggerId = `promo-trigger-${item.id}`;

              return (
                <article
                  key={item.id}
                  className={`${styles.accordionItem} ${isOpen ? styles.accordionItemOpen : ""}`}
                >
                  <button
                    id={triggerId}
                    type="button"
                    className={styles.accordionHeader}
                    onClick={() => toggleItem(item.id)}
                    aria-expanded={isOpen}
                    aria-controls={contentId}
                  >
                    <span className={styles.accordionTitle}>
                      <ScrambleText text={item.title} speed={0.6} />
                    </span>
                    <span
                      className={`${styles.plusIcon} ${isOpen ? styles.plusIconOpen : ""}`}
                      aria-hidden="true"
                    >
                      +
                    </span>
                  </button>

                  <div className={styles.divider} aria-hidden="true" />

                  <div
                    id={contentId}
                    role="region"
                    aria-labelledby={triggerId}
                    className={`${styles.accordionBody} ${isOpen ? styles.accordionBodyOpen : ""}`}
                  >
                    <div className={styles.accordionBodyInner}>
                      <p className={styles.accordionText}>{item.description}</p>
                      <div className={styles.accordionFooter}>
                        <span className={styles.highlightBadge}>{item.highlight}</span>
                        <Link href={item.href} className={styles.itemLink}>
                          {item.ctaLabel}
                          <ArrowRightIcon width={13} height={13} />
                        </Link>
                      </div>
                    </div>
                  </div>
                </article>
              );
            })}
          </div>
        </div>
      </div>
    </section>
  );
}
