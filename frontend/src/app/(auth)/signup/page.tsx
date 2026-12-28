"use client";

import { useEffect, useRef, useState, Suspense } from "react";
import Image from "next/image";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { API_BASE, setAuthSession } from "@/lib/api";
import { GoogleLogo, MicrosoftLogo } from "@/components/Icons";
import styles from "./page.module.css";

export default function SignUp() {
  return (
    <Suspense>
      <SignUpContent />
    </Suspense>
  );
}

function SignUpContent() {
  const searchParams = useSearchParams();
  const oauthToken = searchParams.get("auth_token");
  const oauthHandledRef = useRef(false);
  const [formSuccess, setFormSuccess] = useState(false);
  const success = Boolean(oauthToken) || formSuccess;
  const [showEmailForm, setShowEmailForm] = useState(false);
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    if (!oauthToken || oauthHandledRef.current) return;
    oauthHandledRef.current = true;
    const user = {
      email: searchParams.get("user_email"),
      name: searchParams.get("user_name"),
      provider: searchParams.get("provider"),
    };
    setAuthSession(oauthToken, user);

    window.postMessage(
      { type: "YUKT_AUTH_SUCCESS", token: oauthToken, user },
      window.location.origin
    );

    // Do NOT call history.replaceState here — in Next.js 16 that clears
    // useSearchParams() and triggers effect cleanup, cancelling the redirect.
    window.setTimeout(() => {
      window.location.replace("/home");
    }, 350);
  }, [oauthToken, searchParams]);

  const handleGoogleSignup = () => {
    const redirectTo = encodeURIComponent(window.location.origin + "/signup");
    window.location.href = `${API_BASE}/api/auth/google/start?redirect_to=${redirectTo}`;
  };

  const handleEmailSignup = async (event: React.FormEvent) => {
    event.preventDefault();
    setErrorMsg(null);
    setLoading(true);
    try {
      const res = await fetch(`${API_BASE}/api/auth/signup`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          full_name: fullName.trim() || undefined,
          email,
          password,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data.detail || "Could not create account.");
      }

      setAuthSession(data.access_token, data.user);
      setFormSuccess(true);
      setTimeout(() => {
        window.location.assign("/home");
      }, 600);
    } catch (error) {
      setErrorMsg(
        error instanceof Error ? error.message : "Could not create account right now."
      );
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className={styles.pageWrapper}>
      <header className={styles.header}>
        <Link href="/" className={styles.logo}>
          <Image src="/logo.png" alt="Yukt" width={28} height={28} className={styles.logoImg} />
          <span className={styles.logoText}>yukt</span>
        </Link>
      </header>

      <main className={styles.mainContent}>
        <div className={styles.leftPanel}>
          <div className={styles.authCard}>
            <h1 className={styles.title}>Create Account</h1>
            <p className={styles.subtitle}>
              Start turning <span className={styles.boldText}>every meeting</span> into searchable notes and Notion tasks
            </p>

            {success && (
              <div className={styles.successMsg}>
                Account ready! Redirecting to your workspace…
              </div>
            )}

            {errorMsg && <div className={styles.errorMsg}>{errorMsg}</div>}

            {!success && (
              <>
                <div className={styles.oauthGroup}>
                  <button
                    type="button"
                    className={styles.oauthBtn}
                    onClick={handleGoogleSignup}
                  >
                    <GoogleLogo />
                    <span>Continue with Google</span>
                  </button>
                  <button
                    type="button"
                    className={styles.oauthBtn}
                    onClick={() =>
                      setErrorMsg("Microsoft sign-up is coming soon. Please use Google or email.")
                    }
                  >
                    <MicrosoftLogo />
                    <span>Continue with Microsoft</span>
                  </button>
                </div>

                <div className={styles.divider}>
                  <span>OR</span>
                </div>

                {showEmailForm ? (
                  <form className={styles.emailForm} onSubmit={handleEmailSignup}>
                    <input
                      type="text"
                      value={fullName}
                      onChange={(e) => setFullName(e.target.value)}
                      placeholder="Full name"
                      className={styles.input}
                      autoComplete="name"
                    />
                    <input
                      type="email"
                      required
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      placeholder="Work email"
                      className={styles.input}
                      autoComplete="email"
                    />
                    <input
                      type="password"
                      required
                      minLength={6}
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      placeholder="Password (min. 6 characters)"
                      className={styles.input}
                      autoComplete="new-password"
                    />
                    <button type="submit" className={styles.submitBtn} disabled={loading}>
                      {loading ? "Creating account…" : "Create free account"}
                    </button>
                  </form>
                ) : (
                  <button
                    type="button"
                    className={styles.linkText}
                    onClick={() => setShowEmailForm(true)}
                  >
                    Sign up with email &amp; password
                  </button>
                )}

                <p className={styles.switchText}>
                  Already have an account?{" "}
                  <Link href="/signin" className={styles.linkText}>
                    Sign in
                  </Link>
                </p>

                <p className={styles.footerText}>
                  By continuing, you agree to the Yukt Terms of Service and Privacy Policy.
                </p>
              </>
            )}
          </div>
        </div>

        <div className={styles.rightPanel}>
          <div className={styles.testimonialCard}>
            <div className={styles.authorInfo}>
              <div className={styles.avatar}>MH</div>
              <div className={styles.authorDetails}>
                <div className={styles.authorName}>Megan Huynh</div>
                <div className={styles.authorTitle}>Product Manager</div>
              </div>
            </div>
            <p className={styles.quote}>
              &ldquo;Yukt gave me total confidence in user interviews — every insight,
              decision, and follow-up task is captured and searchable in seconds.&rdquo;
            </p>
          </div>

          <div className={styles.featuredSection}>
            <div className={styles.featuredTitle}>Works with your workflow</div>
            <div className={styles.logoGrid}>
              <span className={styles.pressLogoSmall}>Google Meet</span>
              <span className={styles.pressLogoSmall}>Zoom</span>
              <span className={styles.pressLogoSmall}>Notion</span>
              <span className={styles.pressLogoSmall}>Chrome Extension</span>
            </div>
          </div>
        </div>
      </main>
    </div>
  );
}
