# Simulated user panel, December 17, 2026

## What this is

Six AI agents each played one person and tried real tasks on the local site.
**No real person took part.** A panel like this is good at finding where a page
fails. It cannot show how many people want the site, how they would feel, or
whether they would use it. Section 6 says how to find that out.

"Checked" below means the finding was reproduced afterward against the site's
data or code. "Panel" means a panelist saw it and it was not reproduced.

| Panelist | Main tasks | Result |
| --- | --- | --- |
| Patient, Aetna, phone | Did a change affect my surgery? How do I hear about the next one? | Both failed |
| Parent of a 13-year-old, UnitedHealthcare Medicaid, phone | Find the puberty blocker policy by brand name | Failed by name, found by insurer |
| Clinic prior-authorization coordinator | Five insurers, 90 days; billing codes; alerts | Slow; failed; failed |
| Appeals attorney | Version in force on a date; quote the change | Partly; failed |
| Screen reader, 320 px and color-blind views | Reach and understand one insurer's latest change | Done with trouble |
| Advocate who helps reporters | Link to it? Answer a question about minors | Not yet; only from the raw data |

## 1. The short answer

Three of the six would come back for a clear purpose (the attorney, the
advocate and the screen reader user). The coordinator might monthly, the
patient perhaps once, and the parent not without being sent a link. When the
panel ran, the site was not ready to launch, because in places it said things
that were not true. Those problems (section 2) have since been fixed. A person
still needs to compare a sample of changes with the insurers' documents.

## 2. Accuracy problems (fixed December 17, 2026)

The table describes the site as the panel saw it. What was done:

- **A1.** PDFs are now read by word position, one table row at a time.
- **A2, A6.** Unlike texts are shown apart, neighboring edits share one
  excerpt, and plain words are kept only if both copies contain them.
- **A3.** Search covers quoted text. "Breast augmentation" now finds 15 changes
  and "facial" finds 23.
- **A4, A8.** The ten summaries were removed and the label was corrected.
- **A5.** 58 of 132 changes compare copies more than 180 days apart. Each shows
  the span on lists and a notice on its page.
- **A7, A10.** Lists of states are kept, and insurer notes are whole entries.
- **A9.** Each policy page says where its history starts.

Checking the fixes turned up more errors of the same kind, also fixed:

- "And" or "or" on its own after a semicolon was discarded, so a change from
  "all of these" to "any of these" could not be seen. One real case appeared:
  Kaiser Permanente Northwest's testosterone level rule for hair removal.
- An age at the end of a sentence ("under 18.") was taken for a list number.
- Short rules such as "Age 18 or older" were filed under dates.
- In several policies the coverage rules sat under headings the software did not
  know, so edits there were counted as background and never quoted.

Test of the result: 1,232 quoted passages were looked up in the insurers' files
using separate text extraction. 1,221 (99.1%) were found as quoted, 65 of them
interrupted once, usually by a page break. Most of the other 11 involve withheld
names, footnote numbers, contents lists or code tables. This was a software
check. No person has compared them yet.

| # | Problem | Evidence | Fix |
| --- | --- | --- | --- |
| A1 | **Table columns are run together, which changes what a policy says.** Florida's rule on Fensolvi and Supprelin LA reads as Colorado's. A Premera excerpt is a sentence Premera never wrote. | Checked: `uhc-gnrh-community-20261217`, `premera-7-01-557-20260326`. How many other policies are affected is not known. | Read tables by position. Until that works, do not quote edits from inside tables; say "a table changed" and link to both copies. |
| A2 | **Unrelated removed and added text sits side by side.** HUSKY's removed under-18 section is next to "Not Medically Necessary", which is the heading for electrolysis. | Checked: `husky-ct-gender-affirmation-20261116` | Show a replacement only when the two texts are alike. Otherwise show two separate edits. |
| A3 | **Search says nothing is there when it is.** It reads only names and summaries. | Checked: "breast augmentation" finds 0, 15 changes contain it. "Facial" finds 0, 23 contain it. Five of six panelists hit this. | Search the quoted text too. Say what is searched. Reword the zero result. |
| A4 | **The ten summaries leave things out.** Aetna's omits "some plans may not cover" and a procedure newly listed as unproven. Geisinger's omits the mid-treatment exception. | Checked against the edits | Remove them, or rewrite them to cover every meaningful edit and have a person read them. |
| A5 | **Old edits look new.** Regence's "Effective December 1, 2026" compares with a copy from May 2024. | Checked: copies are over a year apart in 23 of 135 changes, and 18 of those show one date. | Lead with "Between May 2024 and December 2026" when the gap is long. Mark it on lists. |
| A6 | **"Plain words are unchanged" is not always true.** | Checked: in 19 changes, an excerpt shows as plain some words the next one marks as added. | Merge neighboring edits, and mark edits inside the surrounding words. |
| A7 | **The name filter erases states.** It reads "MD" for Maryland as a credential. | Checked: `aetna-0615-20240725` | Do not treat all-capital two-letter words as names. |
| A8 | **The double-checked label is wrong.** It says the phrase was "confirmed in both copies". It was in one and missing from the other. | Checked | "Confirmed in one copy and missing from the other." |
| A9 | **Missing history looks like no change.** Premera's hormone policy starts at April 2026, with no note that earlier versions are unknown. | Checked | Put "History starts with the copy from ..." on every policy page. |
| A10 | **Scraps shown as insurer notes**, such as "MA," and "Medicaid". | Checked: 83 of 158 notes are under four words. | Rebuild whole rows, or drop short pieces. |

## 3. Design and usability (fixed December 17, 2026, except the contact address in U7)

The table describes the site as the panel saw it. What was done:

