"""Public landing, privacy policy, and terms of service HTML pages."""

import html

FAVICON_HEAD = (
    '  <link rel="icon" type="image/svg+xml" href="/favicon.svg">\n'
    '  <link rel="icon" type="image/x-icon" href="/favicon.ico">\n'
    '  <link rel="apple-touch-icon" href="/app-icon.png">'
)

_GOOGLE_VERIFICATION_META = (
    '  <meta name="google-site-verification"\n'
    '        content="fJD5SR9Uqi06nbqYA0JeS8GFDmJ1eTa-iMxkAt7tFRc">'
)

_FONT_LINK = (
    '  <link rel="preconnect" href="https://fonts.googleapis.com">\n'
    '  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>\n'
    '  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600'
    '&family=Plus+Jakarta+Sans:wght@600;700&display=swap" rel="stylesheet">'
)

_BASE_CSS = """
    :root {
      --bg: #090d16;
      --surface: #111827;
      --surface-alt: #161f32;
      --border: #1e293b;
      --border-strong: #334155;
      --fg: #f8fafc;
      --fg-muted: #cbd5e1;
      --fg-subtle: #94a3b8;
      --accent: #38bdf8;
      --primary: #2563eb;
      --primary-hover: #1d4ed8;
      --ok: #34d399;
      --radius: 12px;
      --font-sans: "Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      --font-display: "Plus Jakarta Sans", "Inter", -apple-system, sans-serif;
    }
    *, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }
    html {
      scroll-behavior: smooth;
      scrollbar-color: var(--border-strong) var(--bg);
    }
    ::selection { background: rgba(56, 189, 248, 0.28); color: var(--fg); }
    body {
      font-family: var(--font-sans);
      background-color: var(--bg);
      color: var(--fg);
      min-height: 100vh;
      line-height: 1.65;
      -webkit-font-smoothing: antialiased;
      display: flex;
      flex-direction: column;
      overflow-x: hidden;
    }
    a {
      color: var(--accent);
      text-decoration: none;
      text-underline-offset: 0.2em;
    }
    a:hover { text-decoration: underline; }
    a:focus-visible, button:focus-visible {
      outline: 2px solid var(--accent);
      outline-offset: 2px;
    }
    .container {
      width: 100%;
      max-width: 1040px;
      margin: 0 auto;
      padding: 0 1.25rem;
    }
    header {
      border-bottom: 1px solid var(--border);
      background-color: var(--bg);
      position: sticky;
      top: 0;
      z-index: 20;
    }
    .nav-bar {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 1rem;
      min-height: 64px;
      padding: 0.5rem 0;
    }
    .brand {
      display: inline-flex;
      align-items: center;
      gap: 0.65rem;
      color: var(--fg);
      font-family: var(--font-display);
      font-weight: 700;
      font-size: 1.05rem;
      letter-spacing: -0.015em;
      flex-shrink: 0;
    }
    .brand:hover { text-decoration: none; }
    .brand img {
      width: 32px;
      height: 32px;
      border-radius: 8px;
      display: block;
    }
    .desktop-nav ul {
      list-style: none;
      display: flex;
      align-items: center;
      gap: 1.25rem;
      font-size: 0.9rem;
    }
    .desktop-nav a {
      color: var(--fg-muted);
      font-weight: 500;
      padding: 0.35rem 0;
    }
    .desktop-nav a:hover { color: var(--fg); text-decoration: none; }
    .nav-cta {
      display: inline-flex;
      align-items: center;
      min-height: 40px;
      background-color: var(--primary);
      color: #ffffff !important;
      padding: 0.5rem 1rem;
      border-radius: 8px;
      font-weight: 600;
      white-space: nowrap;
      transition: background-color 150ms ease;
    }
    .nav-cta:hover { background-color: var(--primary-hover); }
    .mobile-actions {
      display: none;
      align-items: center;
      gap: 0.5rem;
    }
    .mobile-menu { position: relative; }
    .mobile-menu summary {
      list-style: none;
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      width: 40px;
      height: 40px;
      border-radius: 8px;
      border: 1px solid var(--border);
      background-color: var(--surface);
      color: var(--fg);
    }
    .mobile-menu summary::-webkit-details-marker { display: none; }
    .mobile-menu summary:focus-visible {
      outline: 2px solid var(--accent);
      outline-offset: 2px;
    }
    .mobile-drawer {
      position: absolute;
      right: 0;
      top: calc(100% + 0.5rem);
      min-width: 210px;
      background-color: var(--surface);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 0.5rem;
      box-shadow: 0 16px 32px rgba(0, 0, 0, 0.45);
      z-index: 30;
    }
    .mobile-drawer a {
      display: flex;
      align-items: center;
      min-height: 44px;
      padding: 0.5rem 0.75rem;
      border-radius: 8px;
      color: var(--fg-muted);
      font-size: 0.92rem;
      font-weight: 500;
    }
    .mobile-drawer a:hover {
      background-color: var(--surface-alt);
      color: var(--fg);
      text-decoration: none;
    }
    main { flex: 1; }
    footer {
      border-top: 1px solid var(--border);
      padding: 2rem 0;
      color: var(--fg-subtle);
      font-size: 0.875rem;
    }
    .footer-inner {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 1rem;
    }
    .footer-links {
      display: flex;
      flex-wrap: wrap;
      gap: 1.25rem;
    }
    .footer-links a { color: var(--fg-subtle); }
    .footer-links a:hover { color: var(--fg); }
    @media (max-width: 640px) {
      .container { padding: 0 1rem; }
      .desktop-nav { display: none; }
      .mobile-actions { display: flex; }
      .nav-cta { padding: 0.45rem 0.85rem; font-size: 0.85rem; }
    }
"""

