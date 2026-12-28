"use client";

import React, { useEffect, useRef, useState, useSyncExternalStore } from "react";
import Link from "next/link";
import { API_BASE, getAuthToken, type ChatSource } from "@/lib/api";
import {
  CheckIcon,
  CopyIcon,
  SparklesIcon,
  TrashIcon,
} from "@/components/Icons";
import styles from "./chat.module.css";

interface Message {
  role: "user" | "assistant";
  content: string;
  contextUsed?: boolean;
  sources?: ChatSource[];
  isError?: boolean;
}

const STARTER_PROMPTS = [
  "Summarize my most recent meeting",
  "List all open action items and owners",
  "What decisions were made about launch?",
];

const subscribeStorage = (callback: () => void) => {
  window.addEventListener("storage", callback);
  return () => window.removeEventListener("storage", callback);
};

export default function ChatPage() {
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const [copiedIndex, setCopiedIndex] = useState<number | null>(null);
  const [authExpired, setAuthExpired] = useState(false);
  const hasStoredToken = useSyncExternalStore(
    subscribeStorage,
    () => Boolean(getAuthToken()),
    () => true
  );
  const isSignedIn = hasStoredToken && !authExpired;
  const messagesEndRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, isLoading]);

  const sendMessage = async (text: string) => {
    const trimmed = text.trim();
    if (!trimmed || isLoading) return;

    const userMessage: Message = { role: "user", content: trimmed };
    const nextHistory = [...messages, userMessage].slice(-8).map(({ role, content }) => ({
      role,
      content,
    }));

    setMessages((prev) => [...prev, userMessage]);
    setInput("");
    setIsLoading(true);

    try {
      const token = getAuthToken();
      const headers: Record<string, string> = {
        "Content-Type": "application/json",
      };
      if (token) {
        headers["Authorization"] = `Bearer ${token}`;
      }

      const response = await fetch(`${API_BASE}/api/chat`, {
        method: "POST",
        headers,
        body: JSON.stringify({
          message: trimmed,
          history: nextHistory,
        }),
      });

      if (response.status === 401) {
        setAuthExpired(true);
        throw new Error("Please sign in first to chat with your meetings.");
      }

      if (!response.ok) {
        const err = await response.json().catch(() => ({}));
        throw new Error(err.detail || "Failed to generate AI response.");
      }

      const data = await response.json();
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: data.reply,
          contextUsed: Boolean(data.context_used),
          sources: Array.isArray(data.sources) ? data.sources : [],
        },
      ]);
    } catch (error) {
      const message =
        error instanceof Error
          ? error.message
          : "Could not reach the backend server. Please try again.";
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: message,
          isError: true,
        },
      ]);
    } finally {
      setIsLoading(false);
    }
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    void sendMessage(input);
  };

  const handleCopy = async (content: string, idx: number) => {
    try {
      await navigator.clipboard.writeText(content);
      setCopiedIndex(idx);
      setTimeout(() => setCopiedIndex(null), 1800);
    } catch {
      /* ignore clipboard denial */
    }
  };

  return (
    <div className={styles.container}>
      <div className={styles.header}>
        <div>
          <h1 className={styles.title}>AI Chat</h1>
          <p className={styles.subtitle}>
            Ask questions across your past meeting summaries and decisions.
          </p>
        </div>

        {messages.length > 0 && (
          <button
            type="button"
            className={styles.clearBtn}
            onClick={() => setMessages([])}
          >
            <TrashIcon width={14} height={14} />
            <span>Clear</span>
          </button>
        )}
      </div>

      {!isSignedIn && (
        <div className={styles.authNotice}>
          <span>Sign in to connect AI Chat to your account and meeting memory.</span>
          <Link href="/signin" className={styles.authNoticeLink}>
            Sign in
          </Link>
        </div>
      )}

      <div className={styles.chatWindow}>
        <div className={styles.messagesArea}>
          {messages.length === 0 ? (
            <div className={styles.emptyState}>
              <div className={styles.emptyIcon}>
                <SparklesIcon width={28} height={28} />
              </div>
              <h2>How can I help you today?</h2>
              <p>
                Ask about past meetings, decisions made, or follow-up action items.
              </p>
              <div className={styles.promptGrid}>
                {STARTER_PROMPTS.map((prompt) => (
                  <button
                    key={prompt}
                    type="button"
                    className={styles.promptChip}
                    onClick={() => void sendMessage(prompt)}
                  >
                    {prompt}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            messages.map((msg, idx) => (
              <div
                key={idx}
                className={`${styles.messageWrapper} ${styles[msg.role]}`}
              >
                <div
                  className={`${styles.messageBubble} ${msg.isError ? styles.errorBubble : ""}`}
                >
                  <p className={styles.messageText}>{msg.content}</p>
                  {msg.role === "assistant" && msg.sources && msg.sources.length > 0 && (
                    <div className={styles.sourcesRow}>
                      <span className={styles.sourcesLabel}>Sources:</span>
                      {msg.sources.map((src) => (
                        <Link
                          key={src.meeting_id}
                          href={`/meetings/${encodeURIComponent(src.meeting_id)}`}
                          className={styles.sourceChip}
                        >
                          {src.title}
                          {src.date ? ` • ${src.date}` : ""}
                        </Link>
                      ))}
                    </div>
                  )}
                  {msg.role === "assistant" && !msg.isError && (
                    <div className={styles.messageMeta}>
                      <span
                        className={`${styles.contextBadge} ${
                          msg.contextUsed ? styles.contextYes : styles.contextNo
                        }`}
                      >
                        {msg.contextUsed ? "Meeting memory used" : "General answer"}
                      </span>
                      <button
                        type="button"
                        className={styles.copyBtn}
                        onClick={() => void handleCopy(msg.content, idx)}
                        aria-label="Copy response"
                      >
                        {copiedIndex === idx ? (
                          <>
                            <CheckIcon width={12} height={12} /> Copied
                          </>
                        ) : (
                          <>
                            <CopyIcon width={12} height={12} /> Copy
                          </>
                        )}
                      </button>
                    </div>
                  )}
                </div>
              </div>
            ))
          )}

          {isLoading && (
            <div className={`${styles.messageWrapper} ${styles.assistant}`}>
              <div className={styles.messageBubble}>
                <div className={styles.typingIndicator} aria-label="AI is typing">
                  <span className={styles.dot} />
                  <span className={styles.dot} />
                  <span className={styles.dot} />
                </div>
              </div>
            </div>
          )}
          <div ref={messagesEndRef} />
        </div>

        <div className={styles.inputArea}>
          <form onSubmit={handleSubmit} className={styles.inputForm}>
            <input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="Ask about a past meeting…"
              className={styles.input}
              disabled={isLoading}
            />
            <button
              type="submit"
              className={styles.sendBtn}
              disabled={!input.trim() || isLoading}
              aria-label="Send message"
            >
              <svg
                width="16"
                height="16"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2.1"
                strokeLinecap="round"
                strokeLinejoin="round"
                aria-hidden="true"
              >
                <line x1="22" y1="2" x2="11" y2="13" />
                <polygon points="22 2 15 22 11 13 2 9 22 2" />
              </svg>
            </button>
          </form>
        </div>
      </div>
    </div>
  );
}
