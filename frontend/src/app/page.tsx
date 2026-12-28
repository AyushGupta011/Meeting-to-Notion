"use client";

import Image from "next/image";
import Link from "next/link";
import { useState } from "react";
import {
  ArrowRightIcon,
  CheckIcon,
  HashIcon,
  MicIcon,
  SparklesIcon,
} from "@/components/Icons";
import PromoAccordion from "@/components/PromoAccordion";
import Footer from "@/components/Footer";
import ScrambleText from "@/components/ScrambleText";
import {
  HowItWorksSection,
  MetricsStrip,
  PlatformMarquee,
} from "@/components/LandingMotionSections";
import {
  ScrollProgressBar,
  ScrollReveal,
  SpotlightCard,
} from "@/components/Reveal";
import styles from "./landing.module.css";

const USE_CASES = [
  {
    id: "sales",
    label: "Sales Notetaker",
    headline: "Close deals faster with automatic call notes",
    summary:
      "Capture needs, timelines, budgets, and follow-up tasks from every discovery call and sync straight into Notion.",
  },
  {
    id: "education",
    label: "Education Notetaker",
    headline: "Focus on lectures, never miss key takeaways",
    summary:
      "Turn recorded classes and study group discussions into searchable transcripts, structured outlines, and quiz-ready summaries.",
  },
  {
    id: "media",
    label: "Media Notetaker",
    headline: "Transcribe podcasts, interviews & videos in minutes",
    summary:
      "Upload audio or video files in mp4, m4a, mp3, wav, or webm and pull clean quotes with speaker attribution.",
  },
  {
    id: "product",
    label: "Product Teams",
    headline: "Keep sprint planning decisions connected",
    summary:
      "Cross-meeting memory recalls what was decided last sprint so engineers and PMs stay aligned automatically.",
  },
  {
    id: "recruiting",
    label: "Recruiting Agent",
    headline: "Run fairer, sharper candidate debriefs",
    summary:
      "Summarize interviews consistently with highlights, open questions, and next steps ready for your hiring panel.",
  },
];

