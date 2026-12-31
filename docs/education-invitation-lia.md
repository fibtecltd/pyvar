# Legitimate interests assessment: invitations to apply for education access

**Status: SIGNED 2026-12-06, approved with changes (section 9). Nothing has been sent.** Drafted 2026-12-03 from the owner's decisions of that day (`docs/education-invitation-draft.md`, section 1) and amended on the owner's answers of 2026-12-06. The privacy page still makes no claim that a written balancing test exists: adding that claim is a portal change, for the owner to decide (section 7, item 7).

**Controller:** Fibtec Limited, company number 07098379. **Processing:** taking a contact address that a UK university, college or school publishes on its own web page, sending that address one invitation e-mail, keeping a record of the address, the date and the source page for 12 months, and keeping a stop list. **Basis:** legitimate interests, Article 6(1)(f) of the UK GDPR. **This is direct marketing by e-mail**, so the right to object is absolute (Article 21) and the Privacy and Electronic Communications Regulations 2003 (PECR) apply as well. The three parts below follow the ICO's test: purpose, necessity, balancing.

## 1. Purpose test: what are we trying to do, and is it legitimate?

- **Our interest.** To let teachers and students at UK universities, colleges and schools know that education access to pyvar exists: higher limits than the free tier, at no cost, for non-commercial teaching and study, for up to 12 months that we set, decided by hand. Fibtec gains users and feedback for an open-source product. Nothing is sold in the invitation and no payment is asked; a person who later buys anything does so on their own initiative.
- **The recipients' interest.** Access to free, publicly readable risk functions for teaching.
- **Wider interest.** Open-source teaching material in risk and finance.
- **Is it lawful, specific and real?** It is lawful (no unlawful act is needed), specific (one named offer, on public terms: `portal/terms.html#education`) and real (the access exists and is switched on in prod; a test grant was made and revoked in prod on 2026-12-03: `docs/education-invitation-draft.md`, section 8).

## 2. Necessity test: is writing to them needed, and is it the least intrusive way?

- **Alternatives considered.** Waiting for people to find the site; announcing it on public channels; asking institutions to opt in through a form. The first two reach few of the people the Terms name. A form does not exist, and the plan expects about ten applications a month before one is worth building (`docs/plan-education-tier.md:13`). Writing to a department's published address is the proportionate way to reach teachers who have no reason yet to look.
- **Less data?** Yes, and it is done: only the address, the date and the source page are kept; only role addresses are used (safeguard 1); no name is collected beyond what an address itself shows; no profiling, tracking pixel, tracked link or list bought from anyone.
- **Scale.** About 5 addresses in batch 1, 10 to 15 in batch 2, about 25 in total unless the review says otherwise: the number is bounded by the 25 active grants the tier allows.

## 3. Balancing test: do the recipients' interests override ours?

