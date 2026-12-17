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
    '  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700'
    '&display=swap" rel="stylesheet">\n'
    '  <link href="https://fonts.googleapis.com/css2?family=Material+Symbols+Outlined'
    ':wght,FILL@100..700,0..1&display=swap" rel="stylesheet">'
)

_BASE_CSS = """
    :root {
      --surface: #f9f9fe;
      --surface-low: #f3f3f9;
      --surface-container: #ededf3;
      --surface-high: #e8e8ed;
      --surface-lowest: #ffffff;
      --on-surface: #1a1c20;
      --on-surface-variant: #424654;
      --primary: #0055c7;
      --primary-container: #256eec;
      --primary-fixed: #d9e2ff;
      --on-primary: #ffffff;
      --on-primary-fixed: #001945;
      --secondary: #5e50ae;
      --secondary-fixed: #e5deff;
      --outline: #727786;
      --outline-variant: #c2c6d7;
      --error: #ba1a1a;
      --error-container: #ffdad6;
      --radius-md: 8px;
      --radius-lg: 12px;
      --radius-xl: 16px;
      --shadow-ambient: 0 8px 24px rgba(20, 30, 50, 0.06), 0 2px 6px rgba(20, 30, 50, 0.04);
      --shadow-sm: 0 1px 3px rgba(20, 30, 50, 0.06);
      --font-sans: "Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    }
    *, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }
    html { scroll-behavior: smooth; }
    ::selection { background: var(--primary-fixed); color: var(--on-primary-fixed); }
    body {
      font-family: var(--font-sans);
      background-color: var(--surface);
      color: var(--on-surface);
      min-height: 100vh;
      line-height: 1.6;
      -webkit-font-smoothing: antialiased;
      -moz-osx-font-smoothing: grayscale;
      display: flex;
      flex-direction: column;
      overflow-x: hidden;
    }
    a { color: inherit; text-decoration: none; }
    a:focus-visible, button:focus-visible, summary:focus-visible {
      outline: 2px solid var(--primary);
      outline-offset: 2px;
    }
    .material-symbols-outlined {
      font-variation-settings: 'FILL' 0, 'wght' 400, 'GRAD' 0, 'opsz' 24;
      font-size: 20px;
      line-height: 1;
      user-select: none;
      display: inline-flex;
      align-items: center;
      justify-content: center;
    }
    .icon-sm { font-size: 16px; }
    .icon-md { font-size: 18px; }
    .icon-lg { font-size: 22px; }
    .icon-xl { font-size: 24px; }
    .container {
      width: 100%;
      max-width: 1280px;
      margin: 0 auto;
      padding: 0 1.5rem;
    }
    /* Sticky Floating Nav */
    .nav-wrap {
      padding: 1rem 1rem 0;
      position: sticky;
      top: 0;
      z-index: 50;
    }
    .nav-bar {
      max-width: 1280px;
      margin: 0 auto;
      padding: 0.75rem 1.5rem;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 1rem;
      background: rgba(255, 255, 255, 0.78);
      backdrop-filter: blur(16px);
      -webkit-backdrop-filter: blur(16px);
      border: 1px solid rgba(194, 198, 215, 0.45);
      border-radius: var(--radius-lg);
      box-shadow: var(--shadow-sm);
    }
    .brand {
      display: inline-flex;
      align-items: center;
      gap: 0.625rem;
      font-weight: 700;
      font-size: 1rem;
      letter-spacing: -0.015em;
      color: var(--on-surface);
      flex-shrink: 0;
    }
    .brand img {
      width: 32px;
      height: 32px;
      border-radius: 8px;
      display: block;
    }
    .nav-center {
      display: flex;
      align-items: center;
      gap: 1.75rem;
    }
    .nav-link {
      font-size: 0.875rem;
      font-weight: 500;
      color: var(--on-surface-variant);
      transition: color 180ms ease;
    }
    .nav-link:hover, .nav-link.active { color: var(--primary); }
    .nav-link.active { font-weight: 600; }
    .nav-right {
      display: flex;
      align-items: center;
      gap: 1.35rem;
    }
    .btn-primary {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 0.5rem;
      padding: 0.5rem 1rem;
      border-radius: var(--radius-md);
      background-color: var(--primary);
      color: var(--on-primary);
      font-size: 0.875rem;
      font-weight: 500;
      box-shadow: var(--shadow-sm);
      transition: background-color 180ms ease, transform 120ms ease;
      white-space: nowrap;
    }
    .btn-primary:hover { background-color: var(--primary-container); }
    .btn-primary:active { transform: scale(0.98); }
    .btn-primary-lg { padding: 0.875rem 1.5rem; }
    .btn-secondary-lg {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      padding: 0.875rem 1.5rem;
      border-radius: var(--radius-md);
      background-color: rgba(217, 226, 255, 0.6);
      color: var(--primary);
      font-size: 0.875rem;
      font-weight: 500;
      transition: background-color 180ms ease;
      white-space: nowrap;
    }
    .btn-secondary-lg:hover { background-color: var(--primary-fixed); }
    /* Mobile Nav (<details>) */
    .mobile-menu { display: none; position: relative; }
    .mobile-menu summary {
      list-style: none;
      cursor: pointer;
      padding: 0.5rem;
      border-radius: var(--radius-md);
      color: var(--on-surface-variant);
      display: inline-flex;
      align-items: center;
      justify-content: center;
    }
    .mobile-menu summary::-webkit-details-marker { display: none; }
    .mobile-menu summary:hover { background: var(--surface-low); color: var(--on-surface); }
    .mobile-drawer {
      position: absolute;
      right: 0;
      top: calc(100% + 0.75rem);
      width: 240px;
      background: rgba(255, 255, 255, 0.96);
      backdrop-filter: blur(16px);
      border: 1px solid rgba(194, 198, 215, 0.5);
      border-radius: var(--radius-lg);
      padding: 0.75rem;
      box-shadow: var(--shadow-ambient);
      display: flex;
      flex-direction: column;
      gap: 0.25rem;
      z-index: 60;
    }
    .mobile-drawer a {
      padding: 0.55rem 0.75rem;
      border-radius: var(--radius-md);
      font-size: 0.875rem;
      font-weight: 500;
      color: var(--on-surface-variant);
    }
    .mobile-drawer a:hover { background: var(--surface-low); color: var(--primary); }
    .mobile-drawer .divider {
      height: 1px;
      background: rgba(194, 198, 215, 0.45);
      margin: 0.35rem 0;
    }
    .mobile-drawer .btn-primary {
      margin-top: 0.25rem;
      color: var(--on-primary);
      text-align: center;
    }
    .mobile-drawer .btn-primary:hover {
      background: var(--primary-container);
      color: var(--on-primary);
    }
    /* Footer */
    footer {
      background-color: var(--surface-low);
      border-top: 1px solid rgba(194, 198, 215, 0.45);
      margin-top: auto;
    }
    .footer-inner {
      max-width: 1280px;
      margin: 0 auto;
      padding: 3rem 2rem;
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 2rem;
    }
    .footer-brand { max-width: 420px; }
    .footer-brand .brand { margin-bottom: 0.65rem; }
    .footer-brand img { width: 28px; height: 28px; border-radius: 6px; }
    .footer-copy {
      font-size: 0.8125rem;
      color: var(--on-surface-variant);
      line-height: 1.5;
    }
    .footer-nav {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 1.5rem;
    }
    .footer-nav a {
      font-size: 0.75rem;
      font-weight: 500;
      color: var(--on-surface-variant);
      transition: color 180ms ease;
    }
    .footer-nav a:hover { color: var(--on-surface); }
    .footer-nav a.active { color: var(--primary); font-weight: 600; }
    @media (max-width: 820px) {
      .nav-center, .nav-right { display: none; }
      .mobile-menu { display: block; }
    }
"""

