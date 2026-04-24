"use client";

import styles from './integrations.module.css';

export default function Integrations() {
  const integrationList = [
    {
      name: "Slack",
      badge: "NEW",
      badgeType: "new",
      description: "Connect Slack to your Yukt Workspace to easily invite contacts, share conversations, and get notifications.",
      action: "Add",
      actionType: "primary"
    },
    {
      name: "Salesforce",
      badge: "Pro",
      badgeType: "pro",
      description: "Connect Salesforce to sync your notes and insights to Salesforce contacts, enrich your CRM records, and stay on top of your deals.",
      action: "Upgrade",
      actionSecondary: "Schedule demo",
      actionType: "upgrade"
    },
    {
      name: "HubSpot",
      badge: "Pro",
      badgeType: "pro",
      description: "Connect HubSpot to your Yukt Workspace to automatically enrich deals and prospects with insights from every call, boosting sales productivity.",
      action: "Upgrade",
      actionSecondary: "Schedule demo",
      actionType: "upgrade"
    },
    {
      name: "Zoom",
      badge: "",
      badgeType: "",
      description: "For Zoom.us Pro, Business or Enterprise.",
      action: "Add",
      actionType: "primary"
    }
  ];

  return (
    <div className={styles.integrationsLayout}>
      {/* Top Header */}
      <div className={styles.header}>
        <h1 className={styles.pageTitle}>Account Settings</h1>
      </div>

      {/* Tabs */}
      <div className={styles.tabsContainer}>
        <div className={styles.tab}>General</div>
        <div className={styles.tab}>Meetings</div>
        <div className={styles.tab}>Plans</div>
        <div className={`${styles.tab} ${styles.activeTab}`}>Integrations</div>
        <div className={styles.tab}>Notifications</div>
        <div className={styles.tab}>Templates</div>
        <div className={styles.tab}>Security</div>
      </div>

      {/* Main Content */}
      <div className={styles.content}>
        <div className={styles.sectionHeading}>
          <h2 className={styles.sectionTitle}>
             <span className={styles.icon}>🔌</span> Integrations
          </h2>
          <p className={styles.sectionSubTitle}>Supercharge your workflow by connecting our platform with your favorite apps.</p>
        </div>

        <div className={styles.integrationsList}>
          {integrationList.map((item, index) => (
            <div key={index} className={styles.integrationCard}>
              <div className={styles.logoWrapper}>
                <div className={styles.tempLogo}>{item.name[0]}</div>
              </div>
              
              <div className={styles.cardContent}>
                <div className={styles.nameRow}>
                  <h3 className={styles.name}>{item.name}</h3>
                  {item.badge && <span className={`${styles.badge} ${styles[item.badgeType]}`}>{item.badge}</span>}
                </div>
                <p className={styles.description}>{item.description}</p>
              </div>

              <div className={styles.actions}>
                 {item.actionType === "primary" ? (
                    <button className={styles.addBtn}>{item.action}</button>
                 ) : (
                    <div className={styles.upgradeActions}>
                       <button className={styles.upgradeBtn}>{item.action}</button>
                       {item.actionSecondary && (
                          <button className={styles.demoBtn}>{item.actionSecondary}</button>
                       )}
                    </div>
                 )}
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