_HOME_EXTRA_CSS = """
    .hero {
      padding: 4.5rem 0 4rem;
      border-bottom: 1px solid var(--border);
    }
    .hero-grid {
      display: grid;
      grid-template-columns: minmax(0, 1.15fr) minmax(0, 0.85fr);
      gap: 3rem;
      align-items: center;
    }
    .hero-brand-mark {
      display: inline-flex;
      align-items: center;
      gap: 0.6rem;
      margin-bottom: 1.5rem;
      color: var(--ok);
      font-size: 0.85rem;
      font-weight: 500;
    }
    h1 {
      font-family: var(--font-display);
      font-size: clamp(2rem, 4.2vw, 3.15rem);
      font-weight: 700;
      letter-spacing: -0.03em;
      line-height: 1.12;
      text-wrap: balance;
      margin-bottom: 1.25rem;
    }
    .hero-lead {
      color: var(--fg-muted);
      font-size: clamp(1rem, 1.5vw, 1.125rem);
      max-width: 54ch;
      margin-bottom: 2rem;
    }
    .hero-actions {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 1rem;
    }
    .btn-primary {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 0.55rem;
      min-height: 48px;
      padding: 0.8rem 1.45rem;
      border-radius: 10px;
      background-color: var(--primary);
      color: #ffffff;
      font-weight: 600;
      font-size: 0.95rem;
      transition: background-color 150ms ease, transform 150ms ease;
    }
    .btn-primary:hover {
      background-color: var(--primary-hover);
      text-decoration: none;
      transform: translateY(-1px);
    }
    .btn-link {
      display: inline-flex;
      align-items: center;
      min-height: 44px;
      padding: 0.5rem 0.25rem;
      color: var(--fg-muted);
      font-weight: 500;
      font-size: 0.95rem;
    }
    .btn-link:hover { color: var(--fg); }

    /* Telegram message preview */
    .tg-preview {
      background-color: var(--surface);
      border: 1px solid var(--border);
      border-radius: 14px;
      padding: 1.25rem;
      box-shadow: 0 20px 40px rgba(0, 0, 0, 0.35);
    }
    .tg-header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      padding-bottom: 0.85rem;
      margin-bottom: 0.9rem;
      border-bottom: 1px solid var(--border);
      font-size: 0.85rem;
    }
    .tg-bot-id {
      display: flex;
      align-items: center;
      gap: 0.55rem;
      font-weight: 600;
    }
    .tg-bot-id img {
      width: 24px;
      height: 24px;
      border-radius: 6px;
    }
    .tg-status {
      color: var(--ok);
      font-size: 0.78rem;
      font-weight: 500;
    }
    .tg-bubble {
      background-color: var(--surface-alt);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 1rem;
      font-size: 0.875rem;
      margin-bottom: 0.75rem;
    }
    .tg-meta {
      color: var(--accent);
      font-weight: 600;
      font-size: 0.8rem;
      margin-bottom: 0.4rem;
    }
    .tg-subject {
      font-weight: 600;
      color: var(--fg);
      margin-bottom: 0.45rem;
    }
    .tg-body {
      color: var(--fg-muted);
      font-size: 0.84rem;
      line-height: 1.5;
    }
    .tg-actions {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 0.5rem;
    }
    .tg-btn {
      text-align: center;
      padding: 0.55rem 0.6rem;
      border-radius: 8px;
      font-size: 0.8rem;
      font-weight: 600;
      background-color: var(--surface-alt);
      border: 1px solid var(--border);
      color: var(--fg-muted);
    }
    .tg-btn-approve {
      grid-column: span 2;
      background-color: rgba(52, 211, 153, 0.12);
      border-color: rgba(52, 211, 153, 0.35);
      color: var(--ok);
    }

    /* Sections */
    .section {
      padding: 4rem 0;
      border-bottom: 1px solid var(--border);
    }
    .section:last-of-type { border-bottom: none; }
    .split-section {
      display: grid;
      grid-template-columns: minmax(0, 0.85fr) minmax(0, 1.15fr);
      gap: 3rem;
      align-items: start;
    }
    h2 {
      font-family: var(--font-display);
      font-size: clamp(1.5rem, 2.8vw, 2rem);
      font-weight: 700;
      letter-spacing: -0.025em;
      line-height: 1.2;
      margin-bottom: 0.75rem;
    }
    .section-intro {
      color: var(--fg-muted);
      max-width: 44ch;
      font-size: 0.96rem;
    }
    .feature-rows {
      display: flex;
      flex-direction: column;
    }
    .feature-row {
      display: flex;
      gap: 1rem;
      padding: 1.35rem 0;
      border-bottom: 1px solid var(--border);
    }
    .feature-row:first-child { padding-top: 0; }
    .feature-row:last-child { border-bottom: none; padding-bottom: 0; }
    .feature-icon {
      width: 36px;
      height: 36px;
      border-radius: 8px;
      background-color: var(--surface);
      border: 1px solid var(--border);
      color: var(--accent);
      display: flex;
      align-items: center;
      justify-content: center;
      flex-shrink: 0;
      margin-top: 0.15rem;
    }
    .feature-row h3 {
      font-size: 1.05rem;
      font-weight: 600;
      margin-bottom: 0.3rem;
    }
    .feature-row p {
      color: var(--fg-muted);
      font-size: 0.93rem;
      max-width: 58ch;
    }

    .flow-list {
      list-style: none;
      display: flex;
      flex-direction: column;
      gap: 1.25rem;
    }
    .flow-item {
      background-color: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 1.25rem 1.35rem;
    }
    .flow-item h3 {
      font-size: 1rem;
      font-weight: 600;
      margin-bottom: 0.35rem;
    }
    .flow-item p {
      color: var(--fg-muted);
      font-size: 0.92rem;
    }
    code {
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 0.86em;
      background-color: var(--surface-alt);
      border: 1px solid var(--border);
      padding: 0.12rem 0.38rem;
      border-radius: 5px;
      color: var(--fg);
    }
    @media (max-width: 860px) {
      .hero { padding: 3rem 0; }
      .hero-grid, .split-section {
        grid-template-columns: minmax(0, 1fr);
        gap: 2.25rem;
      }
      .hero-grid > *, .split-section > * { min-width: 0; }
      .section { padding: 3rem 0; }
    }
    @media (max-width: 480px) {
      .hero-actions { flex-direction: column; align-items: stretch; }
      .btn-primary { width: 100%; }
      .btn-link { justify-content: center; }
    }
"""

