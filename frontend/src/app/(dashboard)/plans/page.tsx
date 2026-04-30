"use client";

import { useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import styles from "./plans.module.css";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000";

export default function PlansPage() {
  const pathname = usePathname();
  const [loading, setLoading] = useState(false);

  const upgradeToPro = async () => {
    setLoading(true);
    try {
      const token = localStorage.getItem("auth_token");
      if (!token) {
        alert("Please sign in to upgrade.");
        setLoading(false);
        return;
      }

      const res = await fetch(`${API_BASE}/api/billing/checkout-session`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          plan: "monthly",
          redirect_to: window.location.href,
        }),
      });

      if (!res.ok) {
        const err = await res.json();
        throw new Error(err.detail || "Failed to create checkout session");
      }

      const data = await res.json();
      if (data.checkout_url) {
        window.location.href = data.checkout_url;
      }
    } catch (error: any) {
      alert("Error starting checkout: " + error.message);
      setLoading(false);
    }
  };

  return (
    <div className={styles.plansLayout}>
      {/* Top Header */}
      <div className={styles.header}>
        <h1 className={styles.pageTitle}>Account Settings</h1>
      </div>

      {/* Tabs */}
      <div className={styles.tabsContainer}>
        <Link href="/integrations" className={styles.tab}>General</Link>
        <Link href="/integrations" className={styles.tab}>Meetings</Link>
        <div className={`${styles.tab} ${styles.activeTab}`}>Plans</div>
        <Link href="/integrations" className={styles.tab}>Integrations</Link>
        <Link href="/integrations" className={styles.tab}>Notifications</Link>
        <Link href="/integrations" className={styles.tab}>Templates</Link>
        <Link href="/integrations" className={styles.tab}>Security</Link>
      </div>

      {/* Main Content */}
      <div className={styles.content}>
        <div className={styles.sectionHeading}>
          <h2 className={styles.sectionTitle}>
            <span className={styles.icon}>💎</span> Subscription Plans
          </h2>
          <p className={styles.sectionSubTitle}>
            Upgrade your plan to unlock premium integrations like Salesforce, Notion, and HubSpot.
          </p>
        </div>

        <div className={styles.pricingGrid}>
          {/* Basic Plan */}
          <div className={styles.planCard}>
            <h3 className={styles.planName}>Basic</h3>
            <div className={styles.planPrice}>
              $0<span className={styles.planPeriod}>/mo</span>
            </div>
            <p className={styles.planDesc}>
              Perfect for individuals just getting started with AI meeting notes.
            </p>
            
            <ul className={styles.featuresList}>
              <li className={styles.featureItem}>
                <span className={styles.checkIcon}>✓</span>
                <span className={styles.featureText}>30 minutes of AI transcription per week</span>
              </li>
              <li className={styles.featureItem}>
                <span className={styles.checkIcon}>✓</span>
                <span className={styles.featureText}>Google Meet and Zoom extensions</span>
              </li>
              <li className={styles.featureItem}>
                <span className={styles.checkIcon}>✓</span>
                <span className={styles.featureText}>Standard AI Summaries</span>
              </li>
              <li className={styles.featureItem}>
                <span className={styles.crossIcon}>✕</span>
                <span className={`${styles.featureText} ${styles.featureMuted}`}>Premium CRM Integrations</span>
              </li>
              <li className={styles.featureItem}>
                <span className={styles.crossIcon}>✕</span>
                <span className={`${styles.featureText} ${styles.featureMuted}`}>Custom Notion Databases</span>
              </li>
            </ul>

            <button className={`${styles.actionBtn} ${styles.secondaryBtn}`}>
              Current Plan
            </button>
          </div>

          {/* Pro Plan */}
          <div className={`${styles.planCard} ${styles.proCard}`}>
            <div className={styles.proBadge}>Most Popular</div>
            <h3 className={styles.planName}>Pro</h3>
            <div className={styles.planPrice}>
              $19<span className={styles.planPeriod}>/mo</span>
            </div>
            <p className={styles.planDesc}>
              Unlock unlimited transcription and push your notes directly to your favorite tools.
            </p>

            <ul className={styles.featuresList}>
              <li className={styles.featureItem}>
                <span className={styles.checkIcon}>✓</span>
                <span className={styles.featureText}>Unlimited transcription minutes</span>
              </li>
              <li className={styles.featureItem}>
                <span className={styles.checkIcon}>✓</span>
                <span className={styles.featureText}>Advanced AI Summaries & Action Items</span>
              </li>
              <li className={styles.featureItem}>
                <span className={styles.checkIcon}>✓</span>
                <span className={styles.featureText}><strong>Notion</strong> Custom Database Sync</span>
              </li>
              <li className={styles.featureItem}>
                <span className={styles.checkIcon}>✓</span>
                <span className={styles.featureText}><strong>HubSpot & Salesforce</strong> Integrations</span>
              </li>
              <li className={styles.featureItem}>
                <span className={styles.checkIcon}>✓</span>
                <span className={styles.featureText}>Priority Support</span>
              </li>
            </ul>

            <button 
              className={`${styles.actionBtn} ${styles.primaryBtn}`}
              onClick={upgradeToPro}
              disabled={loading}
              style={{ opacity: loading ? 0.7 : 1 }}
            >
              {loading ? "Starting Checkout..." : "Upgrade to Pro"}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