- **Nature of the data.** A work contact address that the institution itself publishes, and only a **role address** (a programme office or a department administrator), never an address that names a person (the owner's rule of 2026-12-06). A role address can still be read by one person, but nothing in the address identifies them. No special category data. No children: the recipients are staff or roles, never pupils or students, and variant B goes to teachers at schools and colleges only.
- **Reasonable expectations.** An institution that publishes a department address expects professional enquiries about teaching tools. Our view is that one short, plain-text, non-commercial offer from a named company, with a postal address and a same-day stop, is within that expectation. This is a judgement for the owner to confirm, not a fact.
- **Likely impact.** One e-mail per address and no follow-up. The cost to the recipient is a minute of attention. No decision about the person follows from it, nothing is automated, and nothing is shared except with our mailbox provider (privacy page, section 9).
- **Harm that could still arise.** Annoyance; an offence taken at an unrequested message; a named person who finds their address used for a purpose they did not expect. Each is answered by the safeguards below and by an absolute right to say stop.
- **Recipient types (PECR).** E-mail to a corporate subscriber (a company, an LLP, "some government bodies", "any other body corporate") needs no prior consent but must not hide the sender's identity and must give a valid address to stop; sole traders and some partnerships are individual subscribers and need consent or the soft opt-in (regulations 22 and 23). **The ICO pages read on 2026-12-06 name no university, college, academy or school** (`docs/education-invitation-reread-digest.md`), so the status of each type is our reading, not the ICO's statement. **Decision (owner, 2026-12-06): batch 1 goes to universities only**, which are normally incorporated by charter or statute. A maintained school, an academy trust, a further education college or an independent school is written to only after its PECR status is recorded here, before batch 2. A type that is not clearly a body corporate is left out.
- **Conclusion (adopted by the owner on 2026-12-06).** With the safeguards in section 4 the balance favours writing, for universities in batch 1 and for any other type only once its PECR status is recorded.

## 4. Safeguards (each is a promise in the e-mail, the privacy page or the checklist)

1. **Role addresses only**: a department, programme office or administrator mailbox that the institution publishes, one address per department, **never an address that names a person**. Test: the part before the @ names a function, not a person (no name, no initials, no personal mailbox). If an institution publishes only a person's address, skip that institution.
2. Small batches (5, then 10 to 15), sent one by one, never in one message to several people (no shared To or Cc).
3. **One e-mail per address.** No reminder, no second wave to the same address.
4. Plain text, with the identical simple HTML copy that Aruba's webmail adds to every message (accepted by the owner on 2026-12-30; until then the rule was plain text only); no images, tracking pixels or tracked links in either.
5. A sender name that is not "info" and names Fibtec (for example "pyvar (Fibtec Limited)"), a named signatory, the company number and a postal address in the footer.
6. Where we found the address, stated in the footer; a link to the privacy item for people we write to first (`privacy.html#invitations`).
7. **Stop:** reply "stop"; the owner reads `info@pyvar.com` every working day and actions it the same working day. The objection is absolute: it is not weighed, the address goes on the stop list and nothing more is sent to it.
8. The stop list holds only the address and the date of the request, is kept until Fibtec stops sending invitations, and is checked before every send.
9. Invitation records (address, date, source page) are deleted 12 months after sending. A person who replies to apply moves to the applicant rules (e-mail deleted within two months of the decision, no note kept) and, if given access, the account rules.
10. Stop rules (`docs/education-invitation-draft.md`, section 6): any complaint or hostile reply, a stop not actioned the same day, more than a few bounces or spam reports, and the others listed there stop the campaign until reviewed.
11. **Recipient types**: universities only in batch 1; any other type needs its PECR status recorded in section 3 before batch 2.

## 5. Transparency and rights

- **Privacy information** is given at first contact: the footer links to the privacy item, which names the source, the purpose, the basis, the retention and the right to object (UK GDPR Article 14). **Done:** the page is live (PR #477, merged and deployed; the page was read on the live site after the deploy).
- **Rights.** Access, correction and erasure requests go to `info@pyvar.com` and are answered within one month (privacy page, section 8). Complaints: to us first, or to the ICO.
- **No automated decision, no transfer** beyond the mailbox provider already listed.

## 6. Risks that would change this assessment

A complaint or a hostile reply; a missed stop request; the ICO's guidance changing (its business-to-business page says "under review" and carried the notice on 2026-12-03 and 2026-12-06; checked with `scripts/check_invitation_sources.py`); an address that names a person turning up in a batch (remove it and review how addresses are screened); a batch above about 25 in total; writing to recipient types the Terms do not name (variant C is parked); adding any follow-up e-mail; using any address that did not come from the institution's own public page.

## 7. Checks before each send (the owner's list)

1. **PECR status of each recipient type** in the batch (section 3). Batch 1: universities only. Other types: recorded here before batch 2.
2. **Sending identity.** The sending mailbox is `info@` at pyvar.com, hosted by Aruba; the domain's DNS is in the Aruba panel (nameservers `technorail.com` and `arubadns`, read 2026-12-06). Test to Gmail on 2026-12-06: delivered to the inbox; SPF pass; DMARC pass through aligned SPF; DKIM pass but signed `d=aruba.it` (selector `a1`), so not aligned with pyvar.com. Fix applied on 2026-12-06: a TXT record `a1._domainkey` carrying Aruba's published key was added for pyvar.com (visible to Google's resolver the same day). Re-test on 2026-12-07 (empty body, subject "check 2", sender name "info"): `dkim=pass` with `header.i=@pyvar.com` (selector `a1`), `spf=pass`, `dmarc=pass`, all aligned; it was recorded as landing in Gmail's spam folder, and on 2026-12-30 the owner reported it in the inbox. **Test of 2026-12-30 with the real text, subject, sender name "pyvar (Fibtec Limited)" and footer** (the name and role were left blank): Gmail delivered it, reported in the inbox by the owner; SPF, DKIM (`header.i=@pyvar.com`) and DMARC pass, read in the headers; mail-tester.com 10/10, the owner's screenshot. **Still to do:** the same test to Outlook or Microsoft 365, with the name and role filled in; the provider's DMARC reports: decided 2026-12-30, the `_dmarc` TXT record becomes `v=DMARC1; p=none; adkim=r; aspf=r; rua=mailto:info@pyvar.com`, set by the owner in the Aruba panel (done: public DNS has answered it since the same afternoon; `p=none` stays through batch 1); the provider's sending limit: the owner reported on 2026-12-30 that Aruba advises staying under about 250 e-mails every 20 minutes, to avoid temporary "policy violation" pauses (guidance, not a guaranteed quota); both batches together are about 25 messages, so it does not bind.
3. **Re-read on the day of each batch**: this assessment, the privacy item (`privacy.html#invitations`), and the PECR and ICO pages as a diff (`python scripts/check_invitation_sources.py`; `docs/education-invitation-reread-digest.md`). First check 8 January 2027.
4. **Done:** PR #477 is merged and deployed, so the page the footer links to exists.
5. **Domain.** pyvar.com expires on **2027-01-31** (RDAP, read 2026-12-06), between batch 1 and batch 2: renewed, or auto-renew confirmed, before batch 1 (owner). **Done:** renewed; RDAP read 2026-12-30 shows 2028-01-31.
6. **Composition.** Plain text with the webmail's identical HTML copy (safeguard 4); a sender name other than "info" (safeguard 5).
7. **Privacy page wording.** The "What we send, and to whom" item used to say the address is "usually a role address ..., sometimes a named person", which promised less than safeguard 1 allows. The owner's go of 2026-12-07: the page now says we write only to role addresses an institution publishes itself, never to an address that names a person, that a role address may still be read by an identifiable person and is treated as personal data, and that a written legitimate interests assessment is recorded and available on request (no link to this file). A portal change (`privacy.html`, `tests/test_education_portal_text.py`, a pipeline run): **done when it is merged and deployed, before 11 January 2027.** Its "Last updated" line says the month it goes live.

## 8. Review

After batch 1 (late January 2027) and before batch 2, at least once a year while invitations continue, and a re-read of the sources on each send day (section 7, item 3). Record what was found (replies, applications, stops, complaints, bounces) next to the date.

## 9. Sign-off

| | |
| --- | --- |
| Decision-maker | Filippo Buchicchio, Director, Fibtec Limited |
| Date | 2026-12-06 |
| Outcome | Approved with changes |
| Changes required | (1) Batch 1 goes to universities only; any other recipient type needs its PECR status recorded before batch 2. (2) Review after batch 1 and before batch 2, and a re-read of the sources on each send day. (3) The draft is corrected (the two out-of-date lines and the "in the ICO's wording" sentence): done on 2026-12-06. (4) Role addresses only, never an address that names a person (safeguard 1). (5) Sender name other than "info"; plain-text composition; domain renewal confirmed before batch 1 (section 7). |
| Next review | After batch 1 and before batch 2 (late January 2027); first source check 8 January 2027 |