_HOME_CSS = """
    /* Hero */
    .hero { padding: 4.5rem 1.5rem 5.5rem; overflow: hidden; }
    .hero-copy { max-width: 760px; margin: 0 auto; text-align: center; }
    .eyebrow {
      font-size: 0.75rem;
      font-weight: 600;
      letter-spacing: 0.1em;
      text-transform: uppercase;
      color: var(--primary);
      margin-bottom: 1rem;
    }
    .hero h1 {
      font-size: clamp(2rem, 4.5vw, 3rem);
      font-weight: 600;
      line-height: 1.16;
      letter-spacing: -0.025em;
      color: var(--on-surface);
      margin-bottom: 1.25rem;
    }
    .hero-sub {
      font-size: 1.0625rem;
      line-height: 1.65;
      color: var(--on-surface-variant);
      max-width: 640px;
      margin: 0 auto 2rem;
    }
    .hero-actions {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: center;
      gap: 1rem;
      margin-bottom: 1.25rem;
    }
    .hero-note {
      font-size: 0.8125rem;
      color: var(--on-surface-variant);
    }
    /* Hero Product Composition */
    .composition {
      position: relative;
      max-width: 1040px;
      margin: 3.5rem auto 0;
    }
    .composition-glow {
      position: absolute;
      inset: -1.5rem;
      background: linear-gradient(135deg, rgba(217, 226, 255, 0.55), rgba(243, 243, 249, 0.5),
        rgba(229, 222, 255, 0.55));
      border-radius: var(--radius-xl);
      filter: blur(28px);
      z-index: 0;
    }
    .comp-grid {
      position: relative;
      z-index: 1;
      display: grid;
      grid-template-columns: 5fr 2fr 5fr;
      gap: 1.5rem;
      align-items: center;
    }
    .card {
      background: var(--surface-lowest);
      border: 1px solid rgba(194, 198, 215, 0.45);
      border-radius: var(--radius-lg);
      box-shadow: var(--shadow-ambient);
    }
    .inbox-card { padding: 1.5rem; }
    .inbox-head {
      display: flex;
      align-items: center;
      justify-content: space-between;
      padding-bottom: 1rem;
      margin-bottom: 1rem;
      border-bottom: 1px solid rgba(194, 198, 215, 0.35);
    }
    .inbox-id { display: flex; align-items: center; gap: 0.65rem; }
    .icon-box {
      width: 32px;
      height: 32px;
      border-radius: var(--radius-md);
      display: inline-flex;
      align-items: center;
      justify-content: center;
      flex-shrink: 0;
    }
    .icon-box-red { background: rgba(255, 218, 214, 0.65); color: var(--error); }
    .icon-box-blue { background: var(--primary); color: var(--on-primary); }
    .icon-box-sec { background: var(--secondary-fixed); color: var(--secondary); }
    .icon-box-pri-soft { background: rgba(217, 226, 255, 0.65); color: var(--primary); }
    .pill {
      display: inline-flex;
      align-items: center;
      padding: 0.25rem 0.625rem;
      border-radius: var(--radius-md);
      font-size: 0.6875rem;
      font-weight: 500;
    }
    .pill-pri { background: rgba(217, 226, 255, 0.75); color: var(--primary); }
    .pill-sec { background: var(--secondary-fixed); color: var(--secondary); }
    .meta-title { font-size: 0.75rem; font-weight: 600; color: var(--on-surface); }
    .meta-sub { font-size: 0.6875rem; color: var(--on-surface-variant); }
    .email-row {
      display: flex;
      align-items: baseline;
      justify-content: space-between;
      gap: 0.5rem;
      margin-bottom: 0.35rem;
    }
    .email-subj { font-size: 0.95rem; font-weight: 600; color: var(--on-surface); }
    .email-from { font-size: 0.75rem; font-weight: 500; color: var(--on-surface-variant);
      margin-bottom: 0.75rem; }
    .email-snippet {
      background: var(--surface-low);
      border-radius: var(--radius-md);
      padding: 0.875rem;
      font-size: 0.8125rem;
      color: var(--on-surface-variant);
    }
    .email-snippet p + p { margin-top: 0.45rem; opacity: 0.75; }
    /* Connector */
    .sync-col {
      display: flex;
      flex-direction: column;
      align-items: center;
      gap: 0.75rem;
    }
    .sync-badge {
      display: inline-flex;
      align-items: center;
      gap: 0.4rem;
      padding: 0.35rem 0.7rem;
      border-radius: var(--radius-md);
      background: rgba(255, 255, 255, 0.82);
      border: 1px solid rgba(194, 198, 215, 0.45);
      box-shadow: var(--shadow-ambient);
      font-size: 0.6875rem;
      font-weight: 500;
      white-space: nowrap;
    }
    .pulse-dot {
      width: 8px;
      height: 8px;
      border-radius: 999px;
      background: var(--primary);
    }
    .sync-line { width: 100%; height: 1px; background: rgba(194, 198, 215, 0.6); }
    .spark-badge {
      width: 40px;
      height: 40px;
      border-radius: var(--radius-lg);
      background: var(--secondary-fixed);
      color: var(--secondary);
      display: flex;
      align-items: center;
      justify-content: center;
      box-shadow: var(--shadow-ambient);
      border: 1px solid rgba(194, 198, 215, 0.35);
    }
    /* Right Telegram Stack */
    .tg-stack { display: flex; flex-direction: column; gap: 1rem; }
    .tg-card { padding: 1.25rem; }
    .tg-card-head {
      display: flex;
      align-items: center;
      justify-content: space-between;
      margin-bottom: 0.75rem;
    }
    .tg-card-id { display: flex; align-items: center; gap: 0.5rem; font-size: 0.875rem;
      font-weight: 600; }
    .tg-summary-text { font-size: 0.8125rem; color: var(--on-surface); margin-bottom: 0.75rem; }
    .tg-action-line {
      display: flex;
      align-items: center;
      gap: 0.4rem;
      font-size: 0.75rem;
      color: var(--on-surface-variant);
    }
    .tg-action-line .material-symbols-outlined { color: var(--primary); }
    .draft-offset { margin-left: 1.5rem; }
    .draft-quote {
      background: var(--surface-low);
      padding: 0.75rem;
      border-radius: var(--radius-md);
      font-size: 0.8125rem;
      color: var(--on-surface-variant);
      margin-bottom: 0.75rem;
      min-width: 0;
    }
    .chip-row { display: flex; flex-wrap: wrap; align-items: center; gap: 0.5rem; }
    .chip-pri {
      padding: 0.375rem 0.875rem;
      border-radius: var(--radius-md);
      background: var(--primary);
      color: var(--on-primary);
      font-size: 0.75rem;
      font-weight: 500;
    }
    .chip-sec {
      padding: 0.375rem 0.875rem;
      border-radius: var(--radius-md);
      background: var(--surface-low);
      color: var(--on-surface-variant);
      font-size: 0.75rem;
      font-weight: 500;
    }
    /* Trust Strip */
    .trust-strip {
      background: var(--surface-lowest);
      border-top: 1px solid rgba(194, 198, 215, 0.45);
      border-bottom: 1px solid rgba(194, 198, 215, 0.45);
      padding: 2.5rem 1.5rem;
    }
    .trust-grid {
      max-width: 1280px;
      margin: 0 auto;
      display: grid;
      grid-template-columns: repeat(4, 1fr);
      gap: 1.75rem;
    }
    .trust-item { display: flex; align-items: center; gap: 0.875rem; }
    .trust-icon {
      width: 40px;
      height: 40px;
      border-radius: var(--radius-md);
      background: var(--surface-low);
      color: var(--primary);
      display: flex;
      align-items: center;
      justify-content: center;
      flex-shrink: 0;
    }
    .trust-item p { font-size: 0.8125rem; font-weight: 500; color: var(--on-surface); }
    /* Sections */
    .section { padding: 5.5rem 1.5rem; }
    .section-alt {
      background: var(--surface-lowest);
      border-top: 1px solid rgba(194, 198, 215, 0.45);
      border-bottom: 1px solid rgba(194, 198, 215, 0.45);
    }
    .section-tint { background: rgba(217, 226, 255, 0.25); }
    .section-head { max-width: 680px; margin-bottom: 3.5rem; }
    .section-head.center { text-align: center; margin-left: auto; margin-right: auto; }
    .section-head h2 {
      font-size: clamp(1.75rem, 3.2vw, 2.25rem);
      font-weight: 600;
      line-height: 1.22;
      letter-spacing: -0.02em;
      color: var(--on-surface);
    }
    .section-head p.lead {
      margin-top: 0.75rem;
      font-size: 0.9375rem;
      color: var(--on-surface-variant);
    }
    /* Features Bento */
    .features-grid {
      display: grid;
      grid-template-columns: repeat(2, 1fr);
      gap: 2rem;
    }
    .feature-card {
      padding: 2rem;
      display: flex;
      flex-direction: column;
      justify-content: space-between;
    }
    .feature-icon {
      width: 44px;
      height: 44px;
      border-radius: var(--radius-md);
      display: flex;
      align-items: center;
      justify-content: center;
      margin-bottom: 1.5rem;
    }
    .feature-card h3 {
      font-size: 1.25rem;
      font-weight: 600;
      letter-spacing: -0.01em;
      margin-bottom: 0.75rem;
    }
    .feature-card > div > p {
      font-size: 0.9375rem;
      color: var(--on-surface-variant);
      margin-bottom: 2rem;
    }
    .mini-ui {
      background: var(--surface-low);
      border: 1px solid rgba(194, 198, 215, 0.35);
      border-radius: var(--radius-md);
      padding: 1rem;
    }
    .tg-summary-preview {
      margin-top: 0.65rem;
      font-size: 0.8125rem;
      line-height: 1.5;
      color: var(--on-surface-variant);
    }
    .mini-row {
      display: flex;
      align-items: center;
      justify-content: space-between;
      padding: 0.5rem 0.75rem;
      border-radius: var(--radius-md);
    }
    .mini-row-card {
      background: var(--surface-lowest);
      border: 1px solid rgba(194, 198, 215, 0.35);
      margin-bottom: 0.45rem;
    }
    /* Workflow */
    .steps-grid {
      display: grid;
      grid-template-columns: repeat(3, 1fr);
      gap: 2rem;
    }
    .step-card {
      background: var(--surface-low);
      border: 1px solid rgba(194, 198, 215, 0.45);
      border-radius: var(--radius-lg);
      padding: 2rem;
    }
    .step-top {
      display: flex;
      align-items: center;
      justify-content: space-between;
      margin-bottom: 1.5rem;
    }
    .step-num { font-size: 0.875rem; font-weight: 600; color: var(--primary); }
    .step-icon {
      width: 40px;
      height: 40px;
      border-radius: var(--radius-md);
      background: var(--surface-lowest);
      border: 1px solid rgba(194, 198, 215, 0.35);
      display: flex;
      align-items: center;
      justify-content: center;
    }
    .step-card h3 { font-size: 1.25rem; font-weight: 600; margin-bottom: 0.5rem; }
    .step-card p { font-size: 0.9375rem; color: var(--on-surface-variant); }
    /* Security 4-col */
    .sec-grid {
      display: grid;
      grid-template-columns: repeat(4, 1fr);
      gap: 1.5rem;
    }
    .sec-card { padding: 1.5rem; }
    .sec-card .trust-icon {
      background: rgba(217, 226, 255, 0.65);
      margin-bottom: 1.25rem;
    }
    .sec-card h3 { font-size: 1rem; font-weight: 600; margin-bottom: 0.5rem; }
    .sec-card p { font-size: 0.8125rem; color: var(--on-surface-variant); }
    /* Live Preview */
    .preview-wrap { max-width: 896px; margin: 0 auto; }
    .tg-window { overflow: hidden; }
    .tg-win-head {
      padding: 1rem 1.5rem;
      background: var(--surface-low);
      border-bottom: 1px solid rgba(194, 198, 215, 0.45);
      display: flex;
      align-items: center;
      justify-content: space-between;
    }
    .tg-win-id { display: flex; align-items: center; gap: 0.75rem; }
    .tg-win-id img { width: 36px; height: 36px; border-radius: 8px; }
    .tg-win-body { padding: 1.5rem; background: var(--surface); }
    .tg-msg-card {
      max-width: 580px;
      background: var(--surface-lowest);
      border: 1px solid rgba(194, 198, 215, 0.45);
      border-radius: var(--radius-lg);
      padding: 1.25rem;
      box-shadow: var(--shadow-sm);
      display: flex;
      flex-direction: column;
      gap: 1rem;
    }
    .ai-box {
      padding: 0.875rem;
      border-radius: var(--radius-md);
      background: rgba(229, 222, 255, 0.42);
      border: 1px solid rgba(94, 80, 174, 0.16);
    }
    .ai-box-label {
      font-size: 0.6875rem;
      font-weight: 600;
      text-transform: uppercase;
      letter-spacing: 0.06em;
      color: var(--secondary);
      margin-bottom: 0.25rem;
    }
    .action-item {
      display: flex;
      align-items: center;
      gap: 0.5rem;
      font-size: 0.8125rem;
    }
    .action-item .material-symbols-outlined { color: var(--primary); font-size: 16px; }
    /* FAQ Accordion (<details>) */
    .faq-wrap { max-width: 768px; margin: 0 auto; }
    .faq-list { display: flex; flex-direction: column; gap: 0.75rem; }
    .faq-item {
      background: var(--surface-low);
      border: 1px solid rgba(194, 198, 215, 0.45);
      border-radius: var(--radius-lg);
      overflow: hidden;
    }
    .faq-item summary {
      list-style: none;
      cursor: pointer;
      padding: 1.25rem 1.5rem;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 1rem;
      font-size: 1rem;
      font-weight: 600;
      color: var(--on-surface);
    }
    .faq-item summary::-webkit-details-marker { display: none; }
    .faq-item summary .faq-chevron {
      color: var(--on-surface-variant);
      transition: transform 200ms ease;
      flex-shrink: 0;
    }
    .faq-item[open] summary .faq-chevron { transform: rotate(180deg); }
    .faq-body {
      padding: 0 1.5rem 1.25rem;
      font-size: 0.9375rem;
      color: var(--on-surface-variant);
    }
    @media (max-width: 960px) {
      .comp-grid { grid-template-columns: 1fr; }
      .sync-col { flex-direction: row; justify-content: center; padding: 0.25rem 0; }
      .sync-line { width: 48px; height: 1px; }
      .draft-offset { margin-left: 0; }
      .trust-grid, .sec-grid { grid-template-columns: repeat(2, 1fr); }
      .steps-grid { grid-template-columns: 1fr; }
    }
    @media (max-width: 640px) {
      .features-grid, .trust-grid, .sec-grid { grid-template-columns: 1fr; }
      .hero { padding: 3rem 1rem 3.5rem; }
      .section { padding: 3.5rem 1rem; }
      .container { padding: 0 1rem; }
      .nav-bar { padding: 0.65rem 1rem; }
      .sync-line { display: none; }
      .feature-card, .step-card, .inbox-card, .tg-card { padding: 1.25rem; }
      .tg-win-head { padding: 0.875rem 1rem; flex-wrap: wrap; gap: 0.5rem; }
      .tg-win-body { padding: 0.875rem; }
      .tg-msg-card { padding: 1rem; }
      .inbox-head, .email-row, .tg-card-head { flex-wrap: wrap; gap: 0.35rem; }
      .footer-inner { padding: 2.25rem 1.25rem; }
    }
"""