_DOC_EXTRA_CSS = """
    .doc {
      max-width: 72ch;
      margin: 2.5rem auto 3.5rem;
      background-color: var(--surface);
      border: 1px solid var(--border);
      border-radius: 14px;
      padding: 2.25rem 2rem;
    }
    .doc h1 {
      font-family: var(--font-display);
      font-size: clamp(1.65rem, 3vw, 2.1rem);
      letter-spacing: -0.025em;
      margin-bottom: 0.35rem;
    }
    .updated {
      color: var(--fg-subtle);
      font-size: 0.875rem;
      margin-bottom: 1.75rem;
    }
    .doc h2 {
      font-family: var(--font-display);
      font-size: 1.15rem;
      margin: 1.75rem 0 0.55rem;
      color: var(--fg);
    }
    .doc p, .doc li {
      color: var(--fg-muted);
      font-size: 0.95rem;
      margin-bottom: 0.7rem;
    }
    .doc ul {
      padding-left: 1.25rem;
      margin-bottom: 0.85rem;
    }
    code {
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 0.86em;
      background-color: var(--surface-alt);
      border: 1px solid var(--border);
      padding: 0.12rem 0.38rem;
      border-radius: 5px;
      color: var(--fg);
    }
    @media (max-width: 640px) {
      .doc { margin: 1.5rem auto 2.5rem; padding: 1.5rem 1.15rem; }
    }
"""


