# Education invitation: revised draft (decisions of 2026-12-03)

**Status: draft only.** Nothing has been sent and no one has been contacted. Placeholders are in [square brackets]. Replaces the draft of 2026-12-02 (three variants, owner's eight open questions). Paths are relative to the repository root; `index.html:429` means `portal/index.html`, line 429.

## 1. Decisions of the owner, 2026-12-03

1. **Variant C is out of batch 1** (research institutes, public bodies, training providers). No Terms change now. If such an institution asks, changing the Terms is its own decision later.
2. **Reply first.** The e-mail asks for a reply with four lines; sign-up is the second step, only after we say yes ("reply first; if we say yes, we'll tell you how to sign up").
3. **No numbers.** "Higher limits than the free tier" and "up to 12 months that we set". The daily and monthly figures and the caps are not named.
4. **The mailbox.** The owner reads `info@pyvar.com` every working day while the campaign runs. A stop request is actioned the same day; an application is decided within 2 working days. The From display is "Fibtec". Stop, decline and accept replies are templates (section 4).
5. Schools: teachers only (variant B). Subject lines say "You can apply for", not "Invitation:". Bodies are about 120 words.
6. **Timing.** The portal change (privacy item for people we write to first, the retention wording, the footer) and a test grant are done in December 2026. **Batch 1: 11 to 13 January 2027**, at the start of term. Batch 2: late January or early February, after the review. All stop rules stay (section 6).

**Second round, same day (the owner confirmed and added):**

7. **Retention is as proposed.** Invitation records are deleted 12 months after sending. The stop list is kept until we stop sending invitations and holds only the address and the date of the request. **Once an invitee applies**, their record falls under the applicant retention (then the account-holder retention), not the 12 months; the privacy page says so (`privacy.html#invitations`, section 4).
8. **Basis: legitimate interests, and no claim of a written balancing test until one exists.** It is drafted in `docs/education-invitation-lia.md` and was **signed on 2026-12-06** (item 10). The invitation is **direct marketing**, so the objection is absolute and is handled through the stop list; the page says so.
9. **The e-mail footer must carry**: Fibtec Limited, company number 07098379 and a postal address; how to stop (reply "stop", actioned the same working day); where we found the address (the institution's public web page); a link to the privacy item for people we write to first. Section 3 has it.
10. **Sign-offs of 2026-12-06.** The assessment is signed, approved with changes: batch 1 universities only; role addresses only, never an address that names a person; a sender name other than "info"; plain text composed in the webmail; a source re-check on 8 January and on each send day; the domain renewed before batch 1; and batch 1 waits for the D9 caps.

## 2. Variant A: lecturer or department, university or business school

**Subject lines (pick one):** `You can apply for pyvar education access` · `Risk functions for your course, in Python` · `pyvar education access: reply to apply`

**Body (126 words, greeting and sign-off included, footer excluded)**

```
Dear colleague,

Fibtec Limited publishes pyvar.com, an open-source (Apache-2.0) API with 385 risk functions, from market and credit risk to regulatory compliance, derivatives and ALM, and a Python client (pip install pyvar-client).

Teachers and students aged 18 or over at a UK university, college or school can apply for education access: higher limits than the free tier, at no cost, for non-commercial teaching and study, for up to 12 months that we set. We decide each request by hand and may say no.

To apply, reply first with your role, institution, what you teach or research, and a line confirming you are 18 or over. If we say yes, we'll tell you how to sign up.

Conditions: www.pyvar.com/terms.html#education

Kind regards,
[sender name and role], Fibtec Limited
```

## 3. Variant B: teacher at a school or college (teachers only)

**Subject lines (pick one):** `You can apply for pyvar education access` · `Financial-risk examples to run in Python` · `Teaching maths or economics? pyvar access`

**Body (128 words)**

```
Dear colleague,

Fibtec Limited publishes pyvar.com, an open-source (Apache-2.0) API with 385 financial-risk functions, such as Monte Carlo VaR, and a Python client (pip install pyvar-client), so a few lines of Python can run a worked example in class.

Teachers aged 18 or over at a UK school or college can apply for education access: higher limits than the free tier, at no cost, for non-commercial teaching, for up to 12 months that we set. We decide each request by hand and may say no.

To apply, reply first with your role, school or college, what you teach, and a line confirming you are 18 or over. If we say yes, we'll tell you how to sign up.

Conditions: www.pyvar.com/terms.html#education

Kind regards,
[sender name and role], Fibtec Limited
```

**Footer, appended to every variant (not counted above).** The registered details are the ones on `portal/privacy.html:64`; re-read them on send day. Each invitation gets the real page address in the third line.

```
Fibtec Limited, company number 07098379, 71-75 Shelton Street, Covent Garden, London, WC2H 9JQ.
Sent by [sender name and role]. This is a one-off invitation.
We found this address on your institution's public web page: [page URL].
To stop: reply "stop" and we will not write to you again; we act on it the same working day.
Privacy, including how we handle people we write to first: https://www.pyvar.com/privacy.html#invitations
```

Greet the role address with "Dear colleague,". There is no named-person greeting: the signed safeguard allows role addresses only. **Variant C (parked):** research institutes, public bodies and training providers are outside the Terms' words (`terms.html:86`: "a teacher or student at a university, college or school in the United Kingdom"). Do not send it.

## 4. Reply templates (plain text, one message per person, no shared To or Cc)

**Stop** (same working day; add the address and the date to the stop list, nothing else):
```
Thank you. We have taken this address off our list and will not write to you again.
Kind regards,
[sender name and role], Fibtec Limited
```

**Yes** (within 2 working days of the application):
```
Dear [name],

Thank you. We can give you education access for [6] months: higher limits than the free tier, at no cost, for non-commercial teaching and study.

Next step: sign up at www.pyvar.com with this e-mail address, using the e-mail box and not the Google button (unless this address is your institution's own Google account). We e-mail you a sign-in link; there is no password. Once you have signed in, reply "signed in" and we will switch your access on. You will then get an e-mail with the end date.

Conditions: www.pyvar.com/terms.html#education

Kind regards,
[sender name and role], Fibtec Limited
```

**No** (choose one reason; send nothing else):
```
Dear [name],

Thank you for writing. We cannot give you education access: [the Terms limit it to teachers and students at a university, college or school in the UK / we could not confirm your role from your institution's pages / we have no place at the moment].

The free tier is open to everyone at www.pyvar.com. As our privacy policy says, we delete your message within two months and keep no note of it, so if you would like to apply again, please write again.

Kind regards,
[sender name and role], Fibtec Limited
```

## 5. Source of each claim (lines as read on 2026-12-03)

| # | Claim | Source |
| --- | --- | --- |
| 1 | Fibtec Limited publishes pyvar.com | `privacy.html:64`; `terms.html` (title and section 13) |
| 2 | Open source, Apache-2.0 | `index.html:152, 402, 413` |
| 3 | 385 risk functions; domains market, credit, liquidity, operational, portfolio analytics, regulatory and compliance, derivatives, ALM (71+55+40+44+50+30+62+33) | `index.html:11, 32`; `portal/functions.json` |
| 4 | A Python client, `pip install pyvar-client` | `index.html:163`; `pyvar-client/README.md:12` |
| 5 | Monte Carlo VaR is a function; a few lines run an example (B) | `index.html:157, 182-189` |
| 6 | Teachers and students aged 18 or over at a UK university, college or school (A); teachers at a school or college (B) | `terms.html:86`; `index.html:429`; `docs/plan-education-tier.md:19` |
| 7 | Non-commercial teaching and study | `terms.html:84`; `index.html:429` |
| 8 | Higher limits than the free tier, at no cost | `index.html:429` |
| 9 | Up to 12 months that we set (the default at grant is 6) | `terms.html:86`; `index.html:429`; `config.py:219-220` |
| 10 | We decide by hand and may say no | `terms.html:86`; `index.html:429`; `privacy.html:78` |
| 11 | Reply with role, institution, what you teach or research, an 18-or-over line | `index.html:429`; `privacy.html:78` |
| 12 | Reply first, sign up second | **the owner's decision.** The Terms need a verified free account only when access is given (`terms.html:86`). **The home page says the opposite order** (`index.html:429`: "First sign up above ... Then e-mail"), so a recipient who reads the site first may sign up first: harmless, but it uses a place in the 25 only if we then grant. Loosen the home page text when convenient (a portal change that also needs `tests/test_education_portal_text.py` changed). |
| 13 | Conditions link `terms.html#education` | `terms.html:84` (the anchor) |
| 14 | The stop list and what is kept | the new privacy item (`privacy.html#invitations`), this change |

Deleted for lack of a source: anything about class use, curriculum fit, numbers of users or institutions, comparisons with other products, and the limits and caps.

## 6. Before batch 1, and the rules while it runs

**Before sending (December).**
1. The portal change is merged and deployed: `privacy.html#invitations` exists, the retention wording is fixed (`terms.html:106`, `privacy.html:68`), and both pages say "Last updated: December 2026".
2. **Done 2026-12-03:** one real test grant was made in prod on an account the owner controls, the e-mail it sends was read, and the grant was revoked (`docs/education-test-grant-prompt.txt`; the record is section 8). No education grant has ever been made for an applicant.
3. Re-read, on the day: `index.html:429`, `terms.html:84-89`, `privacy.html` (the invitations and education items), and the PECR and ICO pages **as a diff**: `python scripts/check_invitation_sources.py` against the text saved on 2026-12-06 (`docs/education-invitation-reread-digest.md`; the ICO's business-to-business page says "under review"). First check: 8 January 2027.
4. **Done 2026-12-06: the legitimate interests assessment is signed off, approved with changes** (`docs/education-invitation-lia.md`, section 9). The privacy page now says that a written assessment is recorded and available on request, and that we write only to role addresses (the owner's go of 2026-12-07; a portal change, done when it is merged and deployed, before 11 January).
5. Sending checks (results of 2026-12-06 and what is still open are in `docs/education-invitation-lia.md`, section 7): SPF passes and DMARC passes through aligned SPF; DKIM was signed by `aruba.it` until a TXT record for the `a1` selector was added for pyvar.com, and the re-test of 2026-12-07 passes all three aligned (`dkim=pass` with `header.i=@pyvar.com`), and the test of 2026-12-30 with the real text, subject, sender name and footer passes all three, reached the Gmail inbox and scored 10/10 on mail-tester.com; the same test to Outlook or Microsoft 365, with the name and role filled in, is next (the owner pastes the results); the `rua=` reporting address of DMARC is `info@pyvar.com` (decided 2026-12-30, set by the owner; `p=none` stays through batch 1); Aruba's guidance is under about 250 e-mails every 20 minutes (reported by the owner, 2026-12-30), ten times the whole campaign; whether `info@` can send one message at a time to each recipient.
6. **Domain:** pyvar.com expires on 2027-01-31, between batch 1 and batch 2: renewed, or auto-renew confirmed, before batch 1 (owner). **Done:** renewed; RDAP read 2026-12-30 shows 2028-01-31.
7. **Composition:** plain text composed in the webmail, which adds an identical simple HTML copy (accepted by the owner on 2026-12-30); **no "[sender name and role]" or "[page URL]" left unfilled**: read the message once more before each send; a sender name other than "info" that names Fibtec, for example "pyvar (Fibtec Limited)" (this replaces the plain "Fibtec" of decision 4 above; both name Fibtec).

**Recipients.** **Role addresses only** that the institution publishes (a programme office, a department administrator), **never an address that names a person** (owner, 2026-12-06), one address per department. **Batch 1: universities only.** Schools, colleges and academy trusts follow only once their PECR status is recorded in the assessment, before batch 2. The ICO pages name no university, college, academy or school as a corporate subscriber (read 2026-12-06), so each type's status is our reading; sole traders and some partnerships are individual subscribers and are never written to. Keep, for each address: the date and the page it came from (deleted 12 months after sending, unless the person applies: then the applicant rules apply; see the privacy item), and screen every send against the stop list (address and the date of the request, nothing else).

**Batch 1:** 11 to 13 January 2027, about 5 role addresses at 3 to 5 UK universities, variant A, sent one by one; **no invitation goes out until the caps of D9 are deployed** (owner, 2026-12-06). **Batch 2:** 10 to 15 more, late January or early February, only after the review of batch 1. Stop at about 25 in total unless the review says otherwise (25 active grants, at most 10 per e-mail domain: `docs/plan-education-tier.md:15`).

**Count:** sent, bounces and auto-replies, stop requests and complaints, replies, applications, how many are eligible, days from reply to decision, grants and refusals with the reason, "no account" cases, sign-in link failures and 429s, active grants against 25 and per domain, first key made, 429s on education accounts, use of the shared education allowance, assistant questions and spend from education accounts, education-related mail to `info@`.

**Stop sending if:** a complaint or a hostile reply; a stop request missed or not actioned the same day; more than a few bounces or spam-folder reports; 20 of the 25 grants used or any domain at 8 of 10; a decision older than 5 working days; sign-in trouble for more than 1 applicant in 5; an alarm for the shared allowance or the assistant budget; any sign of a key being shared; an applicant sending identity documents or sensitive data (delete the message and ask again, as the privacy page says).

**What the review's "footer gaps" were.** The review (2026-12-03) listed what the e-mail footer and checklist of the first draft missed. Where each is covered now:

| Gap the review listed | Covered by |
| --- | --- |
| "Fibtec" named in the From display | decision 4; sender setup in the checklist |
| Who reads `info@` and how fast a "stop" is actioned | decision 4: read every working day, stops the same day, applications decided within 2 working days |
| A per-address log of source page and date | the Recipients paragraph above; the privacy item says it is kept 12 months |
| A written legitimate-interests note | `docs/education-invitation-lia.md`, signed before batch 1 |
| Retention and place of the stop list | the privacy item and section 4 of the privacy page; address and the date of the request only |
| One message per recipient, no shared To or Cc | section 4 heading; checklist |
| The Terms scope for variant C | decision 1: parked |

## 7. Things to know

- **The Google trap.** A grant finds the account by the address the account holds. Someone who signed in with Google on a personal address and then writes from an institutional one gets 404 "No account has this address" (`api/education_grants.py`, `_user_by_email`). The "Yes" template tells them to sign up with the address they wrote from, with the e-mail box.
- **Sign-up is limited to 5 per hour per IP** (`config.py:182`): one campus signing up together gets 429.
- **The shared education allowance** (5,000 VaR jobs per 30 days) drops every education account to free limits when spent (`terms.html:87`); that is why the e-mails name no figure.
- **Education accounts can use the typed assistant** (40 questions a day since stage 3, 2026-12-02) and it has had no real traffic yet: invitees would be among its first users. The guard decision waits for that traffic.
- **Expiry** is silent: the account reads as free at once, keys keep working at free limits, no reminder is sent (`terms.html:88`).
- **The privacy page says nothing an applicant sends is used for marketing** (`privacy.html:81`). Do not add applicants or non-applicants to any list for another purpose.
- **Package name.** The client is `pyvar-client`; the shorter name on PyPI is an unrelated project (`CHANGELOG.md`, search "unrelated one"). The client README calls itself alpha, so the e-mails do not call it stable.

## 8. Test grant record (prod, 2026-12-03)

One education grant to an address on the owner's company domain (a mailbox the owner reads; the address is written nowhere in this repository), then revoked. Cohort label `prod-check-20261204`, `--months 1`, `--operator ops-check`. The label says 20261204; the run was on 2026-12-03 UTC.

**Phase A, grant, 2026-12-03T19:17:51Z.**
- Before: `list` printed "ON in this environment" with 0 of 25 active; SES had `ProductionAccessEnabled` and `SendingEnabled` true.
- The grant exited 0 ("education access until 2027-01-03, confirmed by the API"); `list` then showed one active account in the cohort.
- The log has one `tier_change_email_sent` with `event_type` `education_granted` and only `account_id` and `email_domain` besides the standard fields; no send failure; the full address has 0 matches over the window (with a positive control). The operator's ledger is mode 0600, holds one grant line and no "@".
- **The owner saw:** the e-mail in the **inbox** (not spam) of a company mailbox, with the text the code holds (`api/middleware/billing_lifecycle.py`): subject "Your pyvar education access is active", "... ends on 3 January 2027; after that your account is on the Free plan and your API keys keep working with the Free limits. To ask for an extension, reply to the e-mail you applied with." The dashboard said "Education tier." after signing in again.

**Phase B, revoke, 2026-12-03T20:26:14Z.**
- The revoke exited 0 ("back on the Free tier"); `list` showed 0 of 25 active; one `tier_change_email_sent` with `event_type` `education_revoked`, no failure, the address 0 matches; the 8 `pyvar-prod-assistant-*` alarms OK; the ledger has two lines (grant, revoke) and no "@".
- **The owner saw:** the revoke e-mail in the inbox, subject "Your pyvar education access has ended", with the text "Your pyvar education access has ended and your account is on the Free plan. Your API keys keep working with the Free limits."; and the dashboard saying "Free tier." after signing in again.

**Not seen.** An API key of that account working at the Free limits after the revoke (the agent minted none; the owner did not report one). The e-mail's SPF and DKIM headers (it reached an inbox; the headers were not read). Delivery to an `ac.uk` or other institutional domain. Extension, expiry and the 25 and 10 caps. An applicant who reaches us through the reply-first flow (the 404 for a Google sign-in on a personal address is read from the code, not tried). Typed assistant use by an education account (40 questions a day by configuration).

