# Google OAuth Verification Guide

## 1. Minimum Required Scopes & Justifications

| Scope | Justification |
| --- | --- |
| `openid`, `userinfo.email`, `userinfo.profile` | Identify the user's Google account and display their connected email address in Telegram. |
| `https://www.googleapis.com/auth/gmail.readonly` | Sync incoming emails to generate concise summaries, action items, and daily digests. |
| `https://www.googleapis.com/auth/gmail.modify` | Archive/label processed threads when the user explicitly triggers archive or triage actions. |
| `https://www.googleapis.com/auth/gmail.send` | Send reply drafts **only** after the user explicitly taps **Approve** in Telegram or the API. |

## 2. Privacy Policy & Limited Use Alignment

- Public Privacy Policy URL: `https://email-agent-api-zo5h.onrender.com/privacy`
- Explicitly discloses:
  - Google API Services User Data Policy & Limited Use compliance.
  - Groq as an inference sub-processor receiving sender info, subject, timestamp, and redacted body content.
  - No sale of data and no use of Gmail data to train third-party AI models.

## 3. Demo Video Script (For Google Review)

1. Show the OAuth consent screen URL in the browser address bar with the `client_id` clearly visible.
2. Complete Google OAuth sign-in from the Telegram bot's **Connect Gmail** button.
3. Show an incoming email summary arriving in Telegram (`gmail.readonly`).
4. Tap **Approve & Send** on a generated draft and show the sent reply in Gmail (`gmail.send`).
5. Demonstrate archiving or revoking access (`gmail.modify` / Google Account Permissions).

## 4. CASA Tier 2 Assessment Steps

Because `gmail.readonly`, `gmail.modify`, and `gmail.send` are **restricted scopes**, public verification (>100 users) requires an annual **CASA Tier 2** assessment:
1. Submit Branding + Scope Verification in Google Cloud Console (`Verification Center`).
2. When Google issues the CASA assessment request, select an authorized CASA lab (e.g., TAC Security, Leviathan, or Fortalise).
3. Run the automated DAST/SAST scan and address any findings.
4. Submit the Letter of Validation (LOV) to Google Trust & Safety.
