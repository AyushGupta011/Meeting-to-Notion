import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Yukt.ai — AI Meeting & Media Transcripts",
  description:
    "Get real-time transcripts, smart summaries, action items, and cross-meeting AI chat for Google Meet, Zoom, and audio uploads — synced directly to Notion.",
  openGraph: {
    title: "Yukt.ai — AI Meeting & Media Transcripts",
    description:
      "Turn every Google Meet, Zoom call, and recording into trusted summaries and Notion tasks.",
    type: "website",
  },
  twitter: {
    card: "summary_large_image",
    title: "Yukt.ai — AI Meeting & Media Transcripts",
    description: "Automate meeting notes, decisions, and action items directly to Notion.",
  },
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" data-scroll-behavior="smooth">
      <body>{children}</body>
    </html>
  );
}
