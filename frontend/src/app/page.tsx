"use client";

import Link from 'next/link';
import styles from './landing.module.css';

export default function LandingPage() {
  return (
    <div className={styles.container}>
      {/* Navbar */}
      <nav className={styles.navbar}>
        <div className={styles.navLeft}>
          <div className={styles.logo}>
            <span className={styles.logoIcon}>Y</span>
            <span className={styles.logoText}>yukt</span>
          </div>
          <div className={styles.navLinks}>
            <div className={styles.navLink}>Use Cases <span className={styles.caret}>▾</span></div>
            <div className={styles.navLink}>Resources <span className={styles.caret}>▾</span></div>
            <div className={styles.navLink}>Download <span className={styles.caret}>▾</span></div>
            <div className={styles.navLink}>Enterprise</div>
            <div className={styles.navLink}>Pricing</div>
          </div>
        </div>
        <div className={styles.navRight}>
          <div className={styles.demoLink}>Schedule demo</div>
          <Link href="/signin" className={styles.loginLink}>Log in</Link>
          <Link href="/signup" className={styles.startFreeBtn}>Start for free</Link>
        </div>
      </nav>

      {/* Hero Section */}
      <main className={styles.hero}>
        <div className={styles.heroContent}>
          <h1 className={styles.headline}>Turn meetings<br />into summaries</h1>
          <p className={styles.subheadline}>
            Yukt is the AI Notetaker that builds your knowledge base and powers your workflow with transcription, automated summaries, AI Chat, and more.
          </p>

          <div className={styles.heroActions}>
            <Link href="/signup" className={styles.btnPrimary}>Start for free</Link>
            <button className={styles.btnOutline}>Schedule demo</button>
          </div>

          <div className={styles.testimonial}>
            <div className={styles.avatar}>T</div>
            <p className={styles.quote}>
              "I am possibly Yukt's most enthusiastic supporter. My team and I are using it everyday. And we're using it for almost every meeting."
              <br />
              <span className={styles.author}>— Tim Draper</span>
            </p>
          </div>
        </div>

        <div className={styles.heroVisual}>
          <div className={styles.visualBox}>
            <div className={styles.muteIcon}>🔇</div>
            <div className={styles.gradientOrb}></div>
          </div>
        </div>
      </main>

      {/* Trusted Logos */}
      <section className={styles.logosSection}>
        <div className={styles.logoGroup}>
          <span className={styles.companyLogo}>Salesforce</span>
          <span className={styles.companyLogo}>HARVARD UNIVERSITY</span>
          <span className={styles.companyLogo}>NBC UNIVERSAL</span>
          <span className={styles.companyLogo}>amazon</span>
          <span className={styles.companyLogo}>IBM</span>
          <span className={styles.companyLogo}>Grant Thornton</span>
          <span className={styles.companyLogo}>Walgreens</span>
          <span className={styles.companyLogo}>mastercard</span>
        </div>
      </section>

      {/* Value Prop */}
      <section className={styles.valueProp}>
        <h2 className={styles.valueHeadline}>Like having your own<br />executive assistant</h2>
        <p className={styles.valueSub}>
          Send your AI Notetaker to meetings, or record them from your device. Yukt<br />captures the full conversation, tracks takeaways, and handles follow-ups without<br />ever taking a day off.
        </p>
        <button className={styles.btnOutline}>Demo it live</button>
      </section>

      {/* Feature Grid 1 */}
      <section className={styles.featureGrid}>
        <div className={`${styles.featureCard} ${styles.bgDarkPurple}`}>
          <h3 className={styles.featureTitleLight}>Get instant summaries you can trust</h3>
          <p className={styles.featureDescLight}>Yukt turns every meeting into a clear summary with decisions, action items, and insights.</p>
          <div className={styles.cardImageMockup}></div>
        </div>
        <div className={`${styles.featureCard} ${styles.bgLightPurple}`}>
          <div className={styles.splitMockup}>
            <span className={styles.chatBubble}>Good morning, everyone. Let's dive into this month's strategy review...</span>
            <span className={styles.chatBubbleRight}>Sure. We've seen some improvements in |</span>
            <div className={styles.playbackBar}>00:14 ⏸ ⏺</div>
          </div>
        </div>
      </section>

      {/* Feature Grid 2 */}
      <section className={styles.featureGrid}>
        <div className={`${styles.featureCard} ${styles.bgLightGray} ${styles.rowSpan}`}>
          <h3 className={styles.featureTitleDark}>Automate the action items</h3>
          <p className={styles.featureDescDark}>Clear next steps are automatically captured and assigned from every meeting.</p>
          <div className={styles.checklistMockup}>
            <div className={styles.checkItem}><input type="checkbox" checked readOnly /> Review performance metrics</div>
            <div className={styles.checkItem}><input type="checkbox" readOnly /> Review new customer experience</div>
            <div className={styles.checkItem}><input type="checkbox" checked readOnly /> Submit feedback for friday</div>
          </div>
        </div>
      </section>

      {/* Feature Grid 3 */}
      <section className={styles.featureGrid}>
        <div className={`${styles.featureCard} ${styles.bgDarkGradient}`}>
          <h3 className={styles.featureTitleLight}>Push sales insights to your CRM</h3>
          <p className={styles.featureDescLight}>Key deal details, notes, and next steps automatically extracted from every meeting and synced to your CRM.</p>
          <div className={styles.chipRow}>
            <span className={styles.chipLight}>Needs</span>
            <span className={styles.chipLight}>Timeline</span>
            <span className={styles.chipLight}>Budget</span>
            <span className={styles.chipLight}>Authority</span>
          </div>
        </div>
        <div className={`${styles.featureCard} ${styles.bgLightGray}`}>
          <h3 className={styles.featureTitleDark}>Organize your conversations with Channels</h3>
          <p className={styles.featureDescDark}>Meetings grouped by team, project, or topic so everyone can find recordings and collaborate in one shared space.</p>
          <div className={styles.channelMockup}># Sprint Review</div>
        </div>
      </section>

      {/* AI Features Grid */}
      <section className={styles.featureGrid}>
        <div className={`${styles.featureCard} ${styles.bgLightPurple} ${styles.tall}`}>
          <h3 className={styles.featureTitleDark}>Ask Yukt anything</h3>
          <p className={styles.featureDescDark}>Yukt AI Chat searches across your meetings and connected apps to instantly answer questions and help you create follow-ups, reports, and content.</p>
          <div className={styles.phoneMockup}></div>
        </div>
        <div className={styles.verticalFlex}>
          <div className={`${styles.featureCard} ${styles.bgDark}`}>
            <h3 className={styles.featureTitleLight}>Just say, "Hey Yukt"</h3>
            <p className={styles.featureDescLight}>Our voice-activated AI Meeting Notetaker can answer questions about any past conversation you've had.</p>
            <div className={styles.videoGridMockup}>
              <div className={styles.videoItem}></div>
              <div className={styles.videoItem}></div>
              <div className={styles.videoItem}></div>
              <div className={styles.videoItem}></div>
            </div>
          </div>
          <div className={`${styles.featureCard} ${styles.bgLightGray}`}>
            <h3 className={styles.featureTitleDark}>See the words, as they're spoken</h3>
            <p className={styles.featureDescDark}>Live transcription in multiple languages, and speaker recognition.</p>
          </div>
        </div>
      </section>

      {/* Bottom CTA */}
      <section className={styles.bottomCtaSection}>
        <h2 className={styles.bottomHeadline}>There's an AI Notetaker for that</h2>
        <div className={styles.pillGroup}>
          <span className={`${styles.pillItem} ${styles.pillActive}`}>Sales Notetaker</span>
          <span className={styles.pillItem}>Education Notetaker</span>
          <span className={styles.pillItem}>Media Notetaker</span>
          <span className={styles.pillItem}>SDR Agent</span>
          <span className={styles.pillItem}>Recruiting Agent</span>
        </div>
        <div className={styles.largeGradientOrb}></div>
      </section>

      {/* Footer */}
      <footer className={styles.footer}>
        <div className={styles.footerBrandMark}>yukt.ai</div>
        <div className={styles.footerTop}>
          <div className={styles.footerLogo}>
            <span className={styles.logoIcon}>Y</span>
            <span className={styles.logoTextLight}>yukt</span>
          </div>

          <div className={styles.footerColumns}>
            <div className={styles.footerCol}>
              <h4 className={styles.colTitle}>Use cases</h4>
              <a href="#">Sales</a>
              <a href="#">Education</a>
              <a href="#">Media</a>
              <a href="#">SDR Agent</a>
              <a href="#">Recruiting Agent</a>
            </div>

            <div className={styles.footerCol}>
              <h4 className={styles.colTitle}>Resources</h4>
              <a href="#">Help Center</a>
              <a href="#">Careers</a>
              <a href="#">Press</a>
              <a href="#">Blog</a>
            </div>

            <div className={styles.footerCol}>
              <h4 className={styles.colTitle}>Download</h4>
              <div className={styles.qrCodeMockup}></div>
              <a href="#">iOS app</a>
              <a href="#">Android app</a>
              <a href="#">Chrome extension</a>
            </div>

            <div className={styles.footerCol}>
              <h4 className={styles.colTitle}>Social</h4>
              <a href="#">LinkedIn</a>
              <a href="#">YouTube</a>
              <a href="#">X</a>
            </div>
          </div>
        </div>

        <div className={styles.footerBottom}>
          <span>© 2026 Yukt.ai Inc</span>
          <a href="#">Privacy policy</a>
          <a href="#">Terms of service</a>
          <a href="#">Software service agreement</a>
          <a href="#">JP</a>
          <a href="#">Cookie settings</a>
        </div>
      </footer>
    </div>
  );
}
