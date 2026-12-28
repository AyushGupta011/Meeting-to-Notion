"use client";

import { useEffect, useState, useSyncExternalStore } from "react";
import Image from "next/image";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { API_BASE, getAuthToken } from "@/lib/api";
import { ArrowRightIcon, CheckIcon, SparklesIcon } from "@/components/Icons";
import { ScrollProgressBar, ScrollReveal } from "@/components/Reveal";
import Footer from "@/components/Footer";
import ScrambleText from "@/components/ScrambleText";
import styles from "./pricing.module.css";

interface PlanMeta {
  plan: "free" | "weekly" | "monthly" | "yearly";
  name: string;
  priceLabel: string;
  notesLabel: string;
  description: string;
  featured?: boolean;
  badge?: string;
  features: string[];
}

const DEFAULT_PLANS: PlanMeta[] = [
  {
    plan: "free",
    name: "Free",
    priceLabel: "₹0",
    notesLabel: "Unlimited during beta",
    description: "Try live transcripts, AI summaries, and Notion sync with zero commitment.",
    features: [
      "Google Meet & Chrome extension capture",
      "Standard AI summaries & decisions",
      "Basic cross-meeting AI Chat",
      "No credit card required",
    ],
  },
  {
    plan: "weekly",
    name: "Weekly",
    priceLabel: "Shown at checkout",
    notesLabel: "14 notes/week",
    description: "Flexible short-term access for sprints, hiring loops, or client workshops.",
    features: [
      "14 processed meeting notes per week",
      "Action item & owner extraction",
      "Notion OAuth database sync",
      "Cross-meeting AI Chat memory",
    ],
  },
  {
    plan: "monthly",
    name: "Monthly",
    priceLabel: "Shown at checkout",
    notesLabel: "80 notes/month",
    description: "Built for founders, PMs, and teams running daily standups and sales calls.",
    featured: true,
    badge: "Most Popular",
    features: [
      "80 processed meeting notes per month",
      "Priority LangGraph extraction pipeline",
      "Notion Meetings & Tasks DB routing",
      "Full cross-meeting vector memory",
    ],
  },
  {
    plan: "yearly",
    name: "Yearly",
    priceLabel: "Shown at checkout",
    notesLabel: "Unlimited/year",
    description: "Unlimited meeting notes all year for power users and growing workspaces.",
    badge: "Best Value",
    features: [
      "Unlimited meeting notes & uploads",
      "All integrations & future CRM sync",
      "Cross-meeting AI Chat & memory",
      "Priority support",
    ],
  },
];

const COMPARISON_ROWS = [
  { feature: "Google Meet & Chrome extension capture", free: true, weekly: true, monthly: true, yearly: true },
  { feature: "Audio / video file uploads (5 formats)", free: true, weekly: true, monthly: true, yearly: true },
  { feature: "AI summaries, topics & decisions", free: true, weekly: true, monthly: true, yearly: true },
  { feature: "Notion Meetings & Tasks DB sync", free: true, weekly: true, monthly: true, yearly: true },
  { feature: "Cross-meeting AI Chat memory", free: "Basic", weekly: true, monthly: true, yearly: true },
  { feature: "Processed notes quota", free: "Beta*", weekly: "14 / wk", monthly: "80 / mo", yearly: "Unlimited" },
  { feature: "Priority support", free: false, weekly: false, monthly: "Standard", yearly: "Priority" },
];