_LEGAL_CSS = """
    /* Legal Hero */
    .legal-hero {
      background: var(--surface-lowest);
      border-bottom: 1px solid rgba(194, 198, 215, 0.45);
      padding: 3.75rem 1.5rem 3.5rem;
    }
    .legal-hero-grid {
      max-width: 1280px;
      margin: 0 auto;
      display: grid;
      grid-template-columns: 7fr 5fr;
      gap: 2.5rem;
      align-items: center;
    }
    .legal-pill {
      display: inline-flex;
      align-items: center;
      gap: 0.5rem;
      padding: 0.3rem 0.75rem;
      border-radius: 999px;
      background: rgba(217, 226, 255, 0.65);
      border: 1px solid rgba(0, 85, 199, 0.15);
      color: var(--primary);
      font-size: 0.75rem;
      font-weight: 600;
      letter-spacing: 0.04em;
      margin-bottom: 1rem;
    }
    .legal-pill-dot {
      width: 6px;
      height: 6px;
      border-radius: 999px;
      background: var(--primary);
    }
    .legal-hero h1 {
      font-size: clamp(2rem, 4vw, 3rem);
      font-weight: 600;
      line-height: 1.16;
      letter-spacing: -0.025em;
      margin-bottom: 1rem;
    }
    .legal-hero p.sub {
      font-size: 1.0625rem;
      color: var(--on-surface-variant);
      max-width: 640px;
      margin-bottom: 1.25rem;
    }
    .meta-badges { display: flex; flex-wrap: wrap; align-items: center; gap: 1rem; }
    .meta-chip {
      display: inline-flex;
      align-items: center;
      gap: 0.45rem;
      font-size: 0.8125rem;
      color: var(--on-surface-variant);
      background: var(--surface-low);
      padding: 0.375rem 0.875rem;
      border-radius: var(--radius-md);
      border: 1px solid rgba(194, 198, 215, 0.45);
    }
    .meta-chip .material-symbols-outlined { color: var(--primary); font-size: 16px; }
    .meta-plain {
      display: inline-flex;
      align-items: center;
      gap: 0.45rem;
      font-size: 0.8125rem;
      color: var(--on-surface-variant);
    }
    .meta-plain .material-symbols-outlined { color: var(--primary); font-size: 16px; }
    .glass-summary {
      border-radius: var(--radius-lg);
      background: rgba(217, 226, 255, 0.35);
      border: 1px solid rgba(0, 85, 199, 0.16);
      padding: 1.5rem;
      box-shadow: var(--shadow-sm);
    }
    .glass-summary-top { display: flex; align-items: flex-start; gap: 1rem; }
    .glass-summary-icon {
      width: 48px;
      height: 48px;
      border-radius: var(--radius-lg);
      background: var(--surface-lowest);
      border: 1px solid rgba(194, 198, 215, 0.45);
      display: flex;
      align-items: center;
      justify-content: center;
      color: var(--primary);
      flex-shrink: 0;
    }
    .glass-summary h2 { font-size: 1rem; font-weight: 600; margin-bottom: 0.35rem; }
    .glass-summary p { font-size: 0.875rem; color: var(--on-surface-variant); }
    .glass-summary-foot {
      margin-top: 1.15rem;
      padding-top: 0.9rem;
      border-top: 1px solid rgba(0, 85, 199, 0.12);
      display: flex;
      align-items: center;
      justify-content: space-between;
      font-size: 0.75rem;
      color: var(--on-surface-variant);
    }
    .glass-summary-foot a { color: var(--primary); font-weight: 500; }
    .glass-summary-foot a:hover { text-decoration: underline; }
    /* Terms Hero Card */
    .terms-hero-wrap {
      max-width: 1280px;
      margin: 0 auto;
      padding: 3.5rem 1.5rem 2.5rem;
    }
    .terms-hero-card {
      background: var(--surface-lowest);
      border: 1px solid rgba(194, 198, 215, 0.45);
      border-radius: var(--radius-xl);
      padding: 3rem;
      box-shadow: var(--shadow-sm);
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 2.5rem;
    }
    .terms-illus {
      width: 176px;
      height: 176px;
      border-radius: var(--radius-xl);
      background: var(--surface-low);
      border: 1px solid rgba(194, 198, 215, 0.45);
      display: flex;
      align-items: center;
      justify-content: center;
      flex-shrink: 0;
    }
    /* Two-column doc body */
    .legal-main {
      max-width: 1280px;
      margin: 0 auto;
      padding: 3rem 1.5rem 5rem;
      width: 100%;
    }
    .legal-grid {
      display: grid;
      grid-template-columns: 3fr 9fr;
      gap: 3rem;
      align-items: start;
    }
    .toc-sticky { position: sticky; top: 6.25rem; }
    .toc-heading {
      font-size: 0.75rem;
      font-weight: 600;
      text-transform: uppercase;
      letter-spacing: 0.06em;
      color: var(--on-surface-variant);
      margin-bottom: 0.85rem;
      padding-left: 0.75rem;
    }
    .toc-nav {
      border-left: 1px solid rgba(194, 198, 215, 0.55);
      display: flex;
      flex-direction: column;
      gap: 0.2rem;
    }
    .toc-nav a {
      display: block;
      padding: 0.375rem 0 0.375rem 1rem;
      font-size: 0.8125rem;
      color: var(--on-surface-variant);
      border-left: 2px solid transparent;
      margin-left: -1px;
      transition: color 150ms ease, border-color 150ms ease;
    }
    .toc-nav a:hover { color: var(--primary); border-left-color: var(--primary); }
    .mobile-toc { display: none; margin-bottom: 1.5rem; }
    .mobile-toc summary {
      list-style: none;
      cursor: pointer;
      display: flex;
      align-items: center;
      justify-content: space-between;
      padding: 0.85rem 1rem;
      border-radius: var(--radius-lg);
      background: var(--surface-lowest);
      border: 1px solid rgba(194, 198, 215, 0.5);
      box-shadow: var(--shadow-sm);
      font-size: 0.9375rem;
      font-weight: 600;
    }
    .mobile-toc summary::-webkit-details-marker { display: none; }
    .mobile-toc-list {
      margin-top: 0.5rem;
      padding: 0.75rem;
      border-radius: var(--radius-lg);
      background: var(--surface-lowest);
      border: 1px solid rgba(194, 198, 215, 0.45);
      box-shadow: var(--shadow-sm);
      display: flex;
      flex-direction: column;
      gap: 0.2rem;
    }
    .mobile-toc-list a {
      padding: 0.4rem 0.75rem;
      border-radius: var(--radius-md);
      font-size: 0.8125rem;
      color: var(--on-surface-variant);
    }
    .mobile-toc-list a:hover { background: var(--surface-low); color: var(--primary); }
    /* Legal Article */
    .legal-article { max-width: 768px; }
    .legal-article-card {
      background: var(--surface-lowest);
      border: 1px solid rgba(194, 198, 215, 0.45);
      border-radius: var(--radius-xl);
      padding: 2.75rem;
      box-shadow: var(--shadow-sm);
    }
    .legal-section { scroll-margin-top: 6.5rem; }
    .legal-section + .legal-section {
      margin-top: 2.5rem;
      padding-top: 2.5rem;
      border-top: 1px solid rgba(194, 198, 215, 0.4);
    }
    .legal-section h2 {
      font-size: 1.5rem;
      font-weight: 600;
      letter-spacing: -0.015em;
      color: var(--on-surface);
      margin-bottom: 1rem;
    }
    .legal-section p {
      font-size: 1rem;
      line-height: 1.7;
      color: var(--on-surface-variant);
      margin-bottom: 1rem;
    }
    .legal-section p:last-child { margin-bottom: 0; }
    .legal-section ul {
      padding-left: 1.5rem;
      margin: 0.75rem 0 1rem;
      color: var(--on-surface-variant);
      font-size: 1rem;
      line-height: 1.7;
    }
    .legal-section li + li { margin-top: 0.5rem; }
    .legal-section a { color: var(--primary); font-weight: 500; }
    .legal-section a:hover { text-decoration: underline; }
    .legal-section code {
      background: var(--surface-low);
      border: 1px solid rgba(194, 198, 215, 0.45);
      padding: 0.1rem 0.35rem;
      border-radius: 5px;
      font-size: 0.875em;
      color: var(--on-surface);
    }
    .callout {
      margin-top: 1.25rem;
      border-radius: var(--radius-lg);
      background: rgba(217, 226, 255, 0.4);
      border: 1px solid rgba(0, 85, 199, 0.16);
      padding: 1.25rem 1.35rem;
      display: flex;
      align-items: flex-start;
      gap: 0.875rem;
    }
    .callout .material-symbols-outlined { color: var(--primary); margin-top: 0.15rem; flex-shrink:
      0; }
    .callout h3 { font-size: 1rem; font-weight: 600; color: var(--on-surface); margin-bottom:
      0.3rem; }
    .callout p { font-size: 0.9375rem; margin-bottom: 0; }
    .contact-box {
      margin-top: 1rem;
      border-radius: var(--radius-lg);
      background: var(--surface-low);
      border: 1px solid rgba(194, 198, 215, 0.45);
      padding: 1.35rem;
    }
    .contact-box strong { display: block; font-size: 1rem; margin-bottom: 0.35rem; }
    @media (max-width: 960px) {
      .legal-hero-grid, .legal-grid { grid-template-columns: 1fr; }
      .toc-sticky { display: none; }
      .mobile-toc { display: block; }
      .terms-hero-card { flex-direction: column; align-items: flex-start; padding: 2rem; }
      .terms-illus { display: none; }
      .legal-article-card { padding: 1.75rem; }
    }
    @media (max-width: 640px) {
      .legal-hero, .terms-hero-wrap, .legal-main { padding-left: 1rem; padding-right: 1rem; }
      .legal-article-card, .terms-hero-card { padding: 1.25rem; }
      .glass-summary { padding: 1.15rem; }
      .glass-summary-foot { flex-wrap: wrap; gap: 0.5rem; }
      .legal-section { overflow-wrap: anywhere; }
    }
"""


