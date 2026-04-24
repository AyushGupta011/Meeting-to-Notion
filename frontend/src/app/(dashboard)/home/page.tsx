"use client";

import styles from './home.module.css';

export default function Home() {
  const dummyNotes = [
    { time: "3:24 PM", duration: "2 sec", author: "Ayush Gupta" },
    { time: "2:51 PM", duration: "", author: "Ayush Gupta" },
    { time: "2:50 PM", duration: "", author: "Ayush Gupta" },
    { time: "2:47 PM", duration: "", author: "Ayush Gupta" },
    { time: "2:38 PM", duration: "", author: "Ayush Gupta" },
    { time: "2:30 PM", duration: "7 sec", author: "Ayush Gupta" },
  ];

  return (
    <div className={styles.homeLayout}>
      {/* Center Panel */}
      <div className={styles.centerPanel}>
        <div className={styles.topBar}>
          <div className={styles.searchContainer}>
            <span className={styles.searchIcon}>🔍</span>
            <input type="text" placeholder="Ask or search" className={styles.searchInput} />
            <div className={styles.searchShortcut}>CtrlK</div>
          </div>
          <div className={styles.topActions}>
            <button className={styles.utilityBtn}>🎥</button>
            <button className={`${styles.utilityBtn} ${styles.importBtn}`}>
               ⬆️ Import
            </button>
            <button className={styles.recordBtn}>
               ⏺ Record
            </button>
          </div>
        </div>

        <div className={styles.notesHeader}>
          <h2 className={styles.dateTitle}>Sunday, Apr 19 ⌄</h2>
          <div className={styles.filterDropdown}>For you ⌄</div>
        </div>

        <div className={styles.notesList}>
          {dummyNotes.map((note, index) => (
            <div key={index} className={styles.noteCard}>
              <div className={styles.noteAvatar}>
                <span className={styles.tempAvatar}>A</span>
              </div>
              <div className={styles.noteContent}>
                <h3 className={styles.noteTitle}>Note</h3>
                <div className={styles.noteMeta}>
                  {note.time} {note.duration ? ` • ${note.duration}` : ''} • {note.author}
                </div>
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* Right Sidebar */}
      <div className={styles.rightPanel}>
        <div className={styles.tabsHeader}>
          <div className={`${styles.tab}`}>Chat</div>
          <div className={`${styles.tab} ${styles.activeTab}`}>Meetings</div>
          <div className={`${styles.tab}`}>Action Items</div>
        </div>

        <div className={styles.rightContent}>
          <div className={styles.actionSection}>
            <h3 className={styles.sectionTitle}>Record a live meeting</h3>
            <p className={styles.sectionDesc}>Works with Zoom, Google Meet, or Microsoft Teams</p>
            <div className={styles.urlInputContainer}>
              <span className={styles.linkIcon}>🔗</span>
              <input type="text" placeholder="Paste meeting URL to add Yukt.ai" className={styles.urlInput} />
            </div>
          </div>

          <div className={styles.actionSection}>
            <h3 className={styles.sectionTitle}>Record upcoming meetings</h3>
            <p className={styles.sectionDesc}>Connect your calendar to get automatic notes.</p>
            <div className={styles.calendarButtons}>
              <button className={styles.calendarBtn}>
                <span className={styles.googleIcon}>G</span> Google
              </button>
              <button className={styles.calendarBtn}>
                <span className={styles.outlookIcon}>✉</span> Outlook
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