const FAQS = [
  {
    id: "beta-free",
    q: "Do I need a credit card to start on the Free plan?",
    a: "No. Create an account with Google or email and start testing immediately. Note quotas on the free tier are currently open during the testing phase.",
  },
  {
    id: "payments",
    q: "How are paid plans billed?",
    a: "Paid Weekly, Monthly, and Yearly plans are processed securely through Razorpay checkout. Live INR pricing is fetched directly from Razorpay when configured.",
  },
  {
    id: "switch",
    q: "Can I upgrade or switch back to Free anytime?",
    a: "Yes. You can upgrade from your account dashboard at any time or cancel your subscription to return to the Free plan.",
  },
  {
    id: "notion",
    q: "Does Notion sync work on all plans?",
    a: "Yes! Connect your Notion workspace via OAuth once and pick both your Meetings database and Tasks database for automatic syncing.",
  },
  {
    id: "formats",
    q: "Which recording formats can I upload?",
    a: "Yukt supports mp4, m4a, mp3, wav, and webm files directly in the web app or captured via the Chrome extension.",
  },
  {
    id: "data",
    q: "Do I need to log in to view pricing?",
    a: "No — this public pricing page works for everyone. When you're ready to subscribe, you'll be guided to sign up or sign in before opening Razorpay checkout.",
  },
];

const subscribeStorage = (cb: () => void) => {
  window.addEventListener("storage", cb);
  return () => window.removeEventListener("storage", cb);
};