def _nav_header(tg_url: str, active: str = "home") -> str:
    prefix = "" if active == "home" else "/"
    priv_cls = "nav-link active" if active == "privacy" else "nav-link"
    terms_cls = "nav-link active" if active == "terms" else "nav-link"
    return (
        '  <div class="nav-wrap">\n'
        '    <header class="nav-bar">\n'
        '      <a class="brand" href="/">\n'
        '        <img src="/logo.svg" alt="Email Agent logo" width="32" height="32">\n'
        "        <span>Email Agent</span>\n"
        "      </a>\n"
        '      <nav class="nav-center" aria-label="Primary Navigation">\n'
        f'        <a class="nav-link" href="{prefix}#features">Features</a>\n'
        f'        <a class="nav-link" href="{prefix}#how-it-works">How It Works</a>\n'
        f'        <a class="nav-link" href="{prefix}#security">Security</a>\n'
        f'        <a class="nav-link" href="{prefix}#faq">FAQ</a>\n'
        "      </nav>\n"
        '      <div class="nav-right">\n'
        f'        <a class="{priv_cls}" href="/privacy">Privacy</a>\n'
        f'        <a class="{terms_cls}" href="/terms">Terms</a>\n'
        f'        <a class="btn-primary" href="{tg_url}" target="_blank" '
        'rel="noopener noreferrer">Open Telegram</a>\n'
        "      </div>\n"
        '      <details class="mobile-menu">\n'
        '        <summary aria-label="Toggle Menu">\n'
        '          <span class="material-symbols-outlined">menu</span>\n'
        "        </summary>\n"
        '        <nav class="mobile-drawer" aria-label="Mobile Navigation">\n'
        f'          <a href="{prefix}#features">Features</a>\n'
        f'          <a href="{prefix}#how-it-works">How It Works</a>\n'
        f'          <a href="{prefix}#security">Security</a>\n'
        f'          <a href="{prefix}#faq">FAQ</a>\n'
        '          <div class="divider"></div>\n'
        '          <a href="/privacy">Privacy Policy</a>\n'
        '          <a href="/terms">Terms of Service</a>\n'
        f'          <a class="btn-primary" href="{tg_url}" target="_blank" '
        'rel="noopener noreferrer">Open Telegram</a>\n'
        "        </nav>\n"
        "      </details>\n"
        "    </header>\n"
        "  </div>"
    )


def _footer(tg_url: str, support_email: str, active: str = "home") -> str:
    esc_email = html.escape(support_email)
    prefix = "" if active == "home" else "/"
    priv_cls = ' class="active"' if active == "privacy" else ""
    terms_cls = ' class="active"' if active == "terms" else ""
    return (
        "  <footer>\n"
        '    <div class="footer-inner">\n'
        '      <div class="footer-brand">\n'
        '        <a class="brand" href="/">\n'
        '          <img src="/logo.svg" alt="Email Agent logo" width="28" height="28">\n'
        "          <span>Email Agent</span>\n"
        "        </a>\n"
        '        <p class="footer-copy">\n'
        "          &copy; 2026 Email Agent. AI-powered personal email assistant connecting "
        "Gmail with Telegram.\n"
        "        </p>\n"
        "      </div>\n"
        '      <nav class="footer-nav" aria-label="Footer Navigation">\n'
        f'        <a href="{prefix}#features">Features</a>\n'
        f'        <a href="{prefix}#security">Security</a>\n'
        f'        <a href="/privacy"{priv_cls}>Privacy Policy</a>\n'
        f'        <a href="/terms"{terms_cls}>Terms of Service</a>\n'
        f'        <a href="{tg_url}" target="_blank" rel="noopener noreferrer">Telegram Bot</a>\n'
        f'        <a href="mailto:{esc_email}">{esc_email}</a>\n'
        "      </nav>\n"
        "    </div>\n"
        "  </footer>"
    )


def render_home_page(bot_username: str, support_email: str = "voxoraservice@gmail.com") -> str:
    """Render the public Email Agent landing page HTML."""
    clean_bot = bot_username.lstrip("@") or "EmailAgentBot"
    tg_url = f"https://t.me/{html.escape(clean_bot)}"
    esc_bot = html.escape(clean_bot)

    template = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
__VERIFICATION__
  <title>Email Agent — Your Personal AI Email Assistant</title>
  <meta name="description"
        content="Triage Gmail, get AI summaries, and approve reply drafts inside Telegram.">
__FONTS__
__FAVICON__
  <style>
__CSS__
  </style>
