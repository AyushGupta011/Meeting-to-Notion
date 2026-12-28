"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import {
  ArrowRightIcon,
  CheckIcon,
  MicIcon,
  PlugIcon,
  SparklesIcon,
} from "./Icons";
import { AnimatedCounter, ScrollReveal } from "./Reveal";
import ScrambleText from "./ScrambleText";
import styles from "./LandingMotionSections.module.css";

const MARQUEE_ITEMS = [
  "Google Meet",
  "Zoom Recordings",
  "Notion Sync",
  "Deepgram Nova-2",
  "AssemblyAI",
  "Chrome Extension",
  "LangGraph Agents",
  "Vector Memory",
  "AI Meeting Chat",
];

export function PlatformMarquee() {
  return (
    <section className={styles.marqueeSection} aria-label="Supported platforms">
      <div className={styles.marqueeLabel}>Works seamlessly with your meeting stack</div>
      <div className={styles.marqueeViewport}>
        <div className={styles.marqueeTrack}>
          {[...MARQUEE_ITEMS, ...MARQUEE_ITEMS].map((item, idx) => (
            <span key={`${item}-${idx}`} className={styles.marqueeChip}>
              <span className={styles.marqueeDot} aria-hidden="true" />
              {item}
            </span>
          ))}
        </div>
      </div>
    </section>
  );
}

const PIPELINE_STEPS = [
  {
    step: "01",
    label: "Capture",
    title: "Record calls or upload audio in one click",
    desc: "Capture Google Meet and browser tab audio with the Chrome extension, receive Zoom webhooks, or upload mp4, m4a, mp3, wav, or webm recordings.",
    icon: "mic" as const,
  },
  {
    step: "02",
    label: "Extract",
    title: "AI agents structure every decision & task",
    desc: "LangGraph agents transcribe speech, detect speakers, pull key topics and sentiment, and match action-item owners using past meeting context.",
    icon: "sparkles" as const,
  },
  {
    step: "03",
    label: "Sync & Ask",
    title: "Land notes in Notion & chat with memory",
    desc: "Summaries and tasks sync directly to your chosen Notion databases while vector memory powers instant Q&A inside AI Chat.",
    icon: "plug" as const,
  },
];