export default function PublicPricingPage() {
  const router = useRouter();
  const [plans, setPlans] = useState<PlanMeta[]>(DEFAULT_PLANS);
  const [loadingPlan, setLoadingPlan] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [openFaqIds, setOpenFaqIds] = useState<string[]>(["beta-free", "payments"]);

  const isSignedIn = useSyncExternalStore(
    subscribeStorage,
    () => Boolean(getAuthToken()),
    () => false
  );

  useEffect(() => {
    let active = true;
    fetch(`${API_BASE}/api/billing/plans`)
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        const remote = data?.plans;
        if (!active || !remote) return;
        setPlans((prev) =>
          prev.map((item) => {
            const match = remote[item.plan];
            if (!match) return item;
            return {
              ...item,
              priceLabel: match.price_label || item.priceLabel,
              notesLabel: match.notes_label || item.notesLabel,
            };
          })
        );
      })
      .catch(() => {
        /* keep fallback labels when backend is offline */
      });
    return () => {
      active = false;
    };
  }, []);

  const toggleFaq = (id: string) => {
    setOpenFaqIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]
    );
  };

  const handlePlanSelect = async (plan: PlanMeta["plan"]) => {
    setErrorMsg(null);
    if (plan === "free") {
      router.push(isSignedIn ? "/home" : "/signup");
      return;
    }

    const token = getAuthToken();
    if (!token) {
      // Keep unauthenticated visitors out of the empty workspace — send to signup/signin cleanly.
      router.push(`/signup?plan=${plan}`);
      return;
    }

    setLoadingPlan(plan);
    try {
      const res = await fetch(`${API_BASE}/api/billing/checkout-session`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          plan,
          redirect_to: `${window.location.origin}/plans`,
        }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || "Could not start Razorpay checkout session.");
      }
      const data = await res.json();
      if (data.checkout_url) {
        window.location.assign(data.checkout_url);
      }
    } catch (error) {
      setErrorMsg(
        error instanceof Error ? error.message : "Failed to start checkout."
      );
    } finally {
      setLoadingPlan(null);
    }
  };

  const renderCell = (value: boolean | string) => {
    if (value === true) {
      return (
        <span className={styles.cellYes} aria-label="Included">
          <CheckIcon width={15} height={15} />
        </span>
      );
    }
    if (value === false) {
      return <span className={styles.cellNo} aria-label="Not included">—</span>;
    }
    return <span className={styles.cellText}>{value}</span>;
  };

  return (
    <div className={styles.page}>
      <ScrollProgressBar />

      {/* Public Navbar */}
      <nav className={styles.navbar} aria-label="Primary navigation">
        <div className={styles.navLeft}>
          <Link href="/" className={styles.logo}>
            <Image src="/logo.png" alt="Yukt" width={28} height={28} className={styles.logoImg} />
            <span className={styles.logoText}>yukt</span>
          </Link>
          <div className={styles.navLinks}>
            <Link href="/#how-it-works" className={styles.navLink}>
              <ScrambleText text="How it works" />
            </Link>
            <Link href="/#promo" className={styles.navLink}>
              <ScrambleText text="Platform" />
            </Link>
            <Link href="/#features" className={styles.navLink}>
              <ScrambleText text="Features" />
            </Link>
            <Link href="/pricing" className={`${styles.navLink} ${styles.navLinkActive}`}>
              <ScrambleText text="Pricing" />
            </Link>
          </div>
        </div>

        <div className={styles.navRight}>
          {isSignedIn ? (
            <Link href="/home" className={styles.startFreeBtn}>
              Open workspace
            </Link>
          ) : (
            <>
              <Link href="/signin" className={styles.loginLink}>
                Log in
              </Link>
              <Link href="/signup" className={styles.startFreeBtn}>
                Start for free
              </Link>
            </>
          )}
        </div>
      </nav>

      {/* Bold Diagonal Brand Hero */}
      <header className={styles.hero}>
        <div className={styles.tealStripe} aria-hidden="true" />
        <div className={styles.heroInner}>
          <span className={styles.eyebrow}>
            <SparklesIcon width={14} height={14} />
            Simple, transparent pricing
          </span>
          <h1 className={styles.heroTitle}>
            <span className={styles.titleDark}>
              <ScrambleText text="Plans Built" speed={0.55} />
            </span>{" "}
            <span className={styles.titleLight}>
              <ScrambleText text="For Every Team." speed={0.6} />
            </span>
          </h1>
          <p className={styles.heroSubtitle}>
            Start free while we&apos;re in open beta — upgrade seamlessly via Razorpay
            when you need higher note quotas, priority extraction, and unlimited storage.
          </p>
          <div className={styles.heroActions}>
            <a href="#plans-grid" className={styles.heroCta}>
              Compare plans
            </a>
            <Link href={isSignedIn ? "/plans" : "/signup"} className={styles.heroSecondary}>
              {isSignedIn ? "Manage current plan" : "Create free account"}
              <ArrowRightIcon width={15} height={15} />
            </Link>
          </div>
        </div>
      </header>

      {/* Plans Grid */}
      <main id="plans-grid" className={styles.plansSection}>
        {errorMsg && (
          <div className={styles.errorBanner} role="alert">
            <span>{errorMsg}</span>
            <button type="button" onClick={() => setErrorMsg(null)} aria-label="Dismiss error">
              ×
            </button>
          </div>
        )}

        <div className={styles.pricingGrid}>
          {plans.map((item, idx) => (
            <ScrollReveal key={item.plan} delay={idx * 80} direction="up">
              <article
                className={`${styles.planCard} ${item.featured ? styles.featuredCard : ""}`}
              >
                {item.badge && (
                  <span
                    className={`${styles.badge} ${
                      item.featured ? styles.badgeFeatured : styles.badgeAlt
                    }`}
                  >
                    {item.badge}
                  </span>
                )}

                <h2 className={styles.planName}>{item.name}</h2>
                <div className={styles.planPrice}>{item.priceLabel}</div>
                <div className={styles.planQuota}>{item.notesLabel}</div>
                <p className={styles.planDesc}>{item.description}</p>

                <ul className={styles.featureList}>
                  {item.features.map((feat) => (
                    <li key={feat} className={styles.featureItem}>
                      <CheckIcon width={15} height={15} className={styles.checkIcon} />
                      <span>{feat}</span>
                    </li>
                  ))}
                </ul>

                <button
                  type="button"
                  onClick={() => void handlePlanSelect(item.plan)}
                  disabled={loadingPlan !== null}
                  className={`${styles.planBtn} ${
                    item.featured ? styles.planBtnFeatured : styles.planBtnDefault
                  }`}
                >
                  {loadingPlan === item.plan
                    ? "Opening checkout…"
                    : item.plan === "free"
                      ? isSignedIn
                        ? "Open workspace"
                        : "Start free"
                      : isSignedIn
                        ? `Choose ${item.name}`
                        : `Get started — ${item.name}`}
                </button>
              </article>
            </ScrollReveal>
          ))}
        </div>

        <p className={styles.billingNote}>
          * Live INR prices sync directly from Razorpay when billing keys are configured.
          No login is required to browse plans or compare features.
        </p>

        {/* Feature Comparison Table */}
        <ScrollReveal className={styles.compareWrapper}>
          <div className={styles.compareHeader}>
            <h2>
              <ScrambleText text="Compare all features" speed={0.6} />
            </h2>
            <p>See exactly what&apos;s included in every Yukt plan.</p>
          </div>
          <div className={styles.tableScroll}>
            <table className={styles.compareTable}>
              <thead>
                <tr>
                  <th>Feature</th>
                  <th>Free</th>
                  <th>Weekly</th>
                  <th className={styles.colHighlight}>Monthly</th>
                  <th>Yearly</th>
                </tr>
              </thead>
              <tbody>
                {COMPARISON_ROWS.map((row) => (
                  <tr key={row.feature}>
                    <td className={styles.rowLabel}>{row.feature}</td>
                    <td>{renderCell(row.free)}</td>
                    <td>{renderCell(row.weekly)}</td>
                    <td className={styles.colHighlight}>{renderCell(row.monthly)}</td>
                    <td>{renderCell(row.yearly)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </ScrollReveal>
      </main>

      {/* Dark Navy-Teal Expandable FAQ Section (Matches Promo Accordion) */}
      <section className={styles.faqSection} aria-labelledby="faq-heading">
        <div className={styles.faqInner}>
          <div className={styles.faqHeader}>
            <h2 id="faq-heading">
              <ScrambleText text="Frequently asked questions" speed={0.7} />
            </h2>
            <p>Click + on any question to expand the answer.</p>
          </div>

          <div className={styles.faqGrid}>
            {FAQS.map((item) => {
              const isOpen = openFaqIds.includes(item.id);
              const bodyId = `faq-body-${item.id}`;
              return (
                <article
                  key={item.id}
                  className={`${styles.faqItem} ${isOpen ? styles.faqItemOpen : ""}`}
                >
                  <button
                    type="button"
                    aria-expanded={isOpen}
                    aria-controls={bodyId}
                    onClick={() => toggleFaq(item.id)}
                    className={styles.faqTrigger}
                  >
                    <span className={styles.faqQuestion}>{item.q}</span>
                    <span
                      className={`${styles.faqPlus} ${isOpen ? styles.faqPlusOpen : ""}`}
                      aria-hidden="true"
                    >
                      +
                    </span>
                  </button>
                  <div className={styles.faqRule} aria-hidden="true" />
                  <div
                    id={bodyId}
                    className={`${styles.faqBody} ${isOpen ? styles.faqBodyOpen : ""}`}
                  >
                    <div className={styles.faqBodyInner}>
                      <p>{item.a}</p>
                    </div>
                  </div>
                </article>
              );
            })}
          </div>
        </div>
      </section>

      {/* Bottom CTA */}
      <section className={styles.bottomCta}>
        <ScrollReveal>
          <h2>
            <ScrambleText text="Ready to automate your meeting notes?" speed={0.85} />
          </h2>
          <p>Start free today — connect Google Meet, Zoom, and Notion in minutes.</p>
          <div className={styles.ctaButtons}>
            <Link href="/signup" className={styles.ctaPrimary}>
              Create free account
              <ArrowRightIcon width={16} height={16} />
            </Link>
            <Link href="/signin" className={styles.ctaOutline}>
              Sign in
            </Link>
          </div>
        </ScrollReveal>
      </section>

      {/* Footer */}
      <Footer />
    </div>
  );
}
