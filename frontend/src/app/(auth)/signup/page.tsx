"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import styles from "./page.module.css";

const API_BASE =
  process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000";

export default function SignUp() {
  const [success, setSuccess] = useState(false);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const token = params.get("auth_token");
    if (token) {
      setSuccess(true);
      const user = {
        email: params.get("user_email"),
        name: params.get("user_name"),
        provider: params.get("provider"),
      };
      
      // Store in both keys for compatibility
      localStorage.setItem("auth_token", token);
      localStorage.setItem("authToken", token);
      localStorage.setItem("auth_user", JSON.stringify(user));
      
      window.postMessage({
        type: "YUKT_AUTH_SUCCESS",
        token: token,
        user: user
      }, "*");
      
      // Clean URL and redirect
      window.history.replaceState({}, "", "/signup");
      setTimeout(() => {
         window.location.href = "/home";
      }, 1000);
    }
  }, []);

  const handleGoogleSignup = () => {
    const redirectTo = encodeURIComponent(window.location.origin + "/signup");
    window.location.href = `${API_BASE}/api/auth/google/start?redirect_to=${redirectTo}`;
  };

  return (
    <div className={styles.pageWrapper}>
      <header className={styles.header}>
        <Link href="/" className={styles.logo}>
          <span className={styles.logoIcon}>Y</span>
          <span className={styles.logoText}>yukt</span>
        </Link>
      </header>

      <main className={styles.mainContent}>
        {/* Left Panel */}
        <div className={styles.leftPanel}>
          <div className={styles.authCard}>
            <h1 className={styles.title}>Create Account</h1>
            <p className={styles.subtitle}>
              Sync your <span className={styles.boldText}>work calendar</span> to start using Yukt
            </p>

            {success && (
              <div className={styles.successMsg}>
                Successfully authenticated. Redirecting...
              </div>
            )}

            {!success && (
              <>
                <div className={styles.oauthGroup}>
                  <button type="button" className={styles.oauthBtn} onClick={handleGoogleSignup}>
                    <strong className={styles.iconColorGoogle}>G</strong>
                    Continue with Google
                  </button>
                  <button type="button" className={styles.oauthBtn}>
                    <strong className={styles.iconColorMs}>#</strong>
                    Continue with Microsoft
                  </button>
                </div>

                <button type="button" className={styles.whyLink}>
                  Why does Yukt need calendar access?
                </button>

                <div className={styles.divider}>
                  <span>OR</span>
                </div>

                <div className={styles.linkGroup}>
                  <button type="button" className={styles.linkText}>Other ways to sign up</button>
                  <span className={styles.plainText}>
                    Already have a Yukt Account? <Link href="/signin" className={styles.linkText}>Sign in</Link>
                  </span>
                </div>

                <p className={styles.footerText}>
                  By using Yukt you agree to the <a href="#" className={styles.footerLink}>Terms of Service</a> and <a href="#" className={styles.footerLink}>Privacy Policy</a>
                </p>
              </>
            )}
          </div>
        </div>

        {/* Right Panel */}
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
              "Yukt has really boosted my confidence in my work because now I know that every user interview I conduct is stored somewhere for me always to look back to."
            </p>
          </div>

          <div className={styles.featuredSection}>
            <div className={styles.featuredTitle}>Featured on:</div>
            <div className={styles.logoGrid}>
              <span className={styles.pressLogo}>The New York Times</span>
              <span className={styles.pressLogoSmall}>TechCrunch</span>
              <span className={styles.pressLogoSmall}>FASTCOMPANY</span>
              <span className={styles.pressLogoSmall}>WIRED</span>
              <span className={styles.pressLogoSmall}>Mashable</span>
            </div>
          </div>
        </div>
      </main>
    </div>
  );
}