def _nav_header(tg_url: str) -> str:
    return (
        "  <header>\n"
        '    <div class="container nav-bar">\n'
        '      <a href="/" class="brand">\n'
        '        <img src="/logo.svg" alt="Email Agent logo" width="32" height="32">\n'
        "        <span>Email Agent</span>\n"
        "      </a>\n"
        '      <nav class="desktop-nav" aria-label="Primary">\n'
        "        <ul>\n"
        '          <li><a href="/#how-it-works">How it works</a></li>\n'
        '          <li><a href="/privacy">Privacy</a></li>\n'
        '          <li><a href="/terms">Terms</a></li>\n'
        f'          <li><a href="{tg_url}" target="_blank" '
        'rel="noopener noreferrer" class="nav-cta">Open Telegram</a></li>\n'
        "        </ul>\n"
        "      </nav>\n"
        '      <div class="mobile-actions">\n'
        f'        <a href="{tg_url}" target="_blank" '
        'rel="noopener noreferrer" class="nav-cta">Telegram</a>\n'
        '        <details class="mobile-menu">\n'
        '          <summary aria-label="Open navigation menu">\n'
        '            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" '
        'stroke="currentColor" stroke-width="2" stroke-linecap="round" '
        'stroke-linejoin="round" aria-hidden="true">\n'
        '              <line x1="4" x2="20" y1="7" y2="7"/>\n'
        '              <line x1="4" x2="20" y1="12" y2="12"/>\n'
        '              <line x1="4" x2="20" y1="17" y2="17"/>\n'
        "            </svg>\n"
        "          </summary>\n"
        '          <nav class="mobile-drawer" aria-label="Mobile navigation">\n'
        '            <a href="/#how-it-works">How it works</a>\n'
        '            <a href="/privacy">Privacy Policy</a>\n'
        '            <a href="/terms">Terms of Service</a>\n'
        "          </nav>\n"
        "        </details>\n"
        "      </div>\n"
        "    </div>\n"
        "  </header>"
    )


def _footer(tg_url: str, support_email: str) -> str:
    esc_email = html.escape(support_email)
    return (
        "  <footer>\n"
        '    <div class="container footer-inner">\n'
        "      <p>&copy; 2026 Email Agent. Encrypted Gmail &amp; Telegram Assistant.</p>\n"
        '      <div class="footer-links">\n'
        '        <a href="/privacy">Privacy Policy</a>\n'
        '        <a href="/terms">Terms of Service</a>\n'
        f'        <a href="{tg_url}" target="_blank" '
        'rel="noopener noreferrer">Telegram Bot</a>\n'
        f'        <a href="mailto:{esc_email}">{esc_email}</a>\n'
        "      </div>\n"
        "    </div>\n"
        "  </footer>"
    )


def render_home_page(bot_username: str, support_email: str = "voxoraservice@gmail.com") -> str:
    """Render the public Email Agent landing page."""
    clean_bot = bot_username.lstrip("@") or "EmailAgentBot"
    esc_bot = html.escape(clean_bot)
    tg_url = f"https://t.me/{esc_bot}"

    template = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Email Agent — AI Gmail Assistant on Telegram</title>
  <meta name="description"
        content="Triage Gmail, get AI summaries, and approve reply drafts inside Telegram.">
