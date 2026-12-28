import Image from "next/image";
import Link from "next/link";
import ScrambleText from "./ScrambleText";
import styles from "./Footer.module.css";

export default function Footer() {
  return (
    <footer className={styles.footer}>
      <div className={styles.footerBrandMark} aria-hidden="true">
        yukt.ai
      </div>

      <div className={styles.footerTop}>
        <div className={styles.footerBrandCol}>
          <Link href="/" className={styles.footerLogo}>
            <span className={styles.logoBadge}>
              <Image
                src="/logo.png"
                alt="Yukt"
                width={24}
                height={24}
                className={styles.logoImg}
              />
            </span>
            <span className={styles.logoTextLight}>yukt</span>
          </Link>
          <p className={styles.footerTagline}>
            Real-time transcripts, AI summaries, and Notion sync for modern teams.
          </p>
        </div>

        <div className={styles.footerColumns}>
          <div className={styles.footerCol}>
            <h4 className={styles.colTitle}>
              <ScrambleText text="Product" speed={0.4} />
            </h4>
            <Link href="/#how-it-works">How it works</Link>
            <Link href="/#promo">Platform Overview</Link>
            <Link href="/home">Workspace</Link>
            <Link href="/chat">AI Chat</Link>
          </div>

          <div className={styles.footerCol}>
            <h4 className={styles.colTitle}>
              <ScrambleText text="Account" speed={0.4} />
            </h4>
            <Link href="/signup">Create Account</Link>
            <Link href="/signin">Sign In</Link>
            <Link href="/integrations">Integrations</Link>
            <Link href="/pricing">Pricing &amp; Plans</Link>
          </div>

          <div className={styles.footerCol}>
            <h4 className={styles.colTitle}>
              <ScrambleText text="Capture" speed={0.4} />
            </h4>
            <Link href="/#promo">Chrome Extension</Link>
            <Link href="/#features">Google Meet</Link>
            <Link href="/#features">Zoom Recordings</Link>
            <Link href="/signup">Upload Audio</Link>
          </div>
        </div>
      </div>

      <div className={styles.footerBottom}>
        <span>© 2026 Yukt.ai</span>
        <Link href="/#features">Features</Link>
        <Link href="/#promo">Overview</Link>
        <Link href="/pricing">Pricing</Link>
      </div>
    </footer>
  );
}