- **U1.** The front page opens with an insurer search. The full list folds
  under it, and the timeline moved to the Changes page. At 320 px the front page
  is about 6,000 px tall and has 23 keyboard stops in all.
- **U2.** Links say how many passages are quoted, or that nothing is.
- **U3.** Whole notes by the insurer come first, then edits, next steps, copies,
  and counts last.
- **U4.** "What to do next" is on every change and policy page, with Medicaid
  and CHIP. The wording is general and has had no legal review.
- **U5.** When added words say a policy does not apply, a notice explains what
  that does not mean.
- **U6.** Search words stay out of the page address.
- **U7.** Decided: the project name and a contact address, with no person named.
  The About page and footer are ready. The address itself is still needed.
- **U8.** Each timeline row is one target at least 24 px tall. It filters the list.
- **U9.** Hidden "end of removed words" text was added with the accuracy fixes.
  It has not been tried with a screen reader.
- **U10.** The policies table becomes short blocks on phones.
- **U11.** A change is also filed under hormones or surgery when its changed
  words name one.
- **U12.** The data page has a column dictionary, what not to conclude and how to
  cite. The files gained page address, plan type and mentions.

The Changes page also shows 25 changes at a time. The panel has not been run
again on the new pages.

| # | Problem | Evidence | Fix |
| --- | --- | --- | --- |
| U1 | The front page puts a chart before the insurer list. A phone user scrolls about 9,500 px; a keyboard user passes 39 stops to reach Michigan. | Panel, measured | Make "Find your insurer" the first thing, as a search box. Move the chart to the Changes page, with a skip link. |
| U2 | "See every edit" leads to a page showing none. | Checked: 35 changes | Name the link for what is there. |
| U3 | Counts come before meaning: "6 edits to coverage wording, 1 edit to billing codes". | Panel: parent, coordinator | Open with the insurer's own note when it is whole, then the edits, then the counts. |
| U4 | Next steps and "a policy is not your plan" are on About, not where people worry. | Panel: patient, parent | Put a short "What to do next" on change and policy pages. Add Medicaid and CHIP. |
| U5 | "Not applicable in Colorado" can read as "coverage is gone". | Wording checked; reaction guessed | One line: the text does not say whether the care is covered another way. Ask the plan. |
| U6 | The search term is kept in the page address, and so in browser history. | Panel, seen in the address | Leave the search term out of the address. Keep the other filters. |
| U7 | Nobody is named as running the site, and there is no contact. Three panelists said this blocks trust. | Checked | The owner's decision: a name, a project name, or a contact address alone. |
| U8 | Dots are too close together on the chart (WCAG 2.5.8). | Panel, measured: 68 of 135 at 1280 px, 100 of 135 at 320 px | Bigger targets, or one mark per quarter. |
| U9 | Screen readers hear where an edit starts, not where it ends. | Markup seen; speech guessed | Add a hidden "end of removed text". |
| U10 | The policies table is cut off on phones with no hint. Its scroll area cannot take keyboard focus in the markup. | Checked in part | Stack rows on phones; make the area focusable. |
| U11 | The surgery or hormones filter follows the policy, not the change. | Checked: 14 surgery-tagged changes edit hormone wording. | Tag each change by what it mentions. |
| U12 | The data files lack definitions, page links, plan type and how to cite. | Panel | Add those fields, a dictionary, and what not to conclude. |

## 4. Features, ranked

| # | Feature | Asked for by | Why, and the main risk |
| --- | --- | --- | --- |
| F1 | **Search in everyday words**: brand names, "top surgery", "puberty blockers", matching every policy | Patient, parent, advocate, screen reader | The first thing people try. Risk: a match can look like proof of coverage. |
| F2 | **"Mentions" labels**: under 18, a state, letters, a procedure | Patient, parent, coordinator, advocate | Today that means reading every edit (25 changes mention age). Say "mentions", never "affects". A missed label gives false comfort. |
| F3 | **"Which version on this date?"** on each policy page | Attorney | Nothing else on the site answers it. It must say "unknown" when there is a gap. |
| F4 | **My insurers**: choose several, with a date range, as one page and one feed | Coordinator | Most likely to bring someone back regularly. The choice can live in the address, with no account. |
| F5 | **Billing codes added and removed** | Coordinator, attorney, patient | 92 changes count code edits and show none. Risk: tables make false changes, so A1 comes first. |
| F6 | **Copy a citation**: policy, printed dates, capture time, archive link | Attorney, advocate | Small to build. Cite the copies, not this site's comparison. |

**Email alerts: not recommended yet.** The patient and coordinator wanted them,
and feeds meant nothing to the two people on phones. But a list of addresses
tied to trans care is a serious thing to hold. Try F4 and a reminder to
check again (a calendar file) first.

## 5. Keep

- The exact removed and added words in context, with links to both copies.
- The plain limits: "not checked further", "What this site gets wrong".
- No cookies, accounts or tracking.
- Descriptive labels on dots, announced filter results, strong focus outline.

Contrast, focus, reflow at 320 px and use without color all passed.

## 6. What this cannot answer, and who to ask

Five short sessions with real people would settle the biggest guesses:

1. Two people who have been through a prior authorization or denial.
2. One prior-authorization coordinator or insurance navigator.
3. One legal advocate who handles appeals.
4. One person who uses a screen reader every day.

Ask each to find their own insurer and say aloud what the latest change means.
The main question is whether they understand it correctly, not whether they
like it. Pay people for their time, and record nothing about their care.

## 7. Order of work

1. A1 to A10. Done.
2. U1 to U12. Done, except the contact address in U7.
3. F1, F2, F3 and F6.
4. Real sessions (section 6), then decide on F4, F5 and alerts.