export default function LandingPage() {
  const [selectedUseCase, setSelectedUseCase] = useState(USE_CASES[0]);
  const [demoTasks, setDemoTasks] = useState([
    { id: 1, label: "Review Q4 launch metrics with design", done: true },
    { id: 2, label: "Share updated onboarding flow in Notion", done: false },
    { id: 3, label: "Send follow-up recap before Friday", done: true },
  ]);

  const toggleDemoTask = (id: number) => {
    setDemoTasks((prev) =>
      prev.map((task) => (task.id === id ? { ...task, done: !task.done } : task))
    );
  };

  return (
    <div className={styles.container}>
      <ScrollProgressBar />

      {/* Navbar */}
      <nav className={styles.navbar} aria-label="Primary navigation">
        <div className={styles.navLeft}>
          <Link href="/" className={styles.logo}>
            <Image src="/logo.png" alt="Yukt" width={28} height={28} className={styles.logoImg} />
            <span className={styles.logoText}>yukt</span>
          </Link>
          <div className={styles.navLinks}>
            <a href="#how-it-works" className={styles.navLink}>
              <ScrambleText text="How it works" />
            </a>
            <a href="#promo" className={styles.navLink}>
              <ScrambleText text="Platform" />
            </a>
            <a href="#features" className={styles.navLink}>
              <ScrambleText text="Features" />
            </a>
            <Link href="/pricing" className={styles.navLink}>
              <ScrambleText text="Pricing" />
            </Link>
          </div>
        </div>
        <div className={styles.navRight}>
          <a href="#use-cases" className={styles.demoLink}>
            <ScrambleText text="Use cases" />
          </a>
          <Link href="/signin" className={styles.loginLink}>
            Log in
          </Link>
          <Link href="/signup" className={styles.startFreeBtn}>
            Start for free
          </Link>
        </div>
      </nav>

      {/* Hero Section */}
      <main className={styles.hero}>
        <div className={styles.heroContent}>
          <div className={`${styles.heroBadge} ${styles.heroEnter1}`}>
            <SparklesIcon width={14} height={14} />
            AI Meeting &amp; Media Notetaker
          </div>
          <h1 className={`${styles.headline} ${styles.heroEnter2}`}>
            <ScrambleText text="Turn meetings" speed={0.55} />
            <br />
            <ScrambleText text="into " speed={0.4} />
            <span className={styles.headlineAccent}>
              <ScrambleText text="summaries" speed={0.45} />
            </span>
          </h1>
          <p className={`${styles.subheadline} ${styles.heroEnter3}`}>
            Yukt captures Google Meet, Zoom, and uploaded recordings — then builds
            your searchable knowledge base with automated summaries, action items,
            Notion sync, and AI Chat.
          </p>

          <div className={`${styles.heroActions} ${styles.heroEnter4}`}>
            <Link href="/signup" className={`${styles.btnPrimary} ${styles.btnShine}`}>
              Start for free
              <ArrowRightIcon width={16} height={16} />
            </Link>
            <a href="#how-it-works" className={styles.btnOutline}>
              See how it works
            </a>
          </div>

          <div className={`${styles.testimonial} ${styles.heroEnter5}`}>
            <div className={styles.avatar}>TD</div>
            <p className={styles.quote}>
              &ldquo;My team runs almost every standup and client call through Yukt.
              Action items land in Notion before we even close the tab.&rdquo;
              <br />
              <span className={styles.author}>— Product &amp; Ops Teams using Yukt</span>
            </p>
          </div>
        </div>

        {/* Floating Animated Hero Preview */}
        <div className={`${styles.heroVisual} ${styles.heroEnterVisual}`}>
          <div className={styles.visualBox}>
            <div className={styles.orbTop} aria-hidden="true" />
            <div className={styles.orbBottom} aria-hidden="true" />

            <div className={styles.mockupWindow}>
              <div className={styles.mockupHeader}>
                <div className={styles.windowDots}>
                  <span />
                  <span />
                  <span />
                </div>
                <span className={styles.mockupTitle}>Weekly Strategy Sync</span>
                <span className={styles.recPill}>
                  <span className={styles.recDot} />
                  Live
                </span>
              </div>

              <div className={styles.mockupTranscript}>
                <div className={styles.bubbleRow}>
                  <span className={styles.speakerTag}>A</span>
                  <p>
                    Good morning everyone — let&apos;s confirm the Q4 launch scope
                    and assign Notion task owners.
                  </p>
                </div>
                <div className={styles.bubbleRow}>
                  <span className={`${styles.speakerTag} ${styles.speakerAlt}`}>
                    M
                  </span>
                  <p>
                    OAuth callbacks and database selection are green. I&apos;ll send
                    the final QA checklist today.
                  </p>
                </div>
              </div>

              <div className={styles.mockupSummary}>
                <div className={styles.summaryLabel}>
                  <SparklesIcon width={13} height={13} />
                  Instant AI Summary
                </div>
                <ul>
                  <li>
                    <CheckIcon width={13} height={13} />
                    <span>Launch scope locked for Friday release</span>
                  </li>
                  <li>
                    <CheckIcon width={13} height={13} />
                    <span>2 tasks pushed to Notion Tasks DB</span>
                  </li>
                </ul>
              </div>
            </div>
          </div>
        </div>
      </main>

      {/* Infinite Smooth Platform Marquee */}
      <PlatformMarquee />

      {/* Interactive Animated 3-Step Pipeline */}
      <HowItWorksSection />

      {/* Promo + Interactive Accordion Showcase */}
      <PromoAccordion />

      {/* Animated Capability Counters */}
      <MetricsStrip />

      {/* Value Prop */}
      <ScrollReveal className={styles.valueProp}>
        <h2 className={styles.valueHeadline}>
          <ScrambleText text="Like having your own" speed={0.65} />
          <br />
          <ScrambleText text="executive assistant" speed={0.65} />
        </h2>
        <p className={styles.valueSub}>
          Capture meetings from your browser or upload recordings anytime. Yukt
          organizes the full conversation, extracts takeaways, and keeps follow-ups
          synced without missing a beat.
        </p>
        <Link href="/signup" className={styles.btnOutline}>
          Get started free
        </Link>
      </ScrollReveal>

      {/* Feature Grid 1 */}
      <section id="features" className={styles.featureGrid}>
        <ScrollReveal direction="up" delay={0}>
          <SpotlightCard className={`${styles.featureCard} ${styles.bgDarkTeal}`}>
            <h3 className={styles.featureTitleLight}>
              <ScrambleText text="Get instant summaries you can trust" speed={0.8} />
            </h3>
            <p className={styles.featureDescLight}>
              Yukt turns every meeting into a clear brief with decisions, action items,
              topics, and sentiment insights.
            </p>
            <div className={styles.summaryCardMockup}>
              <div className={styles.miniHeader}>TL;DR</div>
              <p className={styles.miniCopy}>
                Team approved the API deployment plan, flagged CORS origin updates,
                and scheduled beta rollout for Monday.
              </p>
              <div className={styles.miniTags}>
                <span>Decisions: 3</span>
                <span>Tasks: 5</span>
                <span>Positive</span>
              </div>
            </div>
          </SpotlightCard>
        </ScrollReveal>

        <ScrollReveal direction="up" delay={120}>
          <SpotlightCard className={`${styles.featureCard} ${styles.bgLightPurple}`}>
            <h3 className={styles.featureTitleDark}>
              <ScrambleText text="See the words, as they're spoken" speed={0.8} />
            </h3>
            <p className={styles.featureDescDark}>
              Live transcription in multiple languages with automatic speaker recognition.
            </p>
            <div className={styles.splitMockup}>
              <span className={styles.chatBubble}>
                Good morning, everyone. Let&apos;s dive into this month&apos;s strategy review…
              </span>
              <span className={styles.chatBubbleRight}>
                Sure — onboarding conversion is up 18% since Monday!
              </span>
              <div className={styles.playbackBar}>
                <span className={styles.playIndicator}>
                  <MicIcon width={14} height={14} /> 00:14
                </span>
                <span className={styles.waveform}>
                  <i /><i /><i /><i /><i /><i /><i /><i />
                </span>
              </div>
            </div>
          </SpotlightCard>
        </ScrollReveal>
      </section>

      {/* Feature Grid 2 — Interactive Action Items */}
      <section className={styles.featureGrid}>
        <ScrollReveal direction="scale" className={styles.spanFull}>
          <div className={`${styles.featureCard} ${styles.bgLightGray} ${styles.rowSpan}`}>
            <div className={styles.rowSpanContent}>
              <div>
                <h3 className={styles.featureTitleDark}>
                  <ScrambleText text="Automate the action items" speed={0.75} />
                </h3>
                <p className={styles.featureDescDark}>
                  Clear next steps are captured and assigned from every meeting. Try checking
                  items off below:
                </p>
              </div>
              <div className={styles.checklistMockup}>
                {demoTasks.map((task) => (
                  <label
                    key={task.id}
                    className={`${styles.checkItem} ${task.done ? styles.checkItemDone : ""}`}
                  >
                    <input
                      type="checkbox"
                      checked={task.done}
                      onChange={() => toggleDemoTask(task.id)}
                    />
                    <span>{task.label}</span>
                  </label>
                ))}
              </div>
            </div>
          </div>
        </ScrollReveal>
      </section>

      {/* Feature Grid 3 */}
      <section className={styles.featureGrid}>
        <ScrollReveal direction="left" delay={0}>
          <SpotlightCard className={`${styles.featureCard} ${styles.bgDarkGradient}`}>
            <h3 className={styles.featureTitleLight}>
              <ScrambleText text="Sync insights straight to Notion" speed={0.8} />
            </h3>
            <p className={styles.featureDescLight}>
              Key deal details, summaries, and assigned tasks automatically structured
              and routed to your selected Notion databases.
            </p>
            <div className={styles.chipRow}>
              <span className={styles.chipLight}>Needs</span>
              <span className={styles.chipLight}>Timeline</span>
              <span className={styles.chipLight}>Owners</span>
              <span className={styles.chipLight}>Decisions</span>
            </div>
          </SpotlightCard>
        </ScrollReveal>

        <ScrollReveal direction="right" delay={120}>
          <div className={`${styles.featureCard} ${styles.bgLightGray}`}>
            <h3 className={styles.featureTitleDark}>
              <ScrambleText text="Organize with Channels" speed={0.65} />
            </h3>
            <p className={styles.featureDescDark}>
              Group recordings by team, project, or topic so everyone finds notes and
              collaborates in one shared workspace.
            </p>
            <div className={styles.channelStack}>
              <div className={styles.channelMockup}>
                <HashIcon width={15} height={15} /> Sprint Review
                <span>12 notes</span>
              </div>
              <div className={styles.channelMockup}>
                <HashIcon width={15} height={15} /> Customer Calls
                <span>28 notes</span>
              </div>
            </div>
          </div>
        </ScrollReveal>
      </section>

      {/* AI Features Grid */}
      <section className={styles.featureGrid}>
        <ScrollReveal direction="up" delay={0}>
          <SpotlightCard className={`${styles.featureCard} ${styles.bgLightPurple} ${styles.tall}`}>
            <h3 className={styles.featureTitleDark}>
              <ScrambleText text="Ask Yukt anything" speed={0.6} />
            </h3>
            <p className={styles.featureDescDark}>
              Yukt AI Chat searches across your past meetings to answer questions,
              surface decisions, and draft crisp follow-ups.
            </p>
            <div className={styles.phoneMockup}>
              <div className={styles.chatPrompt}>
                What did we decide about Q4 pricing?
              </div>
              <div className={styles.chatAnswer}>
                In last week&apos;s Product Sync, you agreed to keep the free tier open
                for testing and launch Weekly, Monthly, and Yearly plans via Razorpay.
              </div>
              <Link href="/chat" className={styles.tryChatBtn}>
                Try AI Chat <ArrowRightIcon width={14} height={14} />
              </Link>
            </div>
          </SpotlightCard>
        </ScrollReveal>

        <div className={styles.verticalFlex}>
          <ScrollReveal direction="up" delay={100}>
            <SpotlightCard className={`${styles.featureCard} ${styles.bgDark} ${styles.compactCard}`}>
              <h3 className={styles.featureTitleLight}>
                <ScrambleText text="Memory across every call" speed={0.7} />
              </h3>
              <p className={styles.featureDescLight}>
                Vector memory recalls context from previous meetings so summaries
                connect the dots automatically.
              </p>
              <div className={styles.videoGridMockup}>
                <div className={styles.videoItem}><span>Sprint #14</span></div>
                <div className={styles.videoItem}><span>Design Sync</span></div>
                <div className={styles.videoItem}><span>Client Demo</span></div>
                <div className={styles.videoItem}><span>Retro</span></div>
              </div>
            </SpotlightCard>
          </ScrollReveal>

          <ScrollReveal direction="up" delay={200}>
            <div className={`${styles.featureCard} ${styles.bgLightGray} ${styles.compactCard}`}>
              <h3 className={styles.featureTitleDark}>
                <ScrambleText text="Upload or capture anywhere" speed={0.75} />
              </h3>
              <p className={styles.featureDescDark}>
                Use the Chrome extension for Google Meet &amp; browser tabs, or upload
                any recording directly inside your dashboard.
              </p>
            </div>
          </ScrollReveal>
        </div>
      </section>

      {/* Bottom Interactive Use-Case CTA */}
      <section id="use-cases" className={styles.bottomCtaSection}>
        <ScrollReveal>
          <h2 className={styles.bottomHeadline}>
            <ScrambleText text="There's an AI Notetaker for that" speed={0.8} />
          </h2>
          <div className={styles.pillGroup} role="tablist" aria-label="Use cases">
            {USE_CASES.map((item) => {
              const active = item.id === selectedUseCase.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  role="tab"
                  aria-selected={active}
                  onClick={() => setSelectedUseCase(item)}
                  className={`${styles.pillItem} ${active ? styles.pillActive : ""}`}
                >
                  {item.label}
                </button>
              );
            })}
          </div>

          <div key={selectedUseCase.id} className={styles.useCasePanel}>
            <h3>{selectedUseCase.headline}</h3>
            <p>{selectedUseCase.summary}</p>
            <Link href="/signup" className={`${styles.btnPrimary} ${styles.btnShine}`}>
              Start free with Yukt
              <ArrowRightIcon width={16} height={16} />
            </Link>
          </div>
        </ScrollReveal>

        <div className={styles.largeGradientOrb} aria-hidden="true" />
      </section>

      {/* Footer */}
      <Footer />
    </div>
  );
}
