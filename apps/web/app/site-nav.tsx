"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const pages = [["/", "Home"], ["/playground", "Playground"], ["/evaluation", "Evaluation"]];

export function SiteNav() {
  const pathname = usePathname();
  return (
    <header className="site-header">
      <div className="shell header-inner">
        <Link className="wordmark" href="/" aria-label="VeriScope home">
          <svg aria-hidden="true" width="23" height="23" viewBox="0 0 24 24" fill="none">
            <path d="M3 5h4l5 13 5-13h4l-7.3 16h-3.4z" fill="currentColor"/>
            <path d="M10 5h4l-2 5z" fill="currentColor" opacity=".55"/>
          </svg>
          VeriScope
        </Link>
        <nav aria-label="Main navigation">
          {pages.map(([href, label]) =>
            <Link key={href} href={href} aria-current={pathname === href ? "page" : undefined}>{label}</Link>
          )}
        </nav>
        <a className="github-link" href="https://github.com/Akkiafk/VeriScope">GitHub <span aria-hidden="true">↗</span></a>
      </div>
    </header>
  );
}
