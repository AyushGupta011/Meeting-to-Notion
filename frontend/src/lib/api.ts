export const API_BASE = (
  process.env.NEXT_PUBLIC_API_BASE_URL ||
  process.env.NEXT_PUBLIC_API_URL ||
  "http://localhost:8000"
).replace(/\/+$/, "");

const AUTH_TOKEN_KEYS = ["auth_token", "authToken", "yukt_auth_token"] as const;
const AUTH_USER_KEY = "auth_user";

export interface StoredAuthUser {
  email?: string | null;
  name?: string | null;
  full_name?: string | null;
  provider?: string | null;
  subscription_plan?: string | null;
  notes_used_in_period?: number | null;
  notes_limit?: number | null;
}

export interface MeetingActionItem {
  task_id?: string;
  description: string;
  owner?: string | null;
  owner_email?: string | null;
  deadline?: string | null;
  priority?: string | null;
  context?: string | null;
}

export interface MeetingDecision {
  decision_id?: string;
  description: string;
  made_by?: string | null;
  rationale?: string | null;
  impact?: string | null;
}

export interface MeetingTemplate {
  id: string;
  label: string;
  description: string;
}

export const DEFAULT_MEETING_TEMPLATES: MeetingTemplate[] = [
  {
    id: "general",
    label: "Executive Brief",
    description: "Balanced TL;DR, outcomes, owners, and key decisions.",
  },
  {
    id: "sales",
    label: "Sales (BANT/MEDDIC)",
    description: "Discovery signals, budget, authority, timeline, objections, and next steps.",
  },
  {
    id: "standup",
    label: "Sprint Standup",
    description: "Progress updates, blockers, dependencies, and today's commitments.",
  },
  {
    id: "interview",
    label: "User Interview",
    description: "User pain points, verbatim insights, feature requests, and themes.",
  },
  {
    id: "lecture",
    label: "Lecture Outline",
    description: "Core concepts, structured outline, definitions, and study takeaways.",
  },
];

export interface MeetingListItem {
  meeting_id: string;
  title: string;
  source: string;
  template?: string | null;
  template_label?: string | null;
  status: string;
  is_live?: boolean;
  start_time?: string | null;
  completed_at?: string | null;
  duration_minutes?: number | null;
  tldr?: string | null;
  sentiment?: string | null;
  key_topics?: string[];
  action_item_count?: number;
  decision_count?: number;
  notion_page_id?: string | null;
  notion_url?: string | null;
  share_slug?: string | null;
  is_public?: boolean;
  share_include_transcript?: boolean;
  share_include_tasks?: boolean;
  share_url?: string | null;
  errors?: string[];
}

export interface MeetingDetail extends MeetingListItem {
  full_summary?: string | null;
  action_items?: MeetingActionItem[];
  decisions?: MeetingDecision[];
  transcript?: string;
  transcript_length_chars?: number;
  has_timestamps?: boolean;
}

export interface SharedMeeting {
  title: string;
  source: string;
  template: string;
  template_label: string;
  start_time?: string | null;
  duration_minutes?: number | null;
  sentiment?: string | null;
  key_topics?: string[];
  tldr?: string | null;
  full_summary?: string | null;
  decisions?: MeetingDecision[];
  action_items?: MeetingActionItem[];
  includes_tasks: boolean;
  includes_transcript: boolean;
  transcript?: string | null;
}

export interface ChatSource {
  meeting_id: string;
  title: string;
  date?: string;
}

export function getAuthToken(): string {
  if (typeof window === "undefined") return "";
  for (const key of AUTH_TOKEN_KEYS) {
    const value = localStorage.getItem(key);
    if (value) return value;
  }
  return "";
}

export function setAuthSession(token: string, user?: StoredAuthUser): void {
  if (typeof window === "undefined") return;
  localStorage.setItem("auth_token", token);
  localStorage.setItem("authToken", token);
  localStorage.setItem("yukt_auth_token", token);
  if (user) {
    localStorage.setItem(AUTH_USER_KEY, JSON.stringify(user));
    window.dispatchEvent(new Event("storage"));
  }
}

export function updateStoredUser(user: StoredAuthUser): void {
  if (typeof window === "undefined") return;
  localStorage.setItem(AUTH_USER_KEY, JSON.stringify(user));
  window.dispatchEvent(new Event("storage"));
}

export function getStoredUser(): StoredAuthUser | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = localStorage.getItem(AUTH_USER_KEY);
    if (!raw) return null;
    return JSON.parse(raw) as StoredAuthUser;
  } catch {
    return null;
  }
}

export function clearAuthSession(): void {
  if (typeof window === "undefined") return;
  for (const key of AUTH_TOKEN_KEYS) {
    localStorage.removeItem(key);
  }
  localStorage.removeItem(AUTH_USER_KEY);
  window.dispatchEvent(new Event("storage"));
}

export function formatSourceLabel(source?: string | null): string {
  const key = (source || "").toLowerCase();
  if (key === "google_meet") return "Google Meet";
  if (key === "zoom") return "Zoom";
  if (key === "teams") return "Teams";
  return "Upload";
}
