"use client";

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import styles from './Sidebar.module.css';

export default function Sidebar() {
  const pathname = usePathname();

  return (
    <aside className={styles.sidebar}>
      <div className={styles.topSection}>
        {/* App Title / Logo Area */}
        <div className={styles.brand}>
          <div className={styles.brandIconWrapper}>
            <span className={styles.brandIcon}>Y</span>
          </div>
          <span className={styles.brandName}>Yukt.ai</span>
          <span className={styles.bellIcon}>🔔</span>
        </div>

        {/* User Profile Dropdown */}
        <div className={styles.userProfile}>
          <div className={styles.avatar}>A</div>
          <div className={styles.userInfo}>
            <div className={styles.userName}>Ayush Gupta</div>
            <div className={styles.userEmail}>ayushshg4@gmail.c...</div>
          </div>
          <span className={styles.dropdownIcon}>▼</span>
        </div>
        
        {/* Get Pro For Free */}
        <button className={styles.getProBtn}>
          🎁 Get Pro For Free
        </button>

        <nav className={styles.navMenu}>
          <Link href="/home" className={`${styles.navItem} ${pathname === '/home' ? styles.active : ''}`}>
             🏠 Home
          </Link>
          <Link href="/chat" className={`${styles.navItem} ${pathname === '/chat' ? styles.active : ''}`}>
             💬 AI Chat
          </Link>
          <Link href="/integrations" className={`${styles.navItem} ${pathname === '/integrations' ? styles.active : ''}`}>
             🔌 Integrations
          </Link>

          <div className={styles.sectionHeader}>
             <span className={styles.collapseIcon}>v</span>
             CHANNELS
          </div>
          <div className={`${styles.navItem} ${styles.subItem}`}>
             # General
          </div>

          <div className={styles.sectionHeader}>
             <span className={styles.collapseIcon}>v</span>
             DIRECT MESSAGES
          </div>

          <div className={styles.sectionHeader}>
             <span className={styles.collapseIcon}>v</span>
             FOLDERS
          </div>
        </nav>
      </div>

      <div className={styles.bottomSection}>
         {/* Plan limit widget */}
         <div className={styles.planWidget}>
            <div className={styles.planHeader}>
              <span className={styles.planName}>Basic</span>
              <span className={styles.planDot}></span>
            </div>
            <div className={styles.planLimits}>
              5 of 300 monthly mins used
            </div>
            <div className={styles.progressBar}>
               <div className={styles.progressFill} style={{ width: '5%' }}></div>
            </div>
            <button className={styles.upgradeBtn}>Get Yukt.ai Pro</button>
         </div>
      </div>
    </aside>
  );
}