__VERIFICATION__
__FONTS__
__FAVICON__
  <style>
__CSS__
  </style>
</head>
<body>
__HEADER__
  <main>
    <section class="hero">
      <div class="container hero-grid">
        <div>
          <div class="hero-brand-mark">
            <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor"
                 stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10"/>
            </svg>
            <span>OAuth 2.0 PKCE &middot; AES-256-GCM Encrypted</span>
          </div>
          <h1>Triage Gmail and approve replies inside Telegram</h1>
          <p class="hero-lead">
            Email Agent syncs your Gmail inbox, summarizes important threads, and drafts
            replies for your review. Nothing is ever sent without your tap.
          </p>
          <div class="hero-actions">
            <a href="__TG_URL__" target="_blank" rel="noopener noreferrer" class="btn-primary">
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor"
                   stroke-width="2" stroke-linecap="round" stroke-linejoin="round"
                   aria-hidden="true">
                <path d="m22 2-7 20-4-9-9-4Z"/>
                <path d="M22 2 11 13"/>
              </svg>
              <span>Open @__BOT__ on Telegram</span>
            </a>
            <a href="#how-it-works" class="btn-link">How Telegram linking works &rarr;</a>
          </div>
        </div>

        <aside class="tg-preview" aria-label="Example Telegram draft notification">
          <div class="tg-header">
            <div class="tg-bot-id">
              <img src="/logo.svg" alt="" width="24" height="24" aria-hidden="true">
              <span>@__BOT__</span>
            </div>
            <span class="tg-status">Ready for approval</span>
          </div>
          <div class="tg-bubble">
            <div class="tg-meta">Needs Reply &middot; Priority</div>
            <div class="tg-subject">Re: Q1 Partnership Proposal</div>
            <p class="tg-body">
              "Thanks for sending the updated timeline. Thursday at 2:00 PM IST works well
              for our team—I'll send the calendar invite shortly."
            </p>
          </div>
          <div class="tg-actions" aria-hidden="true">
            <div class="tg-btn tg-btn-approve">Approve &amp; Send</div>
            <div class="tg-btn">Revise Draft</div>
            <div class="tg-btn">Ignore</div>
          </div>
        </aside>
      </div>
    </section>

    <section class="section" id="features">
      <div class="container split-section">
        <div>
          <h2>Designed for human-in-the-loop email</h2>
          <p class="section-intro">
            Skip inbox clutter while keeping full control over every message sent from
            your Gmail address.
          </p>
        </div>
        <div class="feature-rows">
          <div class="feature-row">
            <div class="feature-icon" aria-hidden="true">
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor"
                   stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <rect width="20" height="16" x="2" y="4" rx="2"/>
                <path d="m22 7-8.97 5.7a1.94 1.94 0 0 1-2.06 0L2 7"/>
              </svg>
            </div>
            <div>
              <h3>Concise Summaries &amp; Scheduled Digests</h3>
              <p>
                Incoming emails are classified by priority, summarized into key points, and
                delivered in scheduled daily digests on Telegram.
              </p>
            </div>
          </div>
          <div class="feature-row">
            <div class="feature-icon" aria-hidden="true">
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor"
                   stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <path d="M12 20h9"/>
                <path d="M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4Z"/>
              </svg>
            </div>
            <div>
              <h3>One-Tap Approval or Voice Revisions</h3>
              <p>
                Approve AI-drafted replies directly from Telegram, or send a quick text or
                voice note to revise the tone before sending.
              </p>
            </div>
          </div>
          <div class="feature-row">
            <div class="feature-icon" aria-hidden="true">
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor"
                   stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <rect width="18" height="11" x="3" y="11" rx="2" ry="2"/>
                <path d="M7 11V7a5 5 0 0 1 10 0v4"/>
              </svg>
            </div>
            <div>
              <h3>Encrypted Tokens &amp; Your Own Groq Key</h3>
              <p>
                Google OAuth refresh tokens and your personal Groq API key are encrypted
                with AES-256-GCM. Revoke access anytime.
              </p>
            </div>
          </div>
        </div>
      </div>
    </section>

    <section class="section" id="how-it-works">
      <div class="container split-section">
        <div>
          <h2>Connect in under a minute</h2>
          <p class="section-intro">
            Gmail linking always starts inside Telegram so your Google account connects
            directly to your private bot chat.
          </p>
        </div>
        <ol class="flow-list">
          <li class="flow-item">
            <h3>Start @__BOT__ on Telegram</h3>
            <p>
              Open <a href="__TG_URL__" target="_blank"
              rel="noopener noreferrer">t.me/__BOT__</a> and send <code>/start</code>.
              The bot generates a personal Google OAuth link tied to your Telegram chat.
            </p>
          </li>
          <li class="flow-item">
            <h3>Authorize Gmail &amp; Add Groq Key</h3>
            <p>
              Approve Gmail access via Google OAuth 2.0 PKCE, then send
              <code>/setkey</code> with your personal Groq API key.
            </p>
          </li>
          <li class="flow-item">
            <h3>Review, Approve &amp; Send</h3>
            <p>
              Receive real-time digests and draft previews in Telegram. Tap
              <strong>Approve</strong> when you are ready to send.
            </p>
          </li>
        </ol>
      </div>
    </section>
  </main>
