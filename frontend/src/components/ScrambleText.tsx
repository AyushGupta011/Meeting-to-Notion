"use client";

import { useCallback, useEffect, useRef, useState } from "react";

const UPPER_ALPHA = "ABCDEFGHIJKLMNOPQRSTUVWXYZ";
const LOWER_ALPHA = "abcdefghijklmnopqrstuvwxyz";

interface ScrambleTextProps {
  text: string;
  className?: string;
  /** Characters resolved per animation tick (~60fps). Lower = longer scramble. */
  speed?: number;
  /** Minimum ms between alphabet changes so each letter flicker is crisp and readable. */
  frameIntervalMs?: number;
}

export default function ScrambleText({
  text,
  className = "",
  speed = 0.45,
  frameIntervalMs = 28,
}: ScrambleTextProps) {
  const [display, setDisplay] = useState(text);
  const rafRef = useRef<number | null>(null);
  const lastFrameRef = useRef(0);
  const iterationRef = useRef(0);

  const stop = useCallback(() => {
    if (rafRef.current !== null) {
      window.cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }
  }, []);

  useEffect(() => {
    return () => stop();
  }, [stop]);

  const startScramble = useCallback(() => {
    if (typeof window === "undefined") return;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      return;
    }

    stop();
    iterationRef.current = 0;
    lastFrameRef.current = 0;

    const tick = (now: number) => {
      if (now - lastFrameRef.current >= frameIntervalMs) {
        lastFrameRef.current = now;
        const currentIteration = iterationRef.current;

        const nextText = text
          .split("")
          .map((char, index) => {
            if (index < currentIteration) {
              return char;
            }
            if (char >= "A" && char <= "Z") {
              return UPPER_ALPHA[Math.floor(Math.random() * UPPER_ALPHA.length)];
            }
            if (char >= "a" && char <= "z") {
              return LOWER_ALPHA[Math.floor(Math.random() * LOWER_ALPHA.length)];
            }
            // Preserve spaces, punctuation, and symbols verbatim.
            return char;
          })
          .join("");

        setDisplay(nextText);
        iterationRef.current += speed;

        if (currentIteration >= text.length) {
          setDisplay(text);
          rafRef.current = null;
          return;
        }
      }

      rafRef.current = window.requestAnimationFrame(tick);
    };

    rafRef.current = window.requestAnimationFrame(tick);
  }, [text, speed, frameIntervalMs, stop]);

  return (
    <span
      className={className}
      onMouseEnter={startScramble}
      onFocus={startScramble}
    >
      <span className="sr-only">{text}</span>
      <span aria-hidden="true">{display}</span>
    </span>
  );
}
