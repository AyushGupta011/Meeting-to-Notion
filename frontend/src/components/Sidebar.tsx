"use client";

import { useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import Image from "next/image";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  API_BASE,
  clearAuthSession,
  getAuthToken,
  updateStoredUser,
  type StoredAuthUser,
} from "@/lib/api";
import {
  BellIcon,
  ChatIcon,
  ChevronDownIcon,
  CloseIcon,
  GiftIcon,
  HashIcon,
  HelpIcon,
  HomeIcon,
  LogOutIcon,
  MenuIcon,
  PlugIcon,
  SettingsIcon,
  UserPlusIcon,
  ZapIcon,
} from "./Icons";
import ScrambleText from "./ScrambleText";
import styles from "./Sidebar.module.css";

const subscribeStorage = (callback: () => void) => {
  window.addEventListener("storage", callback);
  return () => window.removeEventListener("storage", callback);
};

const getRawStoredUser = () => {
  if (typeof window === "undefined") return null;
  return localStorage.getItem("auth_user");
};

export default function Sidebar() {
  const pathname = usePathname();
  const router = useRouter();
  const [isMobileOpen, setIsMobileOpen] = useState(false);
  const [isProfileDropdownOpen, setIsProfileDropdownOpen] = useState(false);
  const [channelsOpen, setChannelsOpen] = useState(true);
  const rawUser = useSyncExternalStore(subscribeStorage, getRawStoredUser, () => null);
  const user = useMemo<StoredAuthUser | null>(() => {
    if (!rawUser) return null;
    try {
      return JSON.parse(rawUser) as StoredAuthUser;
    } catch {
      return null;
    }
  }, [rawUser]);
  const dropdownRef = useRef<HTMLDivElement>(null);

  const closeMenus = () => {
    setIsMobileOpen(false);
    setIsProfileDropdownOpen(false);
  };

  useEffect(() => {
    const token = getAuthToken();
    if (!token) return;

    let active = true;
    fetch(`${API_BASE}/api/auth/me`, {
      headers: { Authorization: `Bearer ${token}` },
    })
      .then((res) => (res.ok ? res.json() : null))
      .then((profile) => {
        if (!active || !profile) return;
        updateStoredUser(profile);
      })
      .catch(() => {
        /* keep cached user when backend is offline */
      });

    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    const handleOutside = (event: MouseEvent) => {
      if (
        dropdownRef.current &&
        !dropdownRef.current.contains(event.target as Node)
      ) {
        setIsProfileDropdownOpen(false);
      }
    };
    const handleEsc = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setIsProfileDropdownOpen(false);
        setIsMobileOpen(false);
      }
    };
    document.addEventListener("mousedown", handleOutside);
    document.addEventListener("keydown", handleEsc);
    return () => {
      document.removeEventListener("mousedown", handleOutside);
      document.removeEventListener("keydown", handleEsc);
    };
  }, []);

  const displayName = user?.full_name || user?.name || "Yukt Workspace";
  const displayEmail = user?.email || "Sign in to sync your account";
  const avatarInitial = (displayName[0] || "Y").toUpperCase();
  const planLabel = user?.subscription_plan
    ? user.subscription_plan.charAt(0).toUpperCase() +
      user.subscription_plan.slice(1)
    : "Free";
  const notesUsed = typeof user?.notes_used_in_period === "number" ? user.notes_used_in_period : 0;
  const notesLimit = typeof user?.notes_limit === "number" ? user.notes_limit : null;
  const usageLabel =
    notesLimit !== null
      ? `${notesUsed} of ${notesLimit} notes used`
      : `${notesUsed} note${notesUsed === 1 ? "" : "s"} used • Unlimited`;
  const usagePercent =
    notesLimit && notesLimit > 0
      ? Math.min(100, Math.max(4, Math.round((notesUsed / notesLimit) * 100)))
      : notesUsed > 0
        ? Math.min(100, notesUsed * 10)
        : 8;

  const handleLogout = () => {
    clearAuthSession();
    router.push("/signin");
  };

  return (
    <>
      {/* Mobile Header */}
      <div className={styles.mobileHeader}>
        <Link href="/home" className={styles.brand}>
          <div className={styles.brandIconWrapper}>
            <Image src="/logo.png" alt="Yukt" width={28} height={28} className={styles.brandLogoImage} />
          </div>
          <span className={styles.brandName}>Yukt</span>
        </Link>
        <button
          type="button"
          className={styles.hamburgerBtn}
          onClick={() => setIsMobileOpen((prev) => !prev)}
          aria-label={isMobileOpen ? "Close navigation menu" : "Open navigation menu"}
          aria-expanded={isMobileOpen}
        >
          {isMobileOpen ? <CloseIcon width={20} height={20} /> : <MenuIcon width={20} height={20} />}
        </button>
      </div>

      {/* Overlay for mobile */}
      {isMobileOpen && (
        <div
          className={styles.mobileOverlay}
          onClick={() => setIsMobileOpen(false)}
          aria-hidden="true"
        />
      )}

      <aside className={`${styles.sidebar} ${isMobileOpen ? styles.mobileOpen : ""}`}>
        <div className={styles.topSection}>
          {/* Brand Row */}
          <div className={`${styles.brand} ${styles.desktopBrand}`}>
            <Link href="/" className={styles.brandLink}>
              <div className={styles.brandIconWrapper}>
                <Image src="/logo.png" alt="Yukt" width={28} height={28} className={styles.brandLogoImage} />
              </div>
              <span className={styles.brandName}>Yukt</span>
            </Link>
            <button
              type="button"
              className={styles.bellBtn}
              aria-label="Notifications"
              title="No new notifications"
            >
              <BellIcon width={17} height={17} />
            </button>
          </div>

          {/* User Profile Dropdown */}
          <div className={styles.userProfileWrapper} ref={dropdownRef}>
            <button
              type="button"
              className={styles.userProfile}
              onClick={() => setIsProfileDropdownOpen((prev) => !prev)}
              aria-expanded={isProfileDropdownOpen}
              aria-haspopup="menu"
            >
              <div className={styles.avatar}>{avatarInitial}</div>
              <div className={styles.userInfo}>
                <div className={styles.userName}>{displayName}</div>
                <div className={styles.userEmail}>{displayEmail}</div>
              </div>
              <ChevronDownIcon
                width={14}
                height={14}
                className={`${styles.dropdownIcon} ${isProfileDropdownOpen ? styles.dropdownIconOpen : ""}`}
              />
            </button>

            {isProfileDropdownOpen && (
              <div className={styles.profileDropdown} role="menu">
                <Link href="/plans" className={styles.dropdownItem} role="menuitem" onClick={closeMenus}>
                  <ZapIcon width={15} height={15} className={styles.itemIcon} />
                  <span>Upgrade Plan</span>
                </Link>
                <Link href="/integrations" className={styles.dropdownItem} role="menuitem" onClick={closeMenus}>
                  <SettingsIcon width={15} height={15} className={styles.itemIcon} />
                  <span>Account Settings</span>
                </Link>
                <Link href="/#promo" className={styles.dropdownItem} role="menuitem" onClick={closeMenus}>
                  <HelpIcon width={15} height={15} className={styles.itemIcon} />
                  <span>Platform Overview</span>
                </Link>
                <button
                  type="button"
                  className={`${styles.dropdownItem} ${styles.logoutItem}`}
                  onClick={handleLogout}
                  role="menuitem"
                >
                  <LogOutIcon width={15} height={15} className={styles.itemIcon} />
                  <span>{user ? "Log out" : "Sign in"}</span>
                </button>

                <div className={styles.dropdownDivider} />

                <div className={styles.workspaceWidget}>
                  <div className={styles.workspaceHeader}>
                    <strong>{displayName}</strong>
                    <span className={styles.workspaceSubtext}>{planLabel} plan • Personal</span>
                  </div>
                  <Link href="/integrations" className={styles.workspaceBtn} onClick={closeMenus}>
                    Manage Workspace
                  </Link>
                  <Link
                    href="/plans"
                    className={`${styles.workspaceBtn} ${styles.primaryBtn}`}
                    onClick={closeMenus}
                  >
                    <UserPlusIcon width={14} height={14} />
                    <span>Upgrade Workspace</span>
                  </Link>
                </div>
              </div>
            )}
          </div>

          <Link href="/plans" className={styles.getProBtn}>
            <GiftIcon width={15} height={15} />
            <ScrambleText text="Explore Pro Plans" speed={0.6} />
          </Link>

          <nav className={styles.navMenu} aria-label="Dashboard navigation">
            <Link
              href="/home"
              className={`${styles.navItem} ${pathname === "/home" ? styles.active : ""}`}
              onClick={closeMenus}
            >
              <HomeIcon width={17} height={17} />
              <ScrambleText text="Home" speed={0.4} />
            </Link>
            <Link
              href="/chat"
              className={`${styles.navItem} ${pathname === "/chat" ? styles.active : ""}`}
              onClick={closeMenus}
            >
              <ChatIcon width={17} height={17} />
              <ScrambleText text="AI Chat" speed={0.45} />
            </Link>
            <Link
              href="/integrations"
              className={`${styles.navItem} ${pathname === "/integrations" ? styles.active : ""}`}
              onClick={closeMenus}
            >
              <PlugIcon width={17} height={17} />
              <ScrambleText text="Integrations" speed={0.5} />
            </Link>

            <button
              type="button"
              className={styles.sectionHeader}
              onClick={() => setChannelsOpen((prev) => !prev)}
              aria-expanded={channelsOpen}
            >
              <ChevronDownIcon
                width={12}
                height={12}
                className={`${styles.collapseIcon} ${!channelsOpen ? styles.collapseClosed : ""}`}
              />
              <ScrambleText text="CHANNELS" speed={0.45} />
            </button>
            {channelsOpen && (
              <>
                <Link href="/home" className={`${styles.navItem} ${styles.subItem}`}>
                  <HashIcon width={14} height={14} />
                  <span>General</span>
                </Link>
                <Link href="/home" className={`${styles.navItem} ${styles.subItem}`}>
                  <HashIcon width={14} height={14} />
                  <span>Sprint Planning</span>
                </Link>
              </>
            )}
          </nav>
        </div>

        <div className={styles.bottomSection}>
          <div className={styles.planWidget}>
            <div className={styles.planHeader}>
              <span className={styles.planName}>{planLabel}</span>
              <span className={styles.planDot} />
              <span className={styles.planBeta}>
                {notesLimit === null ? "Unlimited" : `${Math.max(notesLimit - notesUsed, 0)} left`}
              </span>
            </div>
            <div className={styles.planLimits}>{usageLabel}</div>
            <div className={styles.progressBar}>
              <div className={styles.progressFill} style={{ width: `${usagePercent}%` }} />
            </div>
            <Link href="/plans" className={styles.upgradeBtn}>
              Get Yukt Pro
            </Link>
          </div>
        </div>
      </aside>
    </>
  );
}
