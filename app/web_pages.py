"""Public landing, privacy policy, and terms of service HTML pages."""

import html

FAVICON_HEAD = (
    '  <link rel="icon" type="image/svg+xml" href="/favicon.svg">\n'
    '  <link rel="icon" type="image/x-icon" href="/favicon.ico">\n'
    '  <link rel="apple-touch-icon" href="/app-icon.png">'
)

_BASE_CSS = """
    :root {
      --bg: #0b0f17;
      --surface: #121826;
      --surface-2: #172033;
      --border: rgba(148, 163, 184, 0.16);
      --border-strong: rgba(56, 189, 248, 0.35);
      --fg: #f8fafc;
      --muted: #94a3b8;
      --accent: #38bdf8;
      --btn-bg: #0284c7;
      --btn-hover: #0369a1;
      --ok: #34d399;
    }
    * { box-sizing: border-box; margin: 0; padding: 0; }
    ::selection { background: rgba(56, 189, 248, 0.25); color: var(--fg); }
    html { scroll-behavior: smooth; }
    body {
      font-family: -apple-system, BlinkMacSystemFont, "Inter", "Segoe UI", Roboto, sans-serif;
      background:
        radial-gradient(900px 420px at 50% -10%, rgba(56, 189, 248, 0.14), transparent 70%),
        var(--bg);
      color: var(--fg);
      min-height: 100vh;
      line-height: 1.6;
      -webkit-font-smoothing: antialiased;
      display: flex;
      flex-direction: column;
    }
    a { color: var(--accent); text-decoration: none; }
    a:hover { text-decoration: underline; }
    a:focus-visible, button:focus-visible {
      outline: 2px solid var(--accent);
      outline-offset: 2px;
    }
    .container {
      width: 100%;
      max-width: 980px;
      margin: 0 auto;
      padding: 0 1.25rem;
    }
    header {
      border-bottom: 1px solid var(--border);
      background: rgba(11, 15, 23, 0.8);
      backdrop-filter: blur(10px);
      position: sticky;
      top: 0;
      z-index: 10;
    }
    .nav-bar {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 1rem;
      height: 64px;
    }
    .brand {
      display: inline-flex;
      align-items: center;
      gap: 0.65rem;
      color: var(--fg);
      font-weight: 650;
      font-size: 1rem;
      letter-spacing: -0.01em;
    }
    .brand:hover { text-decoration: none; }
    .brand img {
      width: 30px;
      height: 30px;
      border-radius: 8px;
      display: block;
    }
    nav ul {
      list-style: none;
      display: flex;
      align-items: center;
      gap: 1.25rem;
      font-size: 0.9rem;
    }
    nav a { color: var(--muted); font-weight: 500; }
    nav a:hover { color: var(--fg); text-decoration: none; }
    .nav-cta {
      background: var(--btn-bg);
      color: #ffffff !important;
      padding: 0.45rem 0.9rem;
      border-radius: 8px;
      font-weight: 600;
      transition: background 150ms ease;
    }
    .nav-cta:hover { background: var(--btn-hover); }
    main { flex: 1; }
    footer {
      border-top: 1px solid var(--border);
      padding: 2rem 0;
      color: var(--muted);
      font-size: 0.85rem;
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
    .footer-links a { color: var(--muted); }
    .footer-links a:hover { color: var(--fg); }
"""