</head>
<body>
__HEADER__
  <main>
    <!-- Hero Section & Product Composition -->
    <section class="hero">
      <div class="container">
        <div class="hero-copy">
          <p class="eyebrow">YOUR PERSONAL AI EMAIL ASSISTANT</p>
          <h1>Your inbox. Handled intelligently.</h1>
          <p class="hero-sub">
            Email Agent brings the power of AI to your inbox, helping you understand,
            organize, and respond to emails &mdash; right from Telegram.
          </p>
          <div class="hero-actions">
            <a class="btn-primary btn-primary-lg" href="__TG_URL__"
               target="_blank" rel="noopener noreferrer">
              <span>Open @__BOT__ on Telegram</span>
              <span class="material-symbols-outlined icon-md">arrow_forward</span>
            </a>
            <a class="btn-secondary-lg" href="#features">Explore Features</a>
          </div>
          <p class="hero-note">Your Gmail. Your control. Your decisions.</p>
        </div>

        <div class="composition">
          <div class="composition-glow" aria-hidden="true"></div>
          <div class="comp-grid">
            <!-- Left: Gmail Preview Card -->
            <div class="card inbox-card">
              <div class="inbox-head">
                <div class="inbox-id">
                  <div class="icon-box icon-box-red">
                    <span class="material-symbols-outlined icon-md">mail</span>
                  </div>
                  <div>
                    <p class="meta-title">Gmail Inbox</p>
                    <p class="meta-sub">Synced 2m ago</p>
                  </div>
                </div>
                <span class="pill pill-pri">Priority</span>
              </div>
              <div class="email-row">
                <p class="email-subj">Q3 Product Roadmap &amp; Launch</p>
                <span class="meta-sub">10:42 AM</span>
              </div>
              <p class="email-from">From: Elena Rostova &lt;elena@acme.co&gt;</p>
              <div class="email-snippet">
                <p>
                  Hi team, following up on yesterday's sync. We need sign-off on the
                  API freeze date by Thursday afternoon...
                </p>
                <p>+ 6 earlier messages in this thread</p>
              </div>
            </div>

            <!-- Center: Encrypted Sync Indicator -->
            <div class="sync-col" aria-hidden="true">
              <div class="sync-badge">
                <span class="pulse-dot"></span>
                <span>Encrypted Sync</span>
              </div>
              <div class="sync-line"></div>
              <div class="spark-badge">
                <span class="material-symbols-outlined">auto_awesome</span>
              </div>
              <div class="sync-line"></div>
            </div>

            <!-- Right: Telegram AI Summary & Reply Draft -->
            <div class="tg-stack">
              <div class="card tg-card">
                <div class="tg-card-head">
                  <div class="tg-card-id">
                    <div class="icon-box icon-box-blue" style="width:28px;height:28px;">
                      <span class="material-symbols-outlined icon-sm">send</span>
                    </div>
                    <span>@__BOT__</span>
                  </div>
                  <span class="pill pill-sec">AI Summary</span>
                </div>
                <p class="tg-summary-text">
                  <strong>Elena Rostova</strong> is requesting sign-off on the
                  <strong>Q3 API freeze date</strong> by Thursday at 5:00 PM.
                </p>
                <div class="tg-action-line">
                  <span class="material-symbols-outlined icon-sm">check_circle</span>
                  <span>Action needed: Confirm Thursday deadline</span>
                </div>
              </div>

              <div class="card tg-card draft-offset">
                <div class="tg-card-head">
                  <span class="tg-action-line" style="color:var(--secondary);font-weight:600;">
                    <span class="material-symbols-outlined icon-sm"
                      style="color:var(--secondary);">edit_note</span>
                    Suggested Reply Draft
                  </span>
                  <span class="meta-sub">Awaiting approval</span>
                </div>
                <p class="draft-quote">
                  &ldquo;Hi Elena, Thursday at 5 PM works for our team. I'll review the
                  final spec today and confirm.&rdquo;
                </p>
                <div class="chip-row">
                  <span class="chip-pri">Approve &amp; Send</span>
                  <span class="chip-sec">Edit</span>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>

    <!-- Trust Strip -->
    <section class="trust-strip" aria-label="Trust and Security Highlights">
      <div class="trust-grid">
        <div class="trust-item">
          <div class="trust-icon">
            <span class="material-symbols-outlined">verified_user</span>
          </div>
          <p>Google OAuth 2.0 authorization</p>
        </div>
        <div class="trust-item">
          <div class="trust-icon">
            <span class="material-symbols-outlined">lock</span>
          </div>
          <p>Encrypted credential storage</p>
        </div>
        <div class="trust-item">
          <div class="trust-icon">
            <span class="material-symbols-outlined">fact_check</span>
          </div>
          <p>Human approval before AI-generated replies are sent</p>
        </div>
        <div class="trust-item">
          <div class="trust-icon">
            <span class="material-symbols-outlined">manage_accounts</span>
          </div>
          <p>User-controlled Gmail access</p>
        </div>
      </div>
    </section>

    <!-- Capabilities / Features -->
    <section class="section" id="features">
      <div class="container">
        <div class="section-head">
          <p class="eyebrow">Capabilities</p>
          <h2>Less time managing email. More time for what matters.</h2>
        </div>

        <div class="features-grid">
          <div class="card feature-card">
            <div>
              <div class="feature-icon icon-box-sec">
                <span class="material-symbols-outlined icon-lg">summarize</span>
              </div>
              <h3>AI Email Summaries</h3>
              <p>Understand long email conversations without reading every message.</p>
            </div>
            <div class="mini-ui">
              <div style="display:flex;align-items:center;justify-content:space-between;
                          gap:0.5rem;flex-wrap:wrap;">
                <span class="pill pill-sec">Thread Digest</span>
                <span class="meta-sub">12 messages condensed</span>
              </div>
              <p class="tg-summary-preview">
                <strong style="color:var(--on-surface);">Decision:</strong>
                API freeze confirmed for Thursday at 5 PM; legal sign-off pending.
              </p>
            </div>
          </div>

          <div class="card feature-card">
            <div>
              <div class="feature-icon icon-box-pri-soft">
                <span class="material-symbols-outlined icon-lg">inbox</span>
              </div>
              <h3>Smart Inbox Organization</h3>
              <p>Identify important messages and make your inbox easier to manage.</p>
            </div>
            <div class="mini-ui">
              <div class="mini-row mini-row-card">
                <span class="meta-title">Urgent: Contract Review</span>
                <span class="pill pill-pri">High</span>
              </div>
              <div class="mini-row" style="opacity:0.65;">
                <span class="meta-sub">Weekly Newsletter</span>
                <span class="meta-sub">Low</span>
              </div>
            </div>
          </div>

          <div class="card feature-card">
            <div>
              <div class="feature-icon icon-box-sec">
                <span class="material-symbols-outlined icon-lg">edit_document</span>
              </div>
              <h3>AI Reply Drafts</h3>
              <p>Generate contextual reply suggestions while keeping you in control.</p>
            </div>
            <div class="mini-ui">
              <p style="font-size:0.8125rem;color:var(--on-surface-variant);margin-bottom:0.75rem;">
                &ldquo;Thanks for the update, David. Let's schedule...&rdquo;
              </p>
              <div class="chip-row">
                <span class="chip-pri">Approve &amp; Send</span>
                <span class="chip-sec" style="background:var(--surface-lowest);border:1px solid
                  rgba(194,198,215,0.45);">Refine</span>
              </div>
            </div>
          </div>

          <div class="card feature-card">
            <div>
              <div class="feature-icon icon-box-pri-soft">
                <span class="material-symbols-outlined icon-lg">forum</span>
              </div>
              <h3>Telegram Integration</h3>
              <p>Access your email assistant through a familiar Telegram conversation.</p>
            </div>
            <div class="mini-ui"
              style="display:flex;align-items:center;justify-content:space-between;">
              <div style="display:flex;align-items:center;gap:0.75rem;">
                <div class="icon-box icon-box-blue">
                  <span class="material-symbols-outlined icon-sm">send</span>
                </div>
                <div>
                  <p class="meta-title">Telegram Connected</p>
                  <p class="meta-sub">Real-time notifications</p>
                </div>
              </div>
              <span class="pulse-dot"></span>
            </div>
          </div>
        </div>
      </div>
    </section>

    <!-- How It Works -->
    <section class="section section-alt" id="how-it-works">
      <div class="container">
        <div class="section-head center">
          <p class="eyebrow">Workflow</p>
          <h2>Simple by design.</h2>
        </div>

        <div class="steps-grid">
          <div class="step-card">
            <div class="step-top">
              <span class="step-num">01</span>
              <div class="step-icon">
                <span class="material-symbols-outlined">send</span>
              </div>
            </div>
            <h3>Start @__BOT__</h3>
            <p>
              Open our Telegram bot and tap <strong>Connect Gmail</strong> to generate a
              secure, personal Google OAuth link.
            </p>
          </div>

          <div class="step-card">
            <div class="step-top">
              <span class="step-num">02</span>
              <div class="step-icon">
                <span class="material-symbols-outlined">mail</span>
              </div>
            </div>
            <h3>Authorize Gmail</h3>
            <p>
              Approve read, organize, and send permissions with Google OAuth 2.0 PKCE.
              Your Google password is never shared.
            </p>
          </div>

          <div class="step-card">
            <div class="step-top">
              <span class="step-num">03</span>
              <div class="step-icon">
                <span class="material-symbols-outlined">auto_awesome</span>
              </div>
            </div>
            <h3>Let AI Assist</h3>
            <p>
              Receive summaries, priority insights, and reply drafts in Telegram.
              Nothing is sent until you tap Approve.
            </p>
          </div>
        </div>
      </div>
    </section>

    <!-- Security -->
    <section class="section section-tint" id="security">
      <div class="container">
        <div class="section-head">
          <p class="eyebrow">Privacy &amp; Architecture</p>
          <h2>Your inbox deserves privacy.</h2>
        </div>

        <div class="sec-grid">
          <div class="card sec-card">
            <div class="trust-icon">
              <span class="material-symbols-outlined">key</span>
            </div>
            <h3>OAuth 2.0 PKCE authentication</h3>
            <p>Industry-standard authorization without ever sharing your Google password.</p>
          </div>

          <div class="card sec-card">
            <div class="trust-icon">
              <span class="material-symbols-outlined">enhanced_encryption</span>
            </div>
            <h3>AES-256-GCM encryption</h3>
            <p>Protected credentials and API keys are encrypted at rest using modern
              cryptography.</p>
          </div>

          <div class="card sec-card">
            <div class="trust-icon">
              <span class="material-symbols-outlined">approval</span>
            </div>
            <h3>Human approval required</h3>
            <p>AI-generated replies are never sent automatically without your explicit
              confirmation.</p>
          </div>

          <div class="card sec-card">
            <div class="trust-icon">
              <span class="material-symbols-outlined">link_off</span>
            </div>
            <h3>Revoke access anytime</h3>
            <p>Use <code>/disconnect</code> in Telegram or Google Account Permissions to revoke
              access.</p>
          </div>
        </div>
      </div>
    </section>

    <!-- Live Experience Preview -->
    <section class="section" id="preview">
      <div class="container">
        <div class="preview-wrap">
          <div class="section-head center">
            <p class="eyebrow">Live Experience</p>
            <h2>Your inbox, inside Telegram.</h2>
            <p class="lead">
              Review incoming messages, inspect AI summaries, and approve replies in seconds.
            </p>
          </div>

          <div class="card tg-window">
            <div class="tg-win-head">
              <div class="tg-win-id">
                <img src="/logo.svg" alt="Email Agent bot icon" width="36" height="36">
                <div>
                  <p class="meta-title" style="font-size:0.95rem;">Email Agent (@__BOT__)</p>
                  <p class="meta-sub" style="color:var(--primary);font-weight:500;">bot &bull;
                    online</p>
                </div>
              </div>
              <span class="meta-sub">Today</span>
            </div>

            <div class="tg-win-body">
              <div class="tg-msg-card">
                <div style="display:flex;align-items:center;justify-content:space-between;">
                  <span class="pill pill-pri">New Email</span>
                  <span class="meta-sub">11:15 AM</span>
                </div>
                <div>
                  <p class="email-subj">Partnership Proposal &mdash; Q4 Co-Marketing</p>
                  <p class="email-from" style="margin-bottom:0;">From: Marcus Vance
                    &lt;marcus@northstar.io&gt;</p>
                </div>
                <div class="ai-box">
                  <p class="ai-box-label">AI Summary</p>
                  <p style="font-size:0.8125rem;color:var(--on-surface);">
                    Marcus proposes a joint webinar next month and asks if your team can
                    share audience metrics by Friday.
                  </p>
                </div>
                <div style="display:flex;flex-direction:column;gap:0.35rem;">
                  <p class="meta-sub"
                    style="text-transform:uppercase;letter-spacing:0.05em;font-weight:600;">Action
                    Items</p>
                  <div class="action-item">
                    <span class="material-symbols-outlined">radio_button_unchecked</span>
                    <span>Confirm interest in joint webinar</span>
                  </div>
                  <div class="action-item">
                    <span class="material-symbols-outlined">radio_button_unchecked</span>
                    <span>Share audience reach numbers by Friday</span>
                  </div>
                </div>
                <div class="mini-ui">
                  <p class="meta-sub" style="margin-bottom:0.25rem;font-weight:500;">Suggested
                    Reply</p>
                  <p style="font-size:0.8125rem;color:var(--on-surface);">
                    &ldquo;Hi Marcus, thanks for reaching out. We'd love to explore the
                    webinar. I'll pull our metrics and send them over by Friday.&rdquo;
                  </p>
                </div>
                <div class="chip-row">
                  <a class="btn-primary" href="__TG_URL__" target="_blank" rel="noopener
                    noreferrer">
                    <span class="material-symbols-outlined icon-md">check</span>
                    <span>Try in @__BOT__</span>
                  </a>
                  <span class="chip-sec" style="padding:0.5rem 1rem;">Edit Draft</span>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>

    <!-- FAQ -->
    <section class="section section-alt" id="faq">
      <div class="container">
        <div class="faq-wrap">
          <div class="section-head center">
            <p class="eyebrow">FAQ</p>
            <h2>Frequently asked questions</h2>
          </div>

          <div class="faq-list">
            <details class="faq-item" open>
              <summary>
                <span>What is Email Agent?</span>
                <span class="material-symbols-outlined faq-chevron">expand_more</span>
              </summary>
              <div class="faq-body">
                Email Agent is an AI-powered personal email assistant that connects your Gmail
                account with Telegram, giving you concise summaries, priority insights, and
                reply drafts without leaving your chat.
              </div>
            </details>

            <details class="faq-item">
              <summary>
                <span>Does it work with Gmail?</span>
                <span class="material-symbols-outlined faq-chevron">expand_more</span>
              </summary>
              <div class="faq-body">
                Yes. Email Agent integrates directly with Gmail using official Google OAuth 2.0
                authorization and adheres to Google's API Services User Data Policy (Limited Use).
              </div>
            </details>

            <details class="faq-item">
              <summary>
                <span>How does Telegram integration work?</span>
                <span class="material-symbols-outlined faq-chevron">expand_more</span>
              </summary>
              <div class="faq-body">
                Start <strong>@__BOT__</strong> in Telegram and tap <strong>Connect Gmail</strong>.
                Once authorized, you receive structured summaries of important emails and can
                review, edit, archive, or approve suggested replies directly in Telegram.
              </div>
            </details>

            <details class="faq-item">
              <summary>
                <span>Can AI send emails without my approval?</span>
                <span class="material-symbols-outlined faq-chevron">expand_more</span>
              </summary>
              <div class="faq-body">
                No. Email Agent never sends an AI-generated reply automatically. Every reply
                draft requires your explicit approval in Telegram before it is dispatched via Gmail.
              </div>
            </details>

            <details class="faq-item">
              <summary>
                <span>How is my information protected?</span>
                <span class="material-symbols-outlined faq-chevron">expand_more</span>
              </summary>
              <div class="faq-body">
                We use OAuth 2.0 PKCE authentication and AES-256-GCM encryption for stored OAuth
                tokens and user API keys. We never sell your data or use your emails to train
                third-party AI models.
              </div>
            </details>

            <details class="faq-item">
              <summary>
                <span>Can I revoke Gmail access anytime?</span>
                <span class="material-symbols-outlined faq-chevron">expand_more</span>
              </summary>
              <div class="faq-body">
                Yes. You can run <code>/disconnect</code> in Telegram or revoke access directly
                from your Google Account security permissions at any time.
              </div>
            </details>
          </div>
        </div>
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
        .replace("__CSS__", _BASE_CSS + _HOME_CSS)
        .replace("__HEADER__", _nav_header(tg_url, active="home"))
        .replace("__FOOTER__", _footer(tg_url, support_email, active="home"))
        .replace("__TG_URL__", tg_url)
        .replace("__BOT__", esc_bot)
    )