export function HowItWorksSection() {
  const [activeIndex, setActiveIndex] = useState(0);
  const [paused, setPaused] = useState(false);

  useEffect(() => {
    if (paused) return;
    const timer = window.setInterval(() => {
      setActiveIndex((prev) => (prev + 1) % PIPELINE_STEPS.length);
    }, 4500);
    return () => window.clearInterval(timer);
  }, [paused]);

  const current = PIPELINE_STEPS[activeIndex];

  return (
    <section
      id="how-it-works"
      className={styles.pipelineSection}
      onMouseEnter={() => setPaused(true)}
      onMouseLeave={() => setPaused(false)}
    >
      <div className={styles.pipelineInner}>
        <ScrollReveal className={styles.pipelineHeader}>
          <span className={styles.sectionEyebrow}>Automated Pipeline</span>
          <h2 className={styles.pipelineHeadline}>
            <ScrambleText text="From raw audio to " speed={0.65} />
            <span>
              <ScrambleText text="ready-to-ship notes" speed={0.65} />
            </span>
          </h2>
          <p className={styles.pipelineSub}>
            Click any stage below to watch how Yukt processes every meeting automatically.
          </p>
        </ScrollReveal>

        <div className={styles.pipelineGrid}>
          {/* Interactive Stepper */}
          <div className={styles.stepsCol} role="tablist" aria-label="Workflow steps">
            {PIPELINE_STEPS.map((item, idx) => {
              const active = idx === activeIndex;
              return (
                <button
                  key={item.step}
                  type="button"
                  role="tab"
                  aria-selected={active}
                  onClick={() => setActiveIndex(idx)}
                  className={`${styles.stepCard} ${active ? styles.stepCardActive : ""}`}
                >
                  <div className={styles.stepTop}>
                    <span className={styles.stepNum}>{item.step}</span>
                    <span className={styles.stepLabel}>{item.label}</span>
                  </div>
                  <h3 className={styles.stepTitle}>{item.title}</h3>
                  <p className={styles.stepDesc}>{item.desc}</p>
                  {active && (
                    <div className={styles.stepProgressTrack} aria-hidden="true">
                      <div
                        className={`${styles.stepProgressFill} ${
                          paused ? styles.stepProgressPaused : ""
                        }`}
                      />
                    </div>
                  )}
                </button>
              );
            })}
          </div>

          {/* Animated Stage Visual */}
          <div className={styles.stageCard}>
            <div className={styles.stageGlow} aria-hidden="true" />
            <div key={current.step} className={styles.stageContent}>
              <div className={styles.stageBadge}>
                {current.icon === "mic" && <MicIcon width={14} height={14} />}
                {current.icon === "sparkles" && <SparklesIcon width={14} height={14} />}
                {current.icon === "plug" && <PlugIcon width={14} height={14} />}
                <span>
                  Stage {current.step} • {current.label}
                </span>
              </div>

              {activeIndex === 0 && (
                <div className={styles.visualCapture}>
                  <div className={styles.micOrb}>
                    <span className={styles.pingRing} />
                    <span className={styles.pingRingDelay} />
                    <div className={styles.micCore}>
                      <MicIcon width={26} height={26} />
                    </div>
                  </div>
                  <div className={styles.liveBars} aria-hidden="true">
                    <span /><span /><span /><span /><span /><span /><span /><span /><span />
                  </div>
                  <p className={styles.stageCaption}>
                    Capturing tab audio • <strong>meeting_recording.webm</strong>
                  </p>
                  <div className={styles.formatRow}>
                    <span>MP4</span>
                    <span>M4A</span>
                    <span>MP3</span>
                    <span>WAV</span>
                    <span>WEBM</span>
                  </div>
                </div>
              )}

              {activeIndex === 1 && (
                <div className={styles.visualExtract}>
                  <div className={styles.extractRow}>
                    <span className={styles.extractTag}>TL;DR</span>
                    <span>Launch checklist approved; OAuth callbacks verified.</span>
                  </div>
                  <div className={styles.extractRow} style={{ animationDelay: "120ms" }}>
                    <span className={styles.extractTagAlt}>Decision</span>
                    <span>Deploy API on Render Free with Neon &amp; Upstash.</span>
                  </div>
                  <div className={styles.extractRow} style={{ animationDelay: "240ms" }}>
                    <span className={styles.extractTag}>Task</span>
                    <span>Update CORS origins &amp; push staging build — Arjun</span>
                  </div>
                  <div className={styles.extractRow} style={{ animationDelay: "360ms" }}>
                    <span className={styles.extractTagAlt}>Memory</span>
                    <span>Linked to 2 past Sprint Planning summaries</span>
                  </div>
                </div>
              )}

              {activeIndex === 2 && (
                <div className={styles.visualSync}>
                  <div className={styles.syncFlow}>
                    <div className={styles.syncNode}>Yukt AI</div>
                    <div className={styles.syncBeam} aria-hidden="true">
                      <span className={styles.syncPulse} />
                    </div>
                    <div className={styles.syncNodeAlt}>Notion DB</div>
                  </div>
                  <div className={styles.syncConfirm}>
                    <CheckIcon width={16} height={16} />
                    <span>Meetings &amp; Tasks databases updated</span>
                  </div>
                  <Link href="/chat" className={styles.stageLink}>
                    Ask AI Chat about this call
                    <ArrowRightIcon width={15} height={15} />
                  </Link>
                </div>
              )}
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}

const METRICS = [
  { value: 5, suffix: "", label: "Media formats supported", detail: "MP4, M4A, MP3, WAV & WEBM" },
  { value: 4, suffix: "", label: "Specialized AI agents", detail: "Summary, tasks, decisions & memory" },
  { value: 3, suffix: "", label: "Capture entry points", detail: "Meet extension, Zoom & uploads" },
  { value: 100, suffix: "%", label: "Automated Notion sync", detail: "OAuth multi-database routing" },
];

export function MetricsStrip() {
  return (
    <section className={styles.metricsSection} aria-label="Platform capabilities">
      <div className={styles.metricsGlow} aria-hidden="true" />
      <div className={styles.metricsInner}>
        {METRICS.map((metric, idx) => (
          <ScrollReveal
            key={metric.label}
            delay={idx * 90}
            direction="up"
            className={styles.metricCard}
          >
            <div className={styles.metricNumber}>
              <AnimatedCounter target={metric.value} suffix={metric.suffix} />
            </div>
            <div className={styles.metricLabel}>{metric.label}</div>
            <div className={styles.metricDetail}>{metric.detail}</div>
          </ScrollReveal>
        ))}
      </div>
    </section>
  );
}