_HOME_EXTRA_CSS = """
    .hero {
      padding: 4.5rem 0 3.5rem;
      text-align: center;
    }
    .hero-badge {
      display: inline-flex;
      align-items: center;
      gap: 0.45rem;
      padding: 0.35rem 0.85rem;
      border-radius: 999px;
      background: rgba(52, 211, 153, 0.1);
      border: 1px solid rgba(52, 211, 153, 0.28);
      color: var(--ok);
      font-size: 0.8125rem;
      font-weight: 500;
      margin-bottom: 1.5rem;
    }
    .hero-icon {
      width: 72px;
      height: 72px;
      border-radius: 18px;
      margin: 0 auto 1.25rem;
      display: block;
      box-shadow: 0 12px 32px rgba(2, 132, 199, 0.25);
    }
    h1 {
      font-size: clamp(2rem, 4.5vw, 3rem);
      font-weight: 700;
      letter-spacing: -0.03em;
      line-height: 1.15;
      max-width: 720px;
      margin: 0 auto 1rem;
    }
    .hero-sub {
      color: var(--muted);
      font-size: 1.0625rem;
      max-width: 600px;
      margin: 0 auto 2rem;
    }
    .cta-group {
      display: flex;
      flex-wrap: wrap;
      justify-content: center;
      gap: 0.85rem;
    }
    .btn-primary, .btn-secondary {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 0.55rem;
      padding: 0.85rem 1.4rem;
      border-radius: 10px;
      font-weight: 600;
      font-size: 0.95rem;
      transition: background 150ms ease, border-color 150ms ease, transform 150ms ease;
    }
    .btn-primary {
      background: var(--btn-bg);
      color: #ffffff;
      border: 1px solid rgba(255, 255, 255, 0.1);
    }
    .btn-primary:hover {
      background: var(--btn-hover);
      text-decoration: none;
      transform: translateY(-1px);
    }
    .btn-secondary {
      background: var(--surface);
      color: var(--fg);
      border: 1px solid var(--border);
    }
    .btn-secondary:hover {
      border-color: var(--border-strong);
      background: var(--surface-2);
      text-decoration: none;
    }
    .section { padding: 3rem 0; }
    .section-title {
      font-size: 1.5rem;
      font-weight: 650;
      letter-spacing: -0.02em;
      margin-bottom: 0.5rem;
      text-align: center;
    }
    .section-sub {
      color: var(--muted);
      text-align: center;
      margin-bottom: 2rem;
      font-size: 0.95rem;
    }
    .grid-3 {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(250px, 1fr));
      gap: 1.15rem;
    }
    .card {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 14px;
      padding: 1.5rem;
    }
    .card-icon {
      width: 40px;
      height: 40px;
      border-radius: 10px;
      background: rgba(56, 189, 248, 0.12);
      color: var(--accent);
      display: flex;
      align-items: center;
      justify-content: center;
      margin-bottom: 1rem;
    }
    .card h3 {
      font-size: 1.05rem;
      font-weight: 600;
      margin-bottom: 0.45rem;
    }
    .card p { color: var(--muted); font-size: 0.9rem; }
    .steps {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 16px;
      padding: 2rem;
      margin-bottom: 2rem;
    }
    .step-list {
      list-style: none;
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
      gap: 1.5rem;
      margin-top: 1.5rem;
    }
    .step-num {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      width: 28px;
      height: 28px;
      border-radius: 999px;
      background: rgba(56, 189, 248, 0.15);
      color: var(--accent);
      font-weight: 700;
      font-size: 0.85rem;
      margin-bottom: 0.65rem;
    }
    .step-list h3 { font-size: 1rem; margin-bottom: 0.35rem; }
    .step-list p { color: var(--muted); font-size: 0.88rem; }
    @media (max-width: 640px) {
      .hero { padding: 3rem 0 2.5rem; }
      nav ul { gap: 0.85rem; }
      nav li:first-child { display: none; }
    }
"""

_DOC_EXTRA_CSS = """
    .doc {
      max-width: 760px;
      margin: 2.5rem auto 3.5rem;
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 16px;
      padding: 2.25rem 2rem;
    }
    .doc h1 {
      font-size: 1.85rem;
      letter-spacing: -0.02em;
      margin-bottom: 0.4rem;
    }
    .updated {
      color: var(--muted);
      font-size: 0.875rem;
      margin-bottom: 1.75rem;
    }
    .doc h2 {
      font-size: 1.125rem;
      margin: 1.5rem 0 0.5rem;
      color: var(--fg);
    }
    .doc p, .doc li {
      color: var(--muted);
      font-size: 0.94rem;
      margin-bottom: 0.65rem;
    }
    .doc ul {
      padding-left: 1.25rem;
      margin-bottom: 0.75rem;
    }
"""


