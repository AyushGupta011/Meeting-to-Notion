"use client";

import { useEffect, useRef, useState, Suspense } from "react";
import Image from "next/image";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { API_BASE, setAuthSession } from "@/lib/api";
import { AppleLogo, GoogleLogo, MicrosoftLogo } from "@/components/Icons";
import styles from "./page.module.css";

export default function SignIn() {
  return (
    <Suspense>
      <SignInContent />
    </Suspense>
  );
}

function SignInContent() {
  const searchParams = useSearchParams();
  const oauthToken = searchParams.get("auth_token");
  const oauthHandledRef = useRef(false);
  const [formSuccess, setFormSuccess] = useState(false);
  const success = Boolean(oauthToken) || formSuccess;
  const [showEmailForm, setShowEmailForm] = useState(false);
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

  const handleGoogleLogin = () => {
    const redirectTo = encodeURIComponent(window.location.origin + "/signin");
    window.location.href = `${API_BASE}/api/auth/google/start?redirect_to=${redirectTo}`;
  };

  const handleEmailLogin = async (event: React.FormEvent) => {
    event.preventDefault();
    setErrorMsg(null);
    setLoading(true);
    try {
      const res = await fetch(`${API_BASE}/api/auth/login`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, password }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data.detail || "Invalid email or password.");
      }

      setAuthSession(data.access_token, data.user);
      setFormSuccess(true);
      setTimeout(() => {
        window.location.assign("/home");
      }, 600);
    } catch (error) {
      setErrorMsg(
        error instanceof Error ? error.message : "Could not sign in right now."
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
        <div className={styles.authCard}>
          <h1 className={styles.title}>Welcome back</h1>
          <p className={styles.subtitle}>Sign in to access your meeting notes and AI Chat</p>

          {success && (
            <div className={styles.successMsg}>
              Successfully authenticated. Redirecting to your workspace…
            </div>
          )}

          {errorMsg && <div className={styles.errorMsg}>{errorMsg}</div>}

          {!success && (
            <>
              <div className={styles.oauthGroup}>
                <button
                  type="button"
                  className={styles.oauthBtn}
                  onClick={handleGoogleLogin}
                >
                  <GoogleLogo />
                  <span>Continue with Google</span>
                </button>
                <button
                  type="button"
                  className={styles.oauthBtn}
                  onClick={() =>
                    setErrorMsg("Microsoft sign-in is coming soon. Please use Google or email.")
                  }
                >
                  <MicrosoftLogo />
                  <span>Continue with Microsoft</span>
                </button>
                <button
                  type="button"
                  className={styles.oauthBtn}
                  onClick={() =>
                    setErrorMsg("Apple sign-in is coming soon. Please use Google or email.")
                  }
                >
                  <AppleLogo />
                  <span>Continue with Apple</span>
                </button>
              </div>

              <div className={styles.divider}>
                <span>OR</span>
              </div>

              {showEmailForm ? (
                <form className={styles.emailForm} onSubmit={handleEmailLogin}>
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
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="Password"
                    className={styles.input}
                    autoComplete="current-password"
                  />
                  <button type="submit" className={styles.submitBtn} disabled={loading}>
                    {loading ? "Signing in…" : "Sign in with email"}
                  </button>
                </form>
              ) : (
                <button
                  type="button"
                  className={styles.linkText}
                  onClick={() => setShowEmailForm(true)}
                >
                  Continue with email &amp; password
                </button>
              )}

              <p className={styles.switchText}>
                New to Yukt?{" "}
                <Link href="/signup" className={styles.linkText}>
                  Create account
                </Link>
              </p>

              <p className={styles.footerText}>
                By continuing, you agree to the Yukt Terms of Service and Privacy Policy.
              </p>
            </>
          )}
        </div>
      </main>
    </div>
  );
}
