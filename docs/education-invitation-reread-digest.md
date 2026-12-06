# Re-read digest: PECR and the ICO's pages for the education invitations

**Baseline read 2026-12-06** (the day the legitimate interests assessment was signed, `docs/education-invitation-lia.md`). The text of each page was saved in `docs/education-invitation-sources/` (it is published under the Open Government Licence v3.0 by both sites), so a later check is a diff and not a read from scratch.

## How to check (8 January 2027, and the morning of each batch)

```
python scripts/check_invitation_sources.py        # prints SAME or a diff for each page; exit 0 same, 1 changed, 2 could not fetch
python scripts/check_invitation_sources.py --update   # after you have read and accepted a change: save the new text
```

Read only what changed. Then look by hand at the one thing the script cannot see: the table of planned guidance on the ICO's plans page (it loads by script). Record the date and the result in section 8 of the assessment. A page that says something new about universities, schools, academies or colleges, about named individuals at corporate subscribers, or about penalties is a reason to stop and review before sending.

## The sources, as read on 2026-12-06

| Key | Page | Date or notice the page shows | Notices | SHA-256 of the text (first 12) | Characters |
| --- | --- | --- | --- | --- | --- |
| `reg22` | [PECR 2003, regulation 22](https://www.legislation.gov.uk/uksi/2003/2426/regulation/22) | Amendment 05/02/2026; inserted (5.2.2026) | none | `3ee56e190760` | 10,701 |
| `reg23` | [PECR 2003, regulation 23](https://www.legislation.gov.uk/uksi/2003/2426/regulation/23) | Amendment 26/05/2011; inserted (26.5.2011) | none | `08d2dce59c33` | 8,275 |
| `ico-hub` | [ICO: direct marketing and PECR (hub)](https://ico.org.uk/for-organisations/direct-marketing-and-privacy-and-electronic-communications/) | none shown | none | `189c5a1a5244` | 3,530 |
| `ico-b2b` | [ICO: business-to-business marketing](https://ico.org.uk/for-organisations/direct-marketing-and-privacy-and-electronic-communications/business-to-business-marketing/) | none shown | under review, may be subject to change | `91fb1ab6d3db` | 33,914 |
| `ico-email` | [ICO: direct marketing using electronic mail](https://ico.org.uk/for-organisations/direct-marketing-and-privacy-and-electronic-communications/guidance-on-direct-marketing-using-electronic-mail/) | Latest updates - 28 April 2026 | none | `8d1c94acd099` | 2,859 |
| `ico-comply` | [ICO: how do we comply with the PECR electronic mail marketing rules](https://ico.org.uk/for-organisations/direct-marketing-and-privacy-and-electronic-communications/guidance-on-direct-marketing-using-electronic-mail/how-do-we-comply-with-the-pecr-electronic-mail-marketing-rules/) | none shown | none | `040331e7f736` | 42,228 |
| `ico-plans` | [ICO: plans for new and updated guidance](https://ico.org.uk/about-the-ico/what-we-do/our-plans-for-new-and-updated-guidance/) | none shown | none | `1e9b9654bc1e` | 1,845 |

The reading was made twice: first by a delegated agent's summary, then directly from the saved text. The points below are checked against the text.

## What the sources say

- **Regulation 22.** "This regulation applies to the transmission of unsolicited communications by means of electronic mail to **individual subscribers**." Prior consent is needed for them, with the soft opt-ins in 22(3) and 22(3A). Corporate subscribers are not mentioned in the regulation. The Data (Use and Access) Act 2025 amended it from 5 February 2026 (words in 22(2), the charity soft opt-in 22(3A) and 22(5)). The page lists no outstanding amendments.
- **Regulation 23.** A person shall not send direct marketing e-mail where the sender's identity "has been disguised or concealed", or where a valid address to which the recipient may send a request that such communications cease has not been provided. Last amended 26 May 2011.
- **ICO, business-to-business marketing.** "The PECR rule on direct marketing by electronic mail does not apply to corporate subscribers." You must "not disguise or conceal your identity; and give a valid address for business to opt-out or unsubscribe". Corporate subscribers are companies, limited liability partnerships, Scottish partnerships, "some government bodies" and "any other body corporate or entity that is a legal person distinct from its members"; the address of an employee at a corporate body is a corporate subscriber's. Sole traders and other types of partnership are individual subscribers. **UK GDPR still applies** where the marketing uses personal data, "even in a business context", and the right to object is absolute. The ICO also says "you should comply with a corporate subscriber's opt-out request" and advises a "do not email" list that new lists are screened against. The page carries the notice that the guidance "is under review and may be subject to change" because of the 2025 Act.
- **ICO, how do we comply with the PECR electronic mail marketing rules.** Unsolicited marketing to corporate subscribers needs no consent or soft opt-in; do not disguise your identity; provide a valid contact address to opt out. (Its long body is about the charity soft opt-in.)
- **ICO, direct marketing using electronic mail.** "Latest updates, 28 April 2026": updated for the charity soft opt-in.
- **ICO, plans for new and updated guidance.** Because of the 2025 Act the ICO has started work on new guidance and has "deprioritised and withdrawn" some planned guidance. The table of planned products is not in the saved text.

## Not in the sources

- **No page names a university, college, academy or school** as a corporate subscriber or as anything else. The only mention of a school in these pages is a charity example. Whether a university is a "body corporate" is therefore our reading (a university is normally incorporated by charter or statute), not the ICO's statement. This is why batch 1 goes to universities only and other types need a recorded PECR note first.
- **The maximum fine** for breaching PECR is not stated in any page read. Nothing in this repository relies on a figure.

## What this means for the invitations

| Rule in the sources | How the plan meets it |
| --- | --- |
| Do not disguise or conceal identity (reg 23) | Sender name that is not "info" and names Fibtec, a named signatory, the company number and a postal address in the footer |
| Valid address to stop (reg 23; B2B page) | Reply "stop" to the sending mailbox, actioned the same working day |
| UK GDPR applies to a named person's address; the right to object is absolute | Role addresses only, never an address that names a person; objection goes on the stop list and is not weighed |
| "You should comply" with a corporate opt-out; keep a do-not-email list and screen against it | The stop list, checked before every send |
| Individual subscribers need consent | Batch 1 universities only; sole traders and some partnerships are never written to |