def render_privacy_page(bot_username: str, support_email: str = "voxoraservice@gmail.com") -> str:
    """Render the Privacy Policy HTML page."""
    clean_bot = bot_username.lstrip("@") or "EmailAgentBot"
    tg_url = f"https://t.me/{html.escape(clean_bot)}"
    esc_bot = html.escape(clean_bot)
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
  <section class="legal-hero">
    <div class="legal-hero-grid">
      <div>
        <div class="legal-pill">
          <span class="legal-pill-dot"></span>
          <span>LEGAL &amp; PRIVACY</span>
        </div>
        <h1>Your privacy matters.</h1>
        <p class="sub">
          Understand how Email Agent accesses, processes, and protects your information
          while helping you manage your Gmail through Telegram (<strong>@__BOT__</strong>).
        </p>
        <div class="meta-badges">
          <div class="meta-chip">
            <span class="material-symbols-outlined">calendar_today</span>
            <span>Last updated: December 2026</span>
          </div>
          <div class="meta-plain">
            <span class="material-symbols-outlined">verified_user</span>
            <span>OAuth 2.0 PKCE &amp; AES-256-GCM</span>
          </div>
        </div>
      </div>

      <div class="glass-summary">
        <div class="glass-summary-top">
          <div class="glass-summary-icon">
            <span class="material-symbols-outlined icon-xl">shield_lock</span>
          </div>
          <div>
            <h2>Commitment to User Control</h2>
            <p>
              Email Agent only accesses the Gmail data you explicitly authorize. We never
              sell your personal information, never use your emails to train AI models,
              and let you revoke access or delete your data at any time.
            </p>
          </div>
        </div>
        <div class="glass-summary-foot">
          <span style="display:inline-flex;align-items:center;gap:0.35rem;">
            <span class="material-symbols-outlined icon-sm"
              style="color:var(--primary);">check_circle</span>
            Google API Limited Use
          </span>
          <a href="#your-privacy-controls">Manage Controls &rarr;</a>
        </div>
      </div>
    </div>
  </section>

  <main class="legal-main">
    <div class="legal-grid">
      <aside>
        <details class="mobile-toc">
          <summary>
            <span style="display:inline-flex;align-items:center;gap:0.5rem;">
              <span class="material-symbols-outlined" style="color:var(--primary);">toc</span>
              <span>Table of Contents</span>
            </span>
            <span class="material-symbols-outlined">expand_more</span>
          </summary>
          <nav class="mobile-toc-list" aria-label="Mobile Table of Contents">
            <a href="#introduction">1. Introduction</a>
            <a href="#information-we-collect">2. Information We Collect</a>
            <a href="#gmail-account-and-permissions">3. Gmail Account and Permissions</a>
            <a href="#how-we-use-your-information">4. How We Use Your Information</a>
            <a href="#ai-processing-and-third-party-services">5. AI Processing and Third-Party
              Services</a>
            <a href="#data-storage-and-encryption">6. Data Storage and Encryption</a>
            <a href="#data-retention">7. Data Retention</a>
            <a href="#information-sharing">8. Information Sharing</a>
            <a href="#google-api-services-user-data-policy">9. Google API Services User Data
              Policy</a>
            <a href="#your-privacy-controls">10. Your Privacy Controls</a>
            <a href="#account-and-data-deletion">11. Account and Data Deletion</a>
            <a href="#security-measures">12. Security Measures</a>
            <a href="#childrens-privacy">13. Children's Privacy</a>
            <a href="#changes-to-this-policy">14. Changes to This Policy</a>
            <a href="#contact-information">15. Contact Information</a>
          </nav>
        </details>

        <div class="toc-sticky">
          <p class="toc-heading">On this page</p>
          <nav class="toc-nav" aria-label="Table of Contents">
            <a href="#introduction">1. Introduction</a>
            <a href="#information-we-collect">2. Information We Collect</a>
            <a href="#gmail-account-and-permissions">3. Gmail Account and Permissions</a>
            <a href="#how-we-use-your-information">4. How We Use Your Information</a>
            <a href="#ai-processing-and-third-party-services">5. AI Processing and Third-Party
              Services</a>
            <a href="#data-storage-and-encryption">6. Data Storage and Encryption</a>
            <a href="#data-retention">7. Data Retention</a>
            <a href="#information-sharing">8. Information Sharing</a>
            <a href="#google-api-services-user-data-policy">9. Google API Services User Data
              Policy</a>
            <a href="#your-privacy-controls">10. Your Privacy Controls</a>
            <a href="#account-and-data-deletion">11. Account and Data Deletion</a>
            <a href="#security-measures">12. Security Measures</a>
            <a href="#childrens-privacy">13. Children's Privacy</a>
            <a href="#changes-to-this-policy">14. Changes to This Policy</a>
            <a href="#contact-information">15. Contact Information</a>
          </nav>
        </div>
      </aside>

      <article class="legal-article">
        <section class="legal-section" id="introduction">
          <h2>1. Introduction</h2>
          <p>
            Email Agent ("we," "our," or "us") provides an AI-powered personal email assistant
            that connects your Gmail account with Telegram (<code>@__BOT__</code>), enabling you
            to receive intelligent email summaries, triage urgent messages, and send replies
            directly from Telegram.
          </p>
          <p>
            This Privacy Policy explains how we collect, use, store, and protect your information
            when you use Email Agent's web service, Telegram bot, and related APIs (collectively,
            the "Service"). By connecting your account or using the Service, you agree to the
            practices described in this policy.
          </p>
        </section>

        <section class="legal-section" id="information-we-collect">
          <h2>2. Information We Collect</h2>
          <p>We collect only the information necessary to operate Email Agent reliably and
            securely:</p>
          <ul>
            <li>
              <strong>Google Account Profile:</strong> Your Google account email address, display
              name, and Google account identifier via OpenID Connect (<code>openid</code>,
              <code>userinfo.email</code>, <code>userinfo.profile</code>).
            </li>
            <li>
              <strong>Authentication Credentials:</strong> OAuth 2.0 access and refresh tokens
              issued by Google when you authorize Email Agent. We never see or store your Google
              password.
            </li>
            <li>
              <strong>Email Metadata &amp; Content:</strong> Subject lines, sender/recipient
              addresses, timestamps, thread IDs, and message bodies required to generate summaries,
              notifications, and draft replies.
            </li>
            <li>
              <strong>Telegram Account &amp; User Keys:</strong> Your Telegram chat ID to deliver
              summaries and notifications, plus your personal Groq API key (BYOK) if configured
              via <code>/setkey</code>.
            </li>
            <li>
              <strong>Operational &amp; Diagnostic Logs:</strong> Basic technical logs (such as API
              status codes, sync timestamps, and delivery status) used to maintain service
              reliability without logging sensitive email bodies.
            </li>
          </ul>
        </section>

        <section class="legal-section" id="gmail-account-and-permissions">
          <h2>3. Gmail Account and Permissions</h2>
          <p>
            When you connect your Gmail account, Email Agent requests Google OAuth scopes
            (<code>gmail.modify</code> and <code>gmail.send</code>) to read incoming messages,
            archive or label threads when you instruct it, and send replies or user-scheduled
            messages only when you explicitly confirm them.
          </p>
          <div class="callout">
            <span class="material-symbols-outlined icon-lg">mail_lock</span>
            <div>
              <h3>Gmail Access</h3>
              <p>
                Gmail permissions are used solely to provide the email-related features you
                authorize&mdash;such as summarizing incoming threads, notifying you of important
                messages in Telegram, and sending replies you approve. Email Agent never accesses
                your Gmail data for advertising or unrelated profiling.
              </p>
            </div>
          </div>
        </section>

        <section class="legal-section" id="how-we-use-your-information">
          <h2>4. How We Use Your Information</h2>
          <p>We use the information we collect strictly to deliver your personal assistant
            experience:</p>
          <ul>
            <li>Delivering real-time email notifications and daily AI digests to your connected
              Telegram account.</li>
            <li>Generating concise summaries, priority triage, and context-aware reply drafts.</li>
            <li>Sending emails through your Gmail account only after your explicit approval or
              scheduled send command.</li>
            <li>Maintaining, securing, and troubleshooting the connection between Gmail and
              Telegram.</li>
          </ul>
        </section>

        <section class="legal-section" id="ai-processing-and-third-party-services">
          <h2>5. AI Processing and Third-Party Services</h2>
          <p>
            To generate summaries and reply drafts, Email Agent sends sender information, subject,
            timestamp, and redacted email body content to <strong>Groq</strong> as our AI inference
            provider over encrypted TLS connections (using your configured API key or service key).
          </p>
          <div class="callout">
            <span class="material-symbols-outlined icon-lg">auto_awesome</span>
            <div>
              <h3>AI Processing</h3>
              <p>
                Relevant email content is processed ephemerally by Groq solely to generate
                summaries and reply suggestions for you. We do not permit third-party AI
                providers to retain your email content for model training.
              </p>
            </div>
          </div>
          <p style="margin-top:1rem;">
            Messages delivered to you through Telegram are subject to
            <a href="https://telegram.org/privacy" target="_blank" rel="noopener
              noreferrer">Telegram's Privacy Policy</a>
            once transmitted to the Telegram platform.
          </p>
        </section>

        <section class="legal-section" id="data-storage-and-encryption">
          <h2>6. Data Storage and Encryption</h2>
          <p>
            Protecting your credentials and communications is foundational to Email Agent's
            architecture. All data in transit between your browser, our servers, Google APIs,
            Groq, and Telegram is encrypted using TLS.
          </p>
          <div class="callout">
            <span class="material-symbols-outlined icon-lg">enhanced_encryption</span>
            <div>
              <h3>Data Protection</h3>
              <p>
                Email Agent authenticates with Google using <strong>OAuth 2.0 with PKCE</strong>.
                Your Google OAuth refresh tokens and user API keys are encrypted at rest using
                <strong>AES-256-GCM</strong> before being stored in our database. Short-lived
                access tokens are cached temporarily in encrypted form and automatically expire.
              </p>
            </div>
          </div>
        </section>

        <section class="legal-section" id="data-retention">
          <h2>7. Data Retention</h2>
          <p>
            We retain your data only for as long as necessary to provide the Service or as
            required by law, minimizing persistent storage of raw email bodies wherever possible.
          </p>
          <div class="callout">
            <span class="material-symbols-outlined icon-lg">schedule</span>
            <div>
              <h3>Data Retention</h3>
              <p>
                Email bodies are processed transiently to generate summaries and reply drafts.
                Minimal metadata (such as message IDs and sync state) is retained only while your
                account is active to prevent duplicate notifications, and is deleted when you
                disconnect or delete your account.
              </p>
            </div>
          </div>
        </section>

        <section class="legal-section" id="information-sharing">
          <h2>8. Information Sharing</h2>
          <p>
            We do <strong>not</strong> sell, rent, or trade your personal information or email data
            to third parties. We only share information in these limited circumstances:
          </p>
          <ul>
            <li><strong>Service Providers:</strong> Trusted infrastructure, hosting, database, and
              AI inference partners (such as Groq) acting strictly on our behalf.</li>
            <li><strong>Legal Compliance:</strong> If required by applicable law, regulation,
              legal process, or enforceable governmental request.</li>
            <li><strong>With Your Consent:</strong> When you explicitly direct us to send a
              message or deliver summaries to Telegram.</li>
          </ul>
        </section>

        <section class="legal-section" id="google-api-services-user-data-policy">
          <h2>9. Google API Services User Data Policy</h2>
          <p>
            Email Agent's use and transfer to any other app of information received from Google
            APIs will adhere to the
            <a href="https://developers.google.com/terms/api-services-user-data-policy"
               target="_blank" rel="noopener noreferrer">Google API Services User Data Policy</a>,
            including the Limited Use requirements.
          </p>
          <p>
            Specifically, we do not use Gmail data for serving advertisements, we do not allow
            humans to read your email data unless we have your affirmative consent for specific
            support purposes, and we do not transfer Gmail data to third parties except as
            necessary to provide or improve user-facing features.
          </p>
        </section>

        <section class="legal-section" id="your-privacy-controls">
          <h2>10. Your Privacy Controls</h2>
          <p>You remain in full control of your connection between Gmail and Telegram at all
            times.</p>
          <div class="callout">
            <span class="material-symbols-outlined icon-lg">tune</span>
            <div>
              <h3>User Control</h3>
              <p>
                You can revoke Email Agent's access to your Gmail account at any time from your
                <a href="https://myaccount.google.com/permissions" target="_blank" rel="noopener
                  noreferrer">Google Account Permissions</a>
                page, or unlink your session directly in Telegram using <code>/disconnect</code>.
              </p>
            </div>
          </div>
        </section>

        <section class="legal-section" id="account-and-data-deletion">
          <h2>11. Account and Data Deletion</h2>
          <p>You may request complete deletion of your Email Agent account and associated data at
            any time. Upon deletion:</p>
          <ul>
            <li>Your encrypted OAuth tokens and API keys are permanently purged from our
              database.</li>
            <li>Your Telegram link, sync metadata, and preferences are deleted.</li>
            <li>Email Agent immediately ceases all access to your Gmail account.</li>
          </ul>
          <p>
            To delete your data immediately, run <code>/disconnect</code> in Telegram or contact
            us at <a href="mailto:__EMAIL__">__EMAIL__</a>.
          </p>
        </section>

        <section class="legal-section" id="security-measures">
          <h2>12. Security Measures</h2>
          <p>
            We implement technical and organizational safeguards designed to protect your
            information against unauthorized access, alteration, or loss, including AES-256-GCM
            encrypted token storage, OAuth 2.0 PKCE authentication, TLS encryption for all
            network traffic, and strict access controls on production systems.
          </p>
        </section>

        <section class="legal-section" id="childrens-privacy">
          <h2>13. Children's Privacy</h2>
          <p>
            Email Agent is not intended for use by individuals under the age of 13 (or the
            applicable age of digital consent in your jurisdiction). We do not knowingly collect
            personal information from children. If you believe a child has provided us with
            personal information, please contact us so we can delete it.
          </p>
        </section>

        <section class="legal-section" id="changes-to-this-policy">
          <h2>14. Changes to This Policy</h2>
          <p>
            We may update this Privacy Policy from time to time to reflect changes in our
            practices, technology, or legal requirements. When we make material changes, we will
            update the "Last updated" date at the top of this page.
          </p>
        </section>

        <section class="legal-section" id="contact-information">
          <h2>15. Contact Information</h2>
          <p>
            If you have any questions, concerns, or data deletion requests regarding this Privacy
            Policy or how Email Agent handles your data, please contact us:
          </p>
          <div class="contact-box">
            <strong>Email Agent Privacy Team</strong>
            <p>Email: <a href="mailto:__EMAIL__">__EMAIL__</a></p>
          </div>
        </section>
      </article>
    </div>
  </main>
