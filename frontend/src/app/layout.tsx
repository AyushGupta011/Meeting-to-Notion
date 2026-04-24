import type { Metadata } from "next";
import { Inter } from "next/font/google";
import "./globals.css";

const inter = Inter({
  variable: "--font-inter",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  title: "Yukt.ai - AI Meeting & Media Transcripts",
  description: "Get real-time transcripts and summaries for Google Meet, Zoom, YouTube, podcasts, and any audio on the web. Automate your note-taking directly to Notion.",
  openGraph: {
    title: "Yukt.ai - AI Meeting & Media Transcripts",
    description: "Get real-time transcripts and summaries for Google Meet, Zoom, and YouTube.",
    type: "website",
  },
  twitter: {
    card: "summary_large_image",
    title: "Yukt.ai - AI Meeting & Media Transcripts",
    description: "Automate your note-taking directly to Notion.",
  }
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className={inter.variable}>
      <body>{children}</body>
    </html>
  );
}
