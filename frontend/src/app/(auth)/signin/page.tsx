"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import styles from "./page.module.css";

export default function SignIn() {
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
      
      localStorage.setItem("authToken", token);
      
      window.postMessage({
        type: "YUKT_AUTH_SUCCESS",
        token: token,
        user: user
      }, "*");
      
      setTimeout(() => {
         window.location.href = "/home";
      }, 1000);
    }
  }, []);

  const handleGoogleLogin = () => {
    window.location.href = "http://localhost:8000/api/auth/google/start?redirect_to=" + encodeURIComponent("http://localhost:3000/signin");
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
        <div className={styles.authCard}>
          <h1 className={styles.title}>Sign In</h1>

          {success && (
            <div className={styles.successMsg}>
              Successfully authenticated. Redirecting...
            </div>
          )}

          {!success && (
            <>
              <div className={styles.oauthGroup}>
                <button type="button" className={styles.oauthBtn} onClick={handleGoogleLogin}>
                  <strong className={styles.iconColorGoogle}>G</strong>
                  Continue with Google
                </button>
                <button type="button" className={styles.oauthBtn}>
                  <strong className={styles.iconColorMs}>#</strong>
                  Continue with Microsoft
                </button>
                <button type="button" className={styles.oauthBtn}>
                  <strong className={styles.iconColorApple}></strong>
                  Continue with Apple
                </button>
              </div>

              <div className={styles.divider}>
                <span>OR</span>
              </div>

              <div className={styles.linkGroup}>
                <button type="button" className={styles.linkText}>Other ways to log in</button>
                <span className={styles.plainText}>
                  or <Link href="/signup" className={styles.linkText}>Create Account</Link>
                </span>
              </div>

              <p className={styles.footerText}>
                By using Yukt you agree to the <a href="#" className={styles.footerLink}>Terms of Service</a> and <a href="#" className={styles.footerLink}>Privacy Policy</a>
              </p>
            </>
          )}
        </div>
      </main>
    </div>
  );
}