__FOOTER__
</body>
</html>"""

    return (
        template.replace("__FONTS__", _FONT_LINK)
        .replace("__FAVICON__", FAVICON_HEAD)
        .replace("__CSS__", _BASE_CSS + _LEGAL_CSS)
        .replace("__HEADER__", _nav_header(tg_url, active="privacy"))
        .replace("__FOOTER__", _footer(tg_url, support_email, active="privacy"))
        .replace("__BOT__", esc_bot)
        .replace("__EMAIL__", esc_email)
    )


def render_terms_page(bot_username: str, support_email: str = "voxoraservice@gmail.com") -> str:
    """Render the Terms of Service HTML page."""
    clean_bot = bot_username.lstrip("@") or "EmailAgentBot"
    tg_url = f"https://t.me/{html.escape(clean_bot)}"
    esc_bot = html.escape(clean_bot)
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
  <section class="terms-hero-wrap">
    <div class="terms-hero-card">
      <div style="max-width:660px;">
        <div class="legal-pill">
          <span class="legal-pill-dot"></span>
          <span>LEGAL INFORMATION</span>
        </div>
        <h1 style="font-size:clamp(2rem,4vw,
          3rem);font-weight:600;line-height:1.16;letter-spacing:-0.025em;margin-bottom:1rem;">
          Terms of Service
        </h1>
        <p style="font-size:1.0625rem;color:var(--on-surface-variant);margin-bottom:1.5rem;">
          Please review the terms that apply when using Email Agent (<strong>@__BOT__</strong>)
          and its Gmail &amp; Telegram email management features.
        </p>
        <div class="meta-chip">
          <span class="material-symbols-outlined">calendar_today</span>
          <span>Last updated: December 2026</span>
        </div>
      </div>

      <div class="terms-illus" aria-hidden="true">
        <svg fill="none" height="96" viewBox="0 0 96 96" width="96"
          xmlns="http://www.w3.org/2000/svg">
          <rect fill="#FFFFFF" height="68" rx="8" stroke="#C2C6D7" stroke-width="1.5" width="52"
            x="22" y="14"/>
          <path d="M34 32H62" stroke="#0055C7" stroke-linecap="round" stroke-width="2"/>
          <path d="M34 44H56" stroke="#727786" stroke-linecap="round" stroke-width="1.5"/>
          <path d="M34 54H62" stroke="#727786" stroke-linecap="round" stroke-width="1.5"/>
          <path d="M34 64H48" stroke="#727786" stroke-linecap="round" stroke-width="1.5"/>
          <circle cx="64" cy="68" fill="#D9E2FF" r="12" stroke="#0055C7" stroke-width="1.5"/>
          <path d="M59.5 68L62.5 71L68.5 65" stroke="#0055C7" stroke-linecap="round"
            stroke-linejoin="round" stroke-width="1.75"/>
        </svg>
      </div>
    </div>
  </section>

  <main class="legal-main" style="padding-top:0.5rem;">
    <div class="legal-grid">
      <aside>
        <details class="mobile-toc">
          <summary>
            <span style="display:inline-flex;align-items:center;gap:0.5rem;">
              <span class="material-symbols-outlined"
                style="color:var(--primary);">format_list_numbered</span>
              <span>Table of Contents (19 Sections)</span>
            </span>
            <span class="material-symbols-outlined">expand_more</span>
          </summary>
          <nav class="mobile-toc-list" aria-label="Mobile Table of Contents">
            <a href="#section-1">1. Introduction and Acceptance</a>
            <a href="#section-2">2. Eligibility</a>
            <a href="#section-3">3. Description of the Service</a>
            <a href="#section-4">4. Google Account Authorization</a>
            <a href="#section-5">5. Gmail Permissions and Access</a>
            <a href="#section-6">6. AI-Generated Content</a>
            <a href="#section-7">7. Email Drafts and Sending</a>
            <a href="#section-8">8. User Responsibilities</a>
            <a href="#section-9">9. Third-Party Services</a>
            <a href="#section-10">10. Acceptable Use</a>
            <a href="#section-11">11. Privacy and Data Protection</a>
            <a href="#section-12">12. Service Availability</a>
            <a href="#section-13">13. Disclaimer of Warranties</a>
            <a href="#section-14">14. Limitation of Liability</a>
            <a href="#section-15">15. Suspension and Termination</a>
            <a href="#section-16">16. Account and Data Deletion</a>
            <a href="#section-17">17. Changes to These Terms</a>
            <a href="#section-18">18. Governing Law</a>
            <a href="#section-19">19. Contact Information</a>
          </nav>
        </details>

        <div class="toc-sticky">
          <p class="toc-heading">Contents</p>
          <nav class="toc-nav" aria-label="Table of Contents">
            <a href="#section-1">1. Introduction and Acceptance</a>
            <a href="#section-2">2. Eligibility</a>
            <a href="#section-3">3. Description of the Service</a>
            <a href="#section-4">4. Google Account Authorization</a>
            <a href="#section-5">5. Gmail Permissions and Access</a>
            <a href="#section-6">6. AI-Generated Content</a>
            <a href="#section-7">7. Email Drafts and Sending</a>
            <a href="#section-8">8. User Responsibilities</a>
            <a href="#section-9">9. Third-Party Services</a>
            <a href="#section-10">10. Acceptable Use</a>
            <a href="#section-11">11. Privacy and Data Protection</a>
            <a href="#section-12">12. Service Availability</a>
            <a href="#section-13">13. Disclaimer of Warranties</a>
            <a href="#section-14">14. Limitation of Liability</a>
            <a href="#section-15">15. Suspension and Termination</a>
            <a href="#section-16">16. Account and Data Deletion</a>
            <a href="#section-17">17. Changes to These Terms</a>
            <a href="#section-18">18. Governing Law</a>
            <a href="#section-19">19. Contact Information</a>
          </nav>
        </div>
      </aside>

      <article class="legal-article-card">
        <section class="legal-section" id="section-1">
          <h2>1. Introduction and Acceptance</h2>
          <p>
            Welcome to Email Agent. These Terms of Service ("Terms") govern your access to and
            use of the Email Agent service, including its web interface, Telegram bot
            (<code>@__BOT__</code>), and related email management features (collectively, the
            "Service").
          </p>
          <p>
            By accessing, authorizing, or using Email Agent, you agree to be bound by these
            Terms. If you do not agree to these Terms, you may not access or use the Service.
          </p>
        </section>

        <section class="legal-section" id="section-2">
          <h2>2. Eligibility</h2>
          <p>
            You must be at least the age of majority in your jurisdiction, or have valid legal
            capacity to enter into a binding agreement, to use Email Agent. By using the Service,
            you represent and warrant that you have the authority to connect the Google and
            Telegram accounts you link to Email Agent.
          </p>
        </section>

        <section class="legal-section" id="section-3">
          <h2>3. Description of the Service</h2>
          <p>
            Email Agent is an AI-powered personal email assistant designed to connect your Gmail
            account with Telegram. The Service helps you triage incoming messages, receive
            concise email summaries, generate reply drafts, schedule emails, and manage email
            workflows directly through Telegram.
          </p>
        </section>

        <section class="legal-section" id="section-4">
          <h2>4. Google Account Authorization</h2>
          <p>
            To use Email Agent with Gmail, you must authenticate and authorize access using
            Google's OAuth 2.0 flow. You remain solely responsible for maintaining the security
            of your Google account, Telegram account, and any personal Groq API key you provide.
          </p>
        </section>

        <section class="legal-section" id="section-5">
          <h2>5. Gmail Permissions and Access</h2>
          <p>
            When you connect your Gmail account, you grant Email Agent permission to access,
            read, organize, and send messages strictly as necessary to provide the Service's
            features. We do not sell your email data or use your Gmail content for advertising.
          </p>
        </section>

        <section class="legal-section" id="section-6">
          <h2>6. AI-Generated Content</h2>
          <p>
            Email Agent uses artificial intelligence models (via Groq) to summarize email
            threads, highlight action items, and draft suggested replies. Automated language
            models are probabilistic by nature.
          </p>
          <div class="callout">
            <span class="material-symbols-outlined icon-lg">auto_awesome</span>
            <div>
              <h3>Review AI-Generated Output</h3>
              <p>
                AI-generated summaries and reply suggestions may contain mistakes, omissions, or
                misinterpretations. Always review AI-generated content carefully before relying
                on it or sending any communication.
              </p>
            </div>
          </div>
        </section>

        <section class="legal-section" id="section-7">
          <h2>7. Email Drafts and Sending</h2>
          <p>
            Email Agent is designed to keep you in control of your outgoing communications.
          </p>
          <div class="callout">
            <span class="material-symbols-outlined icon-lg">send</span>
            <div>
              <h3>Draft Approval vs. Scheduled Sending</h3>
              <p>
                AI-generated reply drafts require your explicit review and approval
                (<strong>Approve &amp; Send</strong>) before they are dispatched. If you
                explicitly configure a scheduled email via <code>/schedule</code> or a one-click
                unsubscribe via <code>/unsubscribe</code>, those messages are sent according to
                the parameters you confirmed.
              </p>
            </div>
          </div>
        </section>

        <section class="legal-section" id="section-8">
          <h2>8. User Responsibilities</h2>
          <p>
            You are responsible for all activity that occurs under your connected accounts,
            including verifying recipients, checking message contents, and ensuring compliance
            with Google's Terms of Service, Telegram's Terms of Service, and Groq's usage policies.
          </p>
          <div class="callout">
            <span class="material-symbols-outlined icon-lg">verified_user</span>
            <div>
              <h3>Your Oversight Matters</h3>
              <p>
                Users are solely responsible for reviewing email content and authorizing actions
                taken through Email Agent, including sending, archiving, or replying to messages.
              </p>
            </div>
          </div>
        </section>

        <section class="legal-section" id="section-9">
          <h2>9. Third-Party Services</h2>
          <p>
            Email Agent operates by connecting with external platforms and infrastructure
            providers. Your use of those underlying platforms remains subject to their respective
            terms of service and privacy policies.
          </p>
          <div class="callout">
            <span class="material-symbols-outlined icon-lg">hub</span>
            <div>
              <h3>External Integrations</h3>
              <p>
                Email Agent integrates with Google (Gmail), Telegram, and Groq. We are not
                responsible for outages, API changes, or policies of these third-party services.
              </p>
            </div>
          </div>
        </section>

        <section class="legal-section" id="section-10">
          <h2>10. Acceptable Use</h2>
          <p>You agree not to misuse Email Agent. Specifically, you may not:</p>
          <ul>
            <li>Send spam, unsolicited bulk communications, or deceptive messages.</li>
            <li>Attempt to bypass security controls, rate limits, or authentication mechanisms.</li>
            <li>Interfere with or disrupt the integrity or performance of the Service.</li>
            <li>Use the Service in violation of applicable laws, regulations, or third-party
              rights.</li>
          </ul>
        </section>

        <section class="legal-section" id="section-11">
          <h2>11. Privacy and Data Protection</h2>
          <p>
            Our collection, use, and handling of your personal information and email data are
            described in our <a href="/privacy">Privacy Policy</a>. By using Email Agent, you
            acknowledge that you have read and understood how your data is processed.
          </p>
        </section>

        <section class="legal-section" id="section-12">
          <h2>12. Service Availability</h2>
          <p>
            We aim to keep Email Agent reliable and accessible, but we do not guarantee
            uninterrupted or error-free operation. External provider outages (Gmail, Telegram,
            or Groq) or scheduled maintenance may temporarily affect availability.
          </p>
        </section>

        <section class="legal-section" id="section-13">
          <h2>13. Disclaimer of Warranties</h2>
          <p>
            To the fullest extent permitted by applicable law, Email Agent is provided on an
            "as is" and "as available" basis without warranties of any kind, whether express,
            implied, or statutory, including implied warranties of merchantability, fitness for a
            particular purpose, or non-infringement.
          </p>
        </section>

        <section class="legal-section" id="section-14">
          <h2>14. Limitation of Liability</h2>
          <p>
            To the maximum extent permitted by applicable law, Email Agent and its operators
            shall not be liable for any indirect, incidental, special, consequential, or punitive
            damages, or any loss of data, profits, or business opportunities arising out of or
            related to your use of the Service.
          </p>
        </section>

        <section class="legal-section" id="section-15">
          <h2>15. Suspension and Termination</h2>
          <p>
            We reserve the right to suspend or terminate your access to Email Agent if we
            reasonably believe you have violated these Terms, engaged in abusive behavior, or
            if doing so is necessary to protect the security and integrity of the Service.
          </p>
        </section>

        <section class="legal-section" id="section-16">
          <h2>16. Account and Data Deletion</h2>
          <p>You can disconnect your accounts or delete your Email Agent data at any time.</p>
          <div class="callout">
            <span class="material-symbols-outlined icon-lg">manage_accounts</span>
            <div>
              <h3>Managing Permissions and Deletion</h3>
              <p>
                You may revoke Gmail permissions from your Google Account settings or run
                <code>/disconnect</code> in Telegram to unlink your account and remove your
                stored tokens and metadata.
              </p>
            </div>
          </div>
        </section>

        <section class="legal-section" id="section-17">
          <h2>17. Changes to These Terms</h2>
          <p>
            We may update these Terms from time to time to reflect changes in our Service,
            legal requirements, or operational practices. When we make updates, we will revise
            the "Last updated" date at the top of this page.
          </p>
        </section>

        <section class="legal-section" id="section-18">
          <h2>18. Governing Law</h2>
          <p>
            These Terms shall be governed by and construed in accordance with applicable laws,
            without regard to conflict of law principles, except where mandatory local consumer
            protection laws apply.
          </p>
        </section>

        <section class="legal-section" id="section-19">
          <h2>19. Contact Information</h2>
          <p>
            If you have any questions about these Terms of Service or need assistance with your
            account, please contact <a href="mailto:__EMAIL__">__EMAIL__</a>.
          </p>
        </section>
      </article>
    </div>
  </main>
__FOOTER__
</body>
</html>"""

    return (
        template.replace("__FONTS__", _FONT_LINK)
        .replace("__FAVICON__", FAVICON_HEAD)
        .replace("__CSS__", _BASE_CSS + _LEGAL_CSS)
        .replace("__HEADER__", _nav_header(tg_url, active="terms"))
        .replace("__FOOTER__", _footer(tg_url, support_email, active="terms"))
        .replace("__BOT__", esc_bot)
        .replace("__EMAIL__", esc_email)
    )