def _nav_header(tg_url: str) -> str:
    return (
        "  <header>\n"
        '    <div class="container nav-bar">\n'
        '      <a href="/" class="brand">\n'
        '        <img src="/app-icon.png" alt="Email Agent logo" width="30" height="30">\n'
        "        <span>Email Agent</span>\n"
        "      </a>\n"
        '      <nav aria-label="Primary">\n'
        "        <ul>\n"
        '          <li><a href="/#features">Features</a></li>\n'
        '          <li><a href="/privacy">Privacy</a></li>\n'
        '          <li><a href="/terms">Terms</a></li>\n'
        f'          <li><a href="{tg_url}" target="_blank" '
        'rel="noopener noreferrer" class="nav-cta">Open Telegram</a></li>\n'
        "        </ul>\n"
        "      </nav>\n"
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
        content="Triage Gmail, get AI summaries, and approve reply drafts on Telegram.">
__FAVICON__
  <style>
__CSS__
  </style>
</head>
<body>
__HEADER__
  <main>
    <section class="hero">
      <div class="container">
        <img src="/app-icon.png" alt="Email Agent icon" class="hero-icon"
             width="72" height="72" fetchpriority="high">
        <div class="hero-badge">
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor"
               stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10"/>
          </svg>
          <span>AES-256 Encrypted &middot; OAuth 2.0 PKCE</span>
        </div>
        <h1>Your AI Gmail Assistant, Right Inside Telegram</h1>
        <p class="hero-sub">
          Email Agent syncs your Gmail inbox, prioritizes important threads, drafts replies
          with AI, and lets you review, edit, and send—without leaving Telegram.
        </p>
        <div class="cta-group">
          <a href="__TG_URL__" target="_blank" rel="noopener noreferrer" class="btn-primary">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor"
                 stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <path d="m22 2-7 20-4-9-9-4Z"/>
              <path d="M22 2 11 13"/>
            </svg>
            <span>Start @__BOT__ on Telegram</span>
          </a>
          <a href="/api/v1/auth/google/start?redirect=true" class="btn-secondary">
            <span>Connect Gmail Account</span>
          </a>
        </div>
      </div>
    </section>

    <section class="section" id="features">
      <div class="container">
        <h2 class="section-title">Built for fast, human-in-the-loop email</h2>
        <p class="section-sub">Nothing is ever sent without your explicit approval.</p>
        <div class="grid-3">
          <article class="card">
            <div class="card-icon" aria-hidden="true">
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor"
                   stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <rect width="20" height="16" x="2" y="4" rx="2"/>
                <polyline points="22,6 12,13 2,6"/>
              </svg>
            </div>
            <h3>Smart Triage &amp; Digests</h3>
            <p>
              Automatic classification, concise thread summaries, action-item extraction,
              and scheduled daily digests delivered to Telegram.
            </p>
          </article>
          <article class="card">
            <div class="card-icon" aria-hidden="true">
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor"
                   stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <path d="M12 20h9"/>
                <path d="M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4Z"/>
              </svg>
            </div>
            <h3>Approve or Revise Drafts</h3>
            <p>
              Review AI-generated reply drafts with one-tap Approve, Revise, or Reject
              buttons—or reply with a voice note to dictate edits.
            </p>
          </article>
          <article class="card">
            <div class="card-icon" aria-hidden="true">
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor"
                   stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <rect width="18" height="11" x="3" y="11" rx="2" ry="2"/>
                <path d="M7 11V7a5 5 0 0 1 10 0v4"/>
              </svg>
            </div>
            <h3>Private &amp; Encrypted</h3>
            <p>
              OAuth tokens and your personal Groq API key are encrypted with AES-256-GCM.
              Disconnect anytime to revoke access immediately.
            </p>
          </article>
        </div>
      </div>
    </section>

    <section class="section">
      <div class="container">
        <div class="steps">
          <h2 class="section-title">Get started in 3 steps</h2>
          <ol class="step-list">
            <li>
              <span class="step-num">1</span>
              <h3>Open the Telegram Bot</h3>
              <p>
                Start <a href="__TG_URL__" target="_blank"
                rel="noopener noreferrer">@__BOT__</a> on Telegram and tap
                <strong>Connect Gmail</strong>.
              </p>
            </li>
            <li>
              <span class="step-num">2</span>
              <h3>Authorize &amp; Set Key</h3>
              <p>
                Sign in with Google OAuth 2.0 PKCE and add your personal Groq API key
                using <code>/setkey</code>.
              </p>
            </li>
            <li>
              <span class="step-num">3</span>
              <h3>Triage &amp; Send</h3>
              <p>
                Receive instant summaries and draft previews on Telegram—approve to send
                via your Gmail.
              </p>
            </li>
          </ol>
        </div>
      </div>
    </section>
  </main>
__FOOTER__
</body>
</html>"""

    return (
        template.replace("__FAVICON__", FAVICON_HEAD)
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
        template.replace("__FAVICON__", FAVICON_HEAD)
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
        template.replace("__FAVICON__", FAVICON_HEAD)
        .replace("__CSS__", _BASE_CSS + _DOC_EXTRA_CSS)
        .replace("__HEADER__", _nav_header(tg_url))
        .replace("__FOOTER__", _footer(tg_url, support_email))
        .replace("__EMAIL__", esc_email)
    )
