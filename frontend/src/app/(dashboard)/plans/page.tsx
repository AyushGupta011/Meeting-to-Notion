"use client";

import { Suspense, useEffect, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { API_BASE, getAuthToken, updateStoredUser } from "@/lib/api";
import { CheckIcon, SparklesIcon } from "@/components/Icons";
import styles from "./plans.module.css";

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
    description: "Get started with transcripts, summaries, and Notion sync.",
    features: [
      "Google Meet & Chrome extension capture",
      "Standard AI summaries & decisions",
      "Basic AI Chat memory",
      "Testing-phase open access",
    ],
  },
  {
    plan: "weekly",
    name: "Weekly",
    priceLabel: "Shown at checkout",
    notesLabel: "14 notes/week",
    description: "Ideal for sprints, interviews, or short-term projects.",
    features: [
      "14 processed meeting notes per week",
      "Action item & owner extraction",
      "Notion OAuth database sync",
      "Cross-meeting AI Chat",
    ],
  },
  {
    plan: "monthly",
    name: "Monthly",
    priceLabel: "Shown at checkout",
    notesLabel: "80 notes/month",
    description: "Best balance for active builders, founders, and sales teams.",
    featured: true,
    badge: "Most Popular",
    features: [
      "80 processed meeting notes per month",
      "Priority LangGraph extraction pipeline",
      "Notion Meetings & Tasks DB sync",
      "Full cross-meeting vector memory",
    ],
  },
  {
    plan: "yearly",
    name: "Yearly",
    priceLabel: "Shown at checkout",
    notesLabel: "Unlimited/year",
    description: "Unlimited notes year-round for power users and teams.",
    badge: "Best Value",
    features: [
      "Unlimited meeting notes & uploads",
      "All integrations & future CRM sync",
      "Cross-meeting AI Chat & memory",
      "Priority support",
    ],
  },
];

export default function PlansPage() {
  return (
    <Suspense>
      <PlansContent />
    </Suspense>
  );
}

function PlansContent() {
  const searchParams = useSearchParams();
  const billingStatus = searchParams.get("billing_status");
  const billingSessionId = searchParams.get("billing_session_id");

  const [plans, setPlans] = useState<PlanMeta[]>(DEFAULT_PLANS);
  const [loadingPlan, setLoadingPlan] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  useEffect(() => {
    if (billingStatus !== "success" || !billingSessionId) return;
    const token = getAuthToken();
    if (!token) return;

    let active = true;
    fetch(`${API_BASE}/api/billing/confirm`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify({ session_id: billingSessionId }),
    })
      .then(async (res) => {
        const data = await res.json().catch(() => ({}));
        if (!res.ok) {
          throw new Error(data.detail || "Could not confirm Razorpay subscription.");
        }
        return data;
      })
      .then((profile) => {
        if (!active) return;
        updateStoredUser(profile);
        setSuccessMsg(
          `Subscription confirmed! You are now on the ${String(profile.subscription_plan || "paid").toUpperCase()} plan.`
        );
        window.history.replaceState({}, "", "/plans");
      })
      .catch((error) => {
        if (!active) return;
        setErrorMsg(
          error instanceof Error ? error.message : "Could not confirm payment."
        );
      });

    return () => {
      active = false;
    };
  }, [billingStatus, billingSessionId]);

  useEffect(() => {
    const fetchPlans = async () => {
      try {
        const res = await fetch(`${API_BASE}/api/billing/plans`);
        if (!res.ok) return;
        const data = await res.json();
        const remote = data?.plans;
        if (!remote) return;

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
      } catch {
        /* keep fallback labels when backend is offline */
      }
    };
    void fetchPlans();
  }, []);

  const startCheckout = async (plan: "weekly" | "monthly" | "yearly") => {
    setErrorMsg(null);
    const token = getAuthToken();
    if (!token) {
      setErrorMsg("Please sign in first before upgrading your plan.");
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
          redirect_to: window.location.href,
        }),
      });

      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || "Failed to create Razorpay checkout session.");
      }

      const data = await res.json();
      if (data.checkout_url) {
        window.location.assign(data.checkout_url);
      }
    } catch (error) {
      setErrorMsg(
        error instanceof Error ? error.message : "Could not start checkout."
      );
    } finally {
      setLoadingPlan(null);
    }
  };

  return (
    <div className={styles.plansLayout}>
      <div className={styles.header}>
        <h1 className={styles.pageTitle}>Account Settings</h1>
      </div>

      <div className={styles.tabsContainer}>
        <div className={`${styles.tab} ${styles.activeTab}`}>Plans</div>
        <Link href="/integrations" className={styles.tab}>
          Integrations
        </Link>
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
            <SparklesIcon width={20} height={20} className={styles.icon} />
            Subscription Plans
          </h2>
          <p className={styles.sectionSubTitle}>
            Live pricing synced from Razorpay. Upgrade anytime for higher note quotas and priority processing.
          </p>
        </div>

        {successMsg && (
          <div className={styles.successBanner} role="status">
            <span>{successMsg}</span>
          </div>
        )}

        {errorMsg && (
          <div className={styles.errorBanner} role="alert">
            <span>{errorMsg}</span>
            {errorMsg.includes("sign in") && (
              <Link href="/signin" className={styles.inlineSignIn}>
                Sign in
              </Link>
            )}
          </div>
        )}

        <div className={styles.pricingGrid}>
          {plans.map((item) => (
            <article
              key={item.plan}
              className={`${styles.planCard} ${item.featured ? styles.proCard : ""}`}
            >
              {item.badge && (
                <div
                  className={`${styles.proBadge} ${
                    item.featured ? styles.proBadgePrimary : styles.proBadgeAlt
                  }`}
                >
                  {item.badge}
                </div>
              )}

              <h3 className={styles.planName}>{item.name}</h3>
              <div className={styles.planPrice}>{item.priceLabel}</div>
              <div className={styles.notesQuota}>{item.notesLabel}</div>
              <p className={styles.planDesc}>{item.description}</p>

              <ul className={styles.featuresList}>
                {item.features.map((feature) => (
                  <li key={feature} className={styles.featureItem}>
                    <CheckIcon width={15} height={15} className={styles.checkIcon} />
                    <span>{feature}</span>
                  </li>
                ))}
              </ul>

              {item.plan === "free" ? (
                <Link href="/home" className={`${styles.actionBtn} ${styles.secondaryBtn}`}>
                  Continue on Free
                </Link>
              ) : (
                <button
                  type="button"
                  className={`${styles.actionBtn} ${
                    item.featured ? styles.primaryBtn : styles.secondaryBtn
                  }`}
                  onClick={() =>
                    void startCheckout(item.plan as "weekly" | "monthly" | "yearly")
                  }
                  disabled={loadingPlan !== null}
                >
                  {loadingPlan === item.plan ? "Starting checkout…" : `Choose ${item.name}`}
                </button>
              )}
            </article>
          ))}
        </div>
      </div>
    </div>
  );
}