__FOOTER__
</body>
</html>"""

    return (
        template.replace("__VERIFICATION__", _GOOGLE_VERIFICATION_META)
        .replace("__FONTS__", _FONT_LINK)
        .replace("__FAVICON__", FAVICON_HEAD)
        .replace("__CSS__", _BASE_CSS + _HOME_EXTRA_CSS)
        .replace("__HEADER__", _nav_header(tg_url))
        .replace("__FOOTER__", _footer(tg_url, support_email))
        .replace("__TG_URL__", tg_url)
        .replace("__BOT__", esc_bot)
    )


def render_privacy_page(bot_username: str, support_email: str = "voxoraservice@gmail.com") -> str:
    """Render the Privacy Policy HTML page."""
    clean_bot = bot_username.lstrip("@") or "EmailAgentBot"
    tg_url = f"https://t.me/{html.escape(clean_bot)}"
    esc_email = html.escape(support_email)

    template = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Privacy Policy — Email Agent</title>
__FONTS__
__FAVICON__
  <style>
__CSS__
  </style>
</head>
<body>
__HEADER__
  <main class="container">
    <article class="doc">
      <h1>Privacy Policy</h1>
      <p class="updated">Effective Date: December 14, 2026</p>

      <p>
        Email Agent ("we", "our", or "the Service") is an AI-assisted email triage and
        drafting tool that connects your Gmail account with Telegram. This policy explains
        what data we access, how we protect it, and how you control it.
      </p>

      <h2>1. Information We Access</h2>
      <ul>
        <li>
          <strong>Google Account Profile:</strong> Your email address, name, and Google
          account identifier via OpenID Connect.
        </li>
        <li>
          <strong>Gmail Data:</strong> Email metadata, message bodies, and thread IDs via
          <code>gmail.readonly</code>, <code>gmail.modify</code>, and
          <code>gmail.send</code>, strictly to sync, summarize, draft replies, and send
          emails you explicitly approve.
        </li>
        <li>
          <strong>Telegram Account:</strong> Your Telegram chat ID to deliver summaries,
          drafts, and notifications.
        </li>
        <li>
          <strong>User-Provided API Keys:</strong> Your personal Groq API key (BYOK), if
          configured via <code>/setkey</code>.
        </li>
      </ul>

      <h2>2. How We Use &amp; Protect Your Data</h2>
      <ul>
        <li>
          Google OAuth refresh tokens and user API keys are encrypted at rest using
          <strong>AES-256-GCM</strong>.
        </li>
        <li>
          Short-lived access tokens are cached temporarily in encrypted form and
          automatically expire.
        </li>
        <li>
          Emails are never sent automatically without your explicit approval in Telegram
          or the API.
        </li>
        <li>
          To generate summaries and reply drafts, Groq receives sender information, subject,
          timestamp, and redacted email body content for inference processing using your
          configured API key.
        </li>
        <li>
          We do <strong>not</strong> sell your personal data, share it with advertisers,
          or use your Gmail data to train third-party AI models.
        </li>
      </ul>

      <h2>3. Google API Services User Data Policy</h2>
      <p>
        Email Agent's use and transfer to any other app of information received from Google
        APIs will adhere to the
        <a href="https://developers.google.com/terms/api-services-user-data-policy"
           target="_blank" rel="noopener noreferrer">Google API Services User Data Policy</a>,
        including the Limited Use requirements.
      </p>

      <h2>4. Data Retention &amp; Revocation</h2>
      <p>
        You may disconnect your Telegram link or revoke Google OAuth access at any time from
        your
        <a href="https://myaccount.google.com/permissions"
           target="_blank" rel="noopener noreferrer">Google Account Permissions</a>
        page or by contacting us to delete your stored records.
      </p>

      <h2>5. Contact</h2>
      <p>
        For privacy questions or data deletion requests, contact
        <a href="mailto:__EMAIL__">__EMAIL__</a>.
      </p>
    </article>
  </main>
__FOOTER__
</body>
</html>"""

    return (
        template.replace("__VERIFICATION__", _GOOGLE_VERIFICATION_META)
        .replace("__FONTS__", _FONT_LINK)
        .replace("__FAVICON__", FAVICON_HEAD)
        .replace("__CSS__", _BASE_CSS + _DOC_EXTRA_CSS)
        .replace("__HEADER__", _nav_header(tg_url))
        .replace("__FOOTER__", _footer(tg_url, support_email))
        .replace("__EMAIL__", esc_email)
    )


