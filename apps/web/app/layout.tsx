import { GeistSans } from "geist/font/sans";
import { GeistMono } from "geist/font/mono";
import type { Metadata } from "next";
import type { ReactNode } from "react";
import { SiteNav } from "./site-nav";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "VeriScope | RAG and Evaluation", template: "%s | VeriScope" },
  description: "Research-oriented retrieval-augmented generation, source citations, and reproducible evaluation.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" className={`${GeistSans.variable} ${GeistMono.variable}`}>
      <body>
        <a className="skip-link" href="#main-content">Skip to content</a>
        <SiteNav />
        <main id="main-content" className="shell" tabIndex={-1}>{children}</main>
        <footer className="site-footer">
          <div className="shell footer-inner">
            <span>VeriScope</span>
            <span>Offline evaluation · Static public artifacts</span>
          </div>
        </footer>
      </body>
    </html>
  );
}