def render_terms_page(bot_username: str, support_email: str = "voxoraservice@gmail.com") -> str:
    """Render the Terms of Service HTML page."""
    clean_bot = bot_username.lstrip("@") or "EmailAgentBot"
    tg_url = f"https://t.me/{html.escape(clean_bot)}"
    esc_email = html.escape(support_email)

    template = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Terms of Service — Email Agent</title>
__FONTS__
__FAVICON__
  <style>
__CSS__
  </style>
</head>
<body>
__HEADER__
  <main class="container">
    <article class="doc">
      <h1>Terms of Service</h1>
      <p class="updated">Effective Date: December 14, 2026</p>

      <p>
        By connecting your Google or Telegram account to Email Agent, you agree to these
        Terms of Service.
      </p>

      <h2>1. Service Description</h2>
      <p>
        Email Agent provides automated email synchronization, AI-powered summaries, and
        draft reply generation delivered through Telegram.
      </p>

      <h2>2. User Responsibilities</h2>
      <ul>
        <li>
          You are responsible for reviewing all AI-generated email drafts before
          approving them to be sent from your Gmail account.
        </li>
        <li>
          You must comply with Google's Terms of Service, Telegram's Terms of Service,
          and Groq's usage policies when using your personal API key.
        </li>
        <li>
          You agree not to use the Service for spam, unsolicited bulk email, or unlawful
          activity.
        </li>
      </ul>

      <h2>3. Availability &amp; Warranty Disclaimer</h2>
      <p>
        The Service is provided on an "as is" and "as available" basis without warranties
        of any kind. External provider outages (Gmail, Telegram, Groq) may temporarily
        affect delivery or synchronization.
      </p>

      <h2>4. Termination</h2>
      <p>
        You may stop using the Service at any time by revoking OAuth access in your
        Google Account settings or unlinking your Telegram bot.
      </p>

      <h2>5. Contact</h2>
      <p>
        Questions regarding these terms may be sent to
        <a href="mailto:__EMAIL__">__EMAIL__</a>.
      </p>
    </article>
  </main>
__FOOTER__
</body>
</html>"""

    return (
        template.replace("__VERIFICATION__", _GOOGLE_VERIFICATION_META)
        .replace("__FONTS__", _FONT_LINK)
        .replace("__FAVICON__", FAVICON_HEAD)
        .replace("__CSS__", _BASE_CSS + _DOC_EXTRA_CSS)
        .replace("__HEADER__", _nav_header(tg_url))
        .replace("__FOOTER__", _footer(tg_url, support_email))
        .replace("__EMAIL__", esc_email)
    )
