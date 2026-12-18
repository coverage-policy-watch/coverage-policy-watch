import unittest

import datetime as dt
import json
import tempfile
from pathlib import Path

from policywatch import cli, core, diff, layout, net, sections, site

POLICY = (
    "Gender dysphoria treatment policy. " + "Coverage of gender affirming surgery requires documentation. " * 60
)


def _line(x, y, text, width=None):
    """A line of 10-point text at a place on a page."""
    return layout.Line(x, y, x + (width or 5 * len(text)), y + 10, text)


def _said(edit, mark):
    return diff.said(edit, mark)


class Tables(unittest.TestCase):
    """The rows here mirror UnitedHealthcare's list of states, which was once quoted wrongly."""

    PAGE = [
        _line(50, 100, "State"), _line(130, 100, "Policy"),
        _line(50, 115, "Colorado"), _line(130, 115, "The criteria do not apply to members"), _line(130, 126, "under the age of 18."),
        _line(50, 141, "Florida"), _line(130, 141, "This policy does not apply to Supprelin;"), _line(130, 152, "refer to the state."),
    ]

    def rows(self, page):
        return [layout.plain(r) for r in layout.page_text(page).split(layout.ROW) if layout.plain(r)]

    def test_each_row_keeps_its_own_words(self):
        self.assertEqual(self.rows(self.PAGE), [
            "State Policy",
            "Colorado The criteria do not apply to members under the age of 18.",
            "Florida This policy does not apply to Supprelin; refer to the state.",
        ])

    def test_a_new_row_is_quoted_without_its_neighbor(self):
        before = [l for l in self.PAGE if not 110 < l.y0 < 130]
        old, new = (core.sentences(layout.page_text(p)) for p in (before, self.PAGE))
        (edit,) = diff.compare(old, new)["edits"]
        self.assertIn("Colorado", _said(edit, "+"))
        self.assertNotIn("Florida", json.dumps(edit))
        self.assertNotIn("Supprelin", json.dumps(edit))

    def test_an_edit_inside_a_row_names_the_row(self):
        after = [layout.Line(l.x0, l.y0, l.x1, l.y1, l.text.replace("18", "19")) for l in self.PAGE]
        old, new = (core.sentences(layout.page_text(p)) for p in (self.PAGE, after))
        (edit,) = diff.compare(old, new)["edits"]
        self.assertEqual((_said(edit, "-"), _said(edit, "+")), ("18.", "19."))
        self.assertIn("Colorado", json.dumps(edit))

    def test_rows_that_cannot_be_matched_are_not_blended(self):
        page = [_line(50, 100, "Left one"), _line(130, 106, "Right one"), _line(50, 112, "left two"), _line(130, 118, "right two"),
                _line(50, 124, "Left end"), _line(130, 124, "Right end"), _line(50, 136, "Left last"), _line(130, 136, "Right last")]
        for row in self.rows(page):
            self.assertFalse("eft one" in row and "ight one" in row and "ight two" not in row, row)

    def test_a_wide_gap_inside_a_line_separates_cells(self):
        words = [_line(50, 1, "Iowa,"), _line(78, 1, "Kansas,"), _line(130, 1, "Refer"), _line(158, 1, "to"), _line(171, 1, "the")]
        self.assertEqual([l.text for l in layout._cut_at_wide_gaps(words)], ["Iowa, Kansas,", "Refer to the"])

    def test_pieces_too_close_for_columns_are_plain_text(self):
        page = [_line(50, 100, "5", 5), _line(60, 100, "mg daily"), _line(50, 112, "for adults")]
        self.assertEqual(layout.plain(layout.page_text(page)), "5 mg daily for adults")

    def test_a_revision_history_is_cut_at_its_dates(self):
        page = [_line(50, 100, "Type"), _line(150, 100, "Summary"), _line(400, 100, "Date")]
        for n, (what, day) in enumerate((("No change.", "7/1/2025"), ("Updated Oregon note.", "1/31/2025"), ("No change at all.", "1/15/2025"))):
            page += [_line(50, 112 + 12 * n, "Review"), _line(150, 112 + 12 * n, what), _line(400, 112 + 12 * n, day)]
        self.assertIn("Review Updated Oregon note. 1/31/2025", self.rows(page))

    def test_web_table_rows_are_kept_apart(self):
        html = b"<table><tr><td>Iowa</td><td>Covered</td></tr><tr><td>Ohio</td><td>Not covered</td></tr></table>"
        self.assertEqual([layout.plain(u) for u in core.sentences(core.html_to_text(html))], ["Iowa Covered", "Ohio Not covered"])


class HiddenRules(unittest.TestCase):
    """Edits that were once dropped or filed under dates."""

    def test_an_age_at_the_end_of_a_sentence_is_compared(self):
        for old, new in (("under the age of 18.", "under the age of 19."), ("adults (age 18)", "adults (age 21)")):
            found = diff.compare([f"Coverage Rationale Not covered for members {old}"], [f"Coverage Rationale Not covered for members {new}"])
            self.assertEqual(found["counts"]["criteria"], 1, old)

    def test_a_renumbered_list_is_still_not_a_change(self):
        self.assertIsNone(diff.compare(["Coverage Rationale All of these:", "3. Letters are required"], ["Coverage Rationale All of these:", "4. Letters are required"]))

    def test_short_rules_are_not_filed_as_dates(self):
        for rule in ("Age 18 or older", "Requests are reviewed individually for members under 18", "Not covered after 1/1/2026"):
            self.assertEqual(core.classify_unit(rule), "criteria", rule)


class Connectives(unittest.TestCase):
    def test_and_to_or_after_a_semicolon_is_found(self):
        text = "Coverage Rationale All criteria: \u2022 Age 18 or older; {} \u2022 Letter from a clinician; {} \u2022 Stable health."
        old, new = core.sentences(text.format("and", "and")), core.sentences(text.format("and", "or"))
        (edit,) = diff.compare(old, new)["edits"]
        self.assertEqual((_said(edit, "-"), _said(edit, "+")), ("and", "or"))


class Zones(unittest.TestCase):
    """Coverage rules must never be filed under another section and so go unquoted."""

    BODY = ["Members must be 18 or older."] * 60

    def test_a_contents_menu_is_not_a_set_of_headings(self):
        zones = sections.zones(["Coding Document history", "References", "Overview Clinical criteria", *self.BODY])
        self.assertEqual(set(zones), {"criteria"})

    def test_a_disclaimer_at_the_top_does_not_swallow_the_policy(self):
        self.assertEqual(set(sections.zones(["Disclaimer Refer to your plan.", *self.BODY])), {"criteria"})

    def test_rules_under_an_unknown_heading_end_the_description(self):
        zones = sections.zones(["Description This policy is about care.", "Some history.", "Rules For Care Surgery is considered medically necessary when:", *self.BODY])
        self.assertEqual(zones[:4], ["background", "background", "criteria", "criteria"])

    def test_code_table_without_a_heading(self):
        table = ["0NQN4ZZ Repair Left Zygomatic Bone", "Percutaneous Endoscopic Approach"] * 6
        self.assertNotIn("criteria", sections.zones(["Surgery is covered."] + table)[3:-2])


class Pairing(unittest.TestCase):
    def test_unrelated_text_is_not_shown_as_a_replacement(self):
        old = ["Coverage Rationale Surgery is covered.", "Requests for members under eighteen are reviewed individually by two clinicians.", "End."]
        new = ["Coverage Rationale Surgery is covered.", "Electrolysis of donor skin sites before vaginoplasty needs prior authorization first.", "End."]
        edits = diff.compare(old, new)["edits"]
        self.assertEqual(len(edits), 2)
        for edit in edits:
            self.assertFalse(_said(edit, "-") and _said(edit, "+"))

    def test_plain_words_are_in_both_copies(self):
        old = ["Coverage Rationale Surgery may be covered for adults who bring one letter, after six months, when requested."]
        new = ["Coverage Rationale Surgery is covered for adults who bring two letters, after twelve months, when requested."]
        for edit in diff.compare(old, new)["edits"]:
            for word in _said(edit, "=").split():
                self.assertIn(word, old[0])
                self.assertIn(word, new[0])

    def test_neighboring_edits_share_one_excerpt(self):
        old = ["Coverage Rationale Letters from one clinician written within the last six months are required."]
        new = ["Coverage Rationale Letters from two clinicians written within the last twelve months are required."]
        found = diff.compare(old, new)
        self.assertEqual((found["counts"]["criteria"], len(found["edits"]), found["edits"][0]["edits"]), (2, 1, 2))

    def test_a_change_inside_a_moved_passage_is_found(self):
        a, c = "Voice therapy is covered for twelve sessions each year.", "Facial surgery is reviewed case by case by the plan."
        b = "Hair removal is covered before genital surgery when a surgeon asks for it in {} writing."
        found = diff.compare([a, b.format("her own"), c], [a, c, b.format("no particular")])
        self.assertIn("particular", json.dumps(found["edits"]))
        self.assertNotIn("surgeon asks for it", " ".join(_said(e, "-") + _said(e, "+") for e in found["edits"]))


class Sentences(unittest.TestCase):
    def test_reflowed_text_has_same_fingerprint(self):
        one = "Surgery is covered when the member\nis 18 years or older. Hormones are\ncovered."
        two = "Surgery is covered when the\nmember is 18 years or older. Hormones are covered."
        self.assertEqual(
            core.fingerprint(core.sentences(one)), core.fingerprint(core.sentences(two))
        )

    def test_repeated_page_footers_are_dropped(self):
        pages = [
            [_line(40, 100, f"Body text {n} unique."), _line(40, 700, f"Page {n} of 5 Proprietary Information")]
            for n in range(1, 6)
        ]
        text = "\n".join(layout.page_text(p) for p in layout._without_running_lines(pages))
        self.assertNotIn("Proprietary", text)
        self.assertIn("Body text 3 unique.", text)


    def test_and_on_a_line_of_its_own_is_kept_on_every_page(self):
        pages = [[_line(40, 100 + 37 * n, "and"), _line(40, 300 + 40 * n, f"Rule {n} applies."), _line(40, 740, "Plan footer")] for n in range(6)]
        text = "\n".join(layout.page_text(p) for p in layout._without_running_lines(pages))
        self.assertEqual((text.count("and"), text.count("Plan footer")), (6, 0))


class Classify(unittest.TestCase):
    def test_kinds(self):
        self.assertEqual(core.classify_unit("30430 Rhinoplasty, secondary; minor revision"), "codes")
        self.assertEqual(core.classify_unit("F64.A Gender dysphoria in adolescence"), "codes")
        self.assertEqual(
            core.classify_unit("Smith J, et al. Outcomes of surgery. Plast Reconstr Surg. 2021;147(2):354."),
            "references",
        )
        self.assertEqual(core.classify_unit("Last Review 09/08/2026"), "dates")
        self.assertEqual(
            core.classify_unit("Facial feminization surgery is considered cosmetic and not medically necessary"),
            "criteria",
        )

    def test_diff_reports_wording_over_codes(self):
        old = ["Members must be 18 years of age or older for genital surgery", "30430 Rhinoplasty"]
        new = ["Members must be 19 years of age or older for genital surgery", "30435 Rhinoplasty"]
        found = diff.compare(old, new)
        self.assertEqual(found["kind"], "criteria")
        self.assertEqual(found["counts"]["codes"], 1)
        self.assertEqual((_said(found["edits"][0], "-"), _said(found["edits"][0], "+")), ("18", "19"))

    def test_no_change_is_none(self):
        self.assertIsNone(diff.compare(["a sentence here"], ["a sentence here"]))

    def test_long_quotes_are_cut(self):
        found = diff.compare(["Surgery is covered."], ["Surgery is covered.", " ".join(f"word{n}" for n in range(300))])
        self.assertLessEqual(len(_said(found["edits"][0], "+").split()), diff.MAX_QUOTED_WORDS + 4)

    def test_rewrapped_table_is_not_a_change(self):
        old = ["Alabama, Arizona, Georgia refer to the member specific benefit plan document", "Louisiana and Ohio are excluded"]
        new = ["Alabama, Arizona, Georgia refer to the member specific", "benefit plan document Louisiana and Ohio are excluded"]
        self.assertIsNone(diff.compare(old, new))

    def test_hyphenation_and_bullets_are_not_changes(self):
        old = ["Reviewed on a case-by-case basis", "\u2022 Brow lift", "salpingo- oophorectomy is covered"]
        new = ["Reviewed on a case-bycase basis", "Brow lift\u2022", "salpingooophorectomy is covered"]
        self.assertIsNone(diff.compare(old, new))

    def test_one_word_that_flips_a_rule_is_found(self):
        old = ["Coverage Rationale Reversal of surgery is considered medically necessary when criteria are met."]
        new = ["Coverage Rationale Reversal of surgery is not considered medically necessary when criteria are met."]
        edit = diff.compare(old, new)["edits"][0]
        self.assertEqual((_said(edit, "-"), _said(edit, "+")), ("", "not"))

    def test_moved_passage_is_not_a_change(self):
        a = "Hair removal is covered before genital surgery."
        b = "Voice therapy is covered for twelve sessions."
        c = "Facial surgery is reviewed case by case."
        self.assertIsNone(diff.compare([a, b, c], [b, c, a]))

    def test_list_markers_and_moved_connectives_are_not_changes(self):
        old = ["o Persistent gender dysphoria OR", "o Capacity to consent to treatment", "vi. Age of majority"]
        new = ["Persistent gender dysphoria", "OR Capacity to consent to treatment", "Age of majority"]
        self.assertIsNone(diff.compare(old, new))

    def test_a_changed_connective_is_still_found(self):
        old = ["Coverage Rationale Letters from a surgeon or a physician are required before surgery."]
        new = ["Coverage Rationale Letters from a surgeon and a physician are required before surgery."]
        edit = diff.compare(old, new)["edits"][0]
        self.assertEqual((_said(edit, "-"), _said(edit, "+")), ("or", "and"))

    def test_document_stamp_is_a_date_edit_but_a_number_is_not(self):
        stamp = diff.compare(["Surgery is covered 7.01.557_PBC (09-12-2023) for adults."],
                             ["Surgery is covered 7.01.557_PBC (02-13-2024) for adults."])
        self.assertEqual((stamp["kind"], stamp["counts"]["criteria"]), ("dates", 0))
        months = diff.compare(["Requires 12 months of hormone therapy."], ["Requires 6 months of hormone therapy."])
        self.assertEqual(months["kind"], "criteria")

    def test_nearby_edits_read_as_one(self):
        found = diff.compare(["Individual is 18 years of age or older for surgery."],
                             ["Individual is aged 18 years or older for surgery."])
        self.assertEqual(found["counts"]["criteria"], 1)
        self.assertEqual((_said(found["edits"][0], "-"), _said(found["edits"][0], "+")), ("18 years of age", "aged 18 years"))

    def test_mixed_document_only_quotes_edits_near_the_topic(self):
        filler = ["Unrelated criterion number %d for prostate cancer applies here." % n for n in range(40)]
        old = ["Leuprolide is covered for prostate cancer for 6 months."] + filler + ["For gender dysphoria, approval lasts 12 months."]
        new = ["Leuprolide is covered for prostate cancer for 9 months."] + filler + ["For gender dysphoria, approval lasts 6 months."]
        found = diff.compare(old, new, mixed=True)
        self.assertEqual((found["counts"]["criteria"], found["counts"]["other"]), (1, 1))
        self.assertEqual(len(found["edits"]), 1)
        self.assertIn("gender dysphoria", _said(found["edits"][0], "="))
        self.assertEqual(diff.compare(old, new)["counts"]["criteria"], 2)

    def test_deletion_context_does_not_repeat_the_deleted_words(self):
        old = ["Coverage Rationale Surgery is covered.", "Reversal is considered investigational in all cases.", "Hair removal is covered."]
        new = [old[0], old[2]]
        edit = diff.compare(old, new)["edits"][0]
        self.assertIn("investigational", _said(edit, "-"))
        self.assertNotIn("investigational", _said(edit, "="))
        self.assertIn("Hair removal", _said(edit, "="))

    def test_contents_page_dots_are_ignored(self):
        one = core.sentences("Coverage Rationale ............................ 2 Surgery is covered.")
        two = core.sentences("Coverage Rationale ................................. 3 Surgery is covered.")
        self.assertEqual(core.fingerprint(one), core.fingerprint(two))

    def test_dot_leaders_do_not_eat_a_date(self):
        units = core.sentences("Effective Date .................... 9/15/2026 Next Review Date .............. 1/15/2027")
        self.assertEqual(core.extract_meta(" ".join(units))["effective"], "9/15/2026")


class Versions(unittest.TestCase):
    def test_replayed_old_copy_is_not_a_change(self):
        snaps = [{"fingerprint": f, "ts": str(i), "meta": {}} for i, f in enumerate("ABABCB")]
        self.assertEqual([s["fingerprint"] for s in cli.distinct_versions(snaps)], ["A", "B", "C"])

    def test_pdf_captures_are_one_per_distinct_file(self):
        rows = [["20240101", "d1", "application/pdf"], ["20240201", "d1", "application/pdf"], ["20240301", "d2", "application/pdf"]]
        self.assertEqual(net.pick_captures(rows, 12), ["20240101", "20240301"])

    def test_html_captures_are_one_per_month(self):
        rows = [["20240101", "a", "text/html"], ["20240115", "b", "text/html"], ["20240201", "c", "text/html"]]
        self.assertEqual(net.pick_captures(rows, 12), ["20240101", "20240201"])

    def test_boilerplate_is_not_coverage_wording(self):
        self.assertEqual(core.classify_unit("State Information California Colorado Copyright Aetna Inc."), "dates")


class Sections(unittest.TestCase):
    def test_headings_switch_sections(self):
        units = ["Coverage Rationale Surgery is covered.", "A criterion.", "Clinical Evidence A study found.",
                 "More study text.", "REFERENCES 1.", "Policy History/Revision Information Date 1/1/2026"]
        self.assertEqual(sections.zones(units),
                         ["criteria", "criteria", "background", "background", "references", "history"])

    def test_unknown_headings_stay_criteria(self):
        self.assertEqual(set(sections.zones(["Strange Heading Text here.", "More text."])), {"criteria"})

    def test_remark_is_not_a_heading(self):
        self.assertEqual(sections.zones(["Coding update:", "Policy is reviewed yearly."]), ["criteria"] * 2)

    def test_title_quoted_in_references_does_not_reopen_criteria(self):
        units = ["References 1.", "Policy Statement 18c.", "Medical Necessity Statement:"]
        self.assertEqual(sections.zones(units), ["references"] * 3)

    def test_lettered_list_is_not_a_reference_list(self):
        units = ["Not Medically Necessary:"] + [f"Procedure {c}." for c in "ABCDEFGH"]
        self.assertEqual(set(sections.zones(units)), {"criteria"})

    def test_unheaded_reference_list_is_found(self):
        units = ["A criterion."] + ["Arch Sex Behav. 1996;25(5):515-525."] * 6
        self.assertEqual(sections.zones(units)[-1], "references")

    def test_background_edit_is_not_coverage_wording(self):
        old = ["Coverage Rationale Surgery is covered for adults.", "Clinical Evidence One study of forty patients found benefit."]
        new = ["Coverage Rationale Surgery is covered for adults.", "Clinical Evidence A newer trial of ninety patients found mixed results overall."]
        self.assertEqual(diff.compare(old, new)["kind"], "background")

    def test_insurer_revision_note_is_captured(self):
        old = ["Coverage Rationale Surgery is covered.", "Policy History Date 1/1/2025 Created."]
        new = old + ["Removed the case-by-case review for members under eighteen years."]
        self.assertIn("case-by-case", diff.compare(old, new)["notes"][0])


class PrintedDates(unittest.TestCase):
    def test_parse_house_styles(self):
        self.assertEqual(core.parse_date("October 1, 2026"), (2026, 10, 1))
        self.assertEqual(core.parse_date("Nov. 1, 2026"), (2026, 11, 1))
        self.assertEqual(core.parse_date("9/15/2026"), (2026, 9, 15))
        self.assertEqual(core.parse_date("11/1/26"), (2026, 11, 1))
        self.assertEqual(core.parse_date("11/2026"), (2026, 11, 0))
        self.assertIsNone(core.parse_date(None))
        self.assertIsNone(core.parse_date("soon"))

    def test_unchanged_effective_date_falls_back_to_review_date(self):
        before = {"effective": "05/14/2002", "last_review": "09/18/2024"}
        after = {"effective": "05/14/2002", "last_review": "02/13/2025"}
        self.assertEqual(core.version_date(before, after), ("last reviewed", "02/13/2025"))

    def test_changed_effective_date_is_used(self):
        before = {"effective": "August 1, 2025", "last_review": None}
        after = {"effective": "July 1, 2026", "last_review": None}
        self.assertEqual(core.version_date(before, after), ("effective", "July 1, 2026"))

    def test_no_printed_date_is_none(self):
        empty = {"effective": None, "last_review": None}
        self.assertIsNone(core.version_date(empty, empty))

    def test_old_version_captured_late_is_dropped(self):
        def snap(fp, effective):
            return {"fingerprint": fp, "meta": {"effective": effective, "last_review": None}}
        snaps = [snap("A", "1/1/2025"), snap("B", "7/1/2026"), snap("C", "8/1/2025"), snap("D", "11/1/2026")]
        self.assertEqual([s["fingerprint"] for s in cli.distinct_versions(snaps)], ["A", "B", "D"])


class Guard(unittest.TestCase):
    def test_error_page_is_not_a_policy(self):
        ok, why = core.looks_like_policy("<html>Page not found</html>")
        self.assertFalse(ok)
        self.assertIn("characters", why)

    def test_off_topic_page_is_not_a_policy(self):
        self.assertFalse(core.looks_like_policy("Welcome to our provider portal. " * 200)[0])

    def test_large_shrink_is_suspect(self):
        self.assertTrue(core.looks_like_policy(POLICY)[0])
        self.assertFalse(core.looks_like_policy(POLICY, previous_length=len(POLICY) * 5)[0])


class Meta(unittest.TestCase):
    def test_dates_in_house_styles(self):
        self.assertEqual(core.extract_meta("Effective Date: October 1, 2026")["effective"], "October 1, 2026")
        cigna = core.extract_meta("Effective Date .................... 9/15/2026 Next Review Date .............. 1/15/2027")
        self.assertEqual((cigna["effective"], cigna["next_review"]), ("9/15/2026", "1/15/2027"))
        premera = core.extract_meta("Effective Date: Nov. 1, 2026 RELATED MEDICAL POLICIES: Last Revised: Oct. 12, 2026")
        self.assertEqual((premera["effective"], premera["last_review"]), ("Nov. 1, 2026", "Oct. 12, 2026"))

    def test_two_labels_then_two_values(self):
        anthem = core.extract_meta("Status: Revised Publish Date: Last Review Date: 01/04/2023 11/10/2022 Description")
        self.assertEqual((anthem["effective"], anthem["last_review"]), ("01/04/2023", "11/10/2022"))

    def test_original_date_is_not_reported_as_effective(self):
        text = "Original Policy Date: Section: June 28, 2013 7.0 Surgery Effective Date: Page: April 1, 2024"
        self.assertEqual(core.extract_meta(text)["effective"], "April 1, 2024")

    def test_dates_deep_in_the_body_are_ignored(self):
        text = "Gender policy. " + "x " * 800 + "Effective 10/1/2021 policy revised."
        self.assertIsNone(core.extract_meta(text)["effective"])

    def test_aetna_footer_history(self):
        text = "y " * 900 + "Policy History Last Review 09/08/2026 Effective: 05/14/2002 Next Review: 07/08/2027"
        meta = core.extract_meta(text)
        self.assertEqual((meta["last_review"], meta["next_review"]), ("09/08/2026", "07/08/2027"))

    def test_missing_date_is_none_and_renders_as_not_found(self):
        meta = core.extract_meta("This policy has no dates.")
        self.assertIsNone(meta["effective"])
        self.assertIn("not found", site._printed(meta["effective"]))


def _change(key, seen="20260302120000", version_date=None, criteria=1):
    edits = [{"row": "", "edits": 1, "parts": [["=", "Surgery is"], ["-", "covered"], ["+", "not <covered>"], ["=", "when"]]}] * criteria
    return {
        "key": key, "id": "plan-a", "insurer": "Plan A", "title": "Surgery & care", "url": "https://example.org/p.pdf",
        "seen_ts": seen, "previous_ts": "20250101120000", "origin": "archive", "version_date": version_date,
        "meta_before": {"effective": None}, "meta_after": {"effective": None}, "kind": "criteria",
        "counts": {"criteria": criteria, "background": 0, "codes": 2, "references": 0, "dates": 0},
        "edits": edits, "notes": [],
    }


class Ledger(unittest.TestCase):
    def test_published_entries_are_never_replaced(self):
        published = _change("plan-a-20260302")
        recomputed = {**_change("plan-a-20260302"), "kind": "codes"}
        merged, fresh = cli.merge_ledger([published], [recomputed, _change("plan-a-20260501", "20260501120000")])
        self.assertEqual(fresh, ["plan-a-20260501"])
        self.assertEqual([c["kind"] for c in merged if c["key"] == "plan-a-20260302"], ["criteria"])

    def test_lost_store_keeps_the_ledger(self):
        merged, fresh = cli.merge_ledger([_change("plan-a-20260302")], [])
        self.assertEqual((len(merged), fresh), (1, []))

    def test_newest_first_by_printed_date(self):
        old = _change("a", "20261201120000", ["effective", "1/1/2025"])
        new = _change("b", "20260101120000", ["effective", "July 1, 2026"])
        self.assertEqual([c["key"] for c in cli.merge_ledger([old], [new])[0]], ["b", "a"])


class Html(unittest.TestCase):
    def test_text_kept_in_an_attribute_is_not_read_twice(self):
        body = b'''<div data-x='{"t":"<p>Criteria</p>"}' id="a"><p>Criteria apply.</p></div>'''
        self.assertEqual(core.html_to_text(body).split(), ["Criteria", "apply."])


class Timeline(unittest.TestCase):
    def test_dots_close_in_time_do_not_cover_each_other(self):
        self.assertEqual(site._lanes([10, 11, 12, 30, 31]), [0, 1, 2, 0, 1])

    def test_company_groups_plans_and_shortens(self):
        self.assertEqual(site._company("Centene (Superior HealthPlan)"), "Centene")
        self.assertEqual(site._company("Blue Cross and Blue Shield of Kansas"), "BCBS of Kansas")


class Trim(unittest.TestCase):
    def test_site_menus_are_cut_away(self):
        source = {"start": r"Policy 12", "end": r"About us"}
        self.assertEqual(cli.trim(source, "Menu Plans Policy 12 Criteria. About us Careers"), "Policy 12 Criteria. ")

    def test_missing_markers_leave_the_text_alone(self):
        source = {"start": r"Policy 99", "end": r"Nowhere"}
        self.assertEqual(cli.trim(source, "Menu Policy 12"), "Menu Policy 12")


class Names(unittest.TestCase):
    def test_named_clinicians_are_not_republished(self):
        old = ["Subject matter expert: Jane Q. Doe, MD, Gender Clinic."]
        new = ["Subject matter expert: Jane Q. Doe, MD, Gender Clinic; Pat deRoe, PhD, Surgery."]
        result = json.dumps(diff.compare(old, new))
        self.assertIn(diff.NAME_REMOVED, result)
        for name in ("Jane", "Doe", "Pat", "deRoe"):
            self.assertNotIn(name, result)

    def test_lists_of_states_are_not_names(self):
        words = "Applies in CA, CO, DC, MD, NY and WA only."
        self.assertEqual(diff.Words([words]).text(0, 99), words)

    def test_credentials_in_criteria_are_kept(self):
        words = "a letter from a psychologist, PhD or MD, is required"
        self.assertEqual(diff.Words([words]).text(0, 99), words)


class Cuts(unittest.TestCase):
    def test_a_big_cut_is_held_once_then_believed(self):
        from unittest import mock
        body = lambda n: ("<p>" + " ".join(f"Gender dysphoria criterion {i} applies." for i in range(n)) + "</p>").encode()
        with mock.patch.object(cli, "STATE", Path(tempfile.mkdtemp())):
            read = lambda b, ts: cli.ingest({"id": "x"}, b, "text/html", ts, "live")[0]
            self.assertTrue(read(body(400), "20260101000000"))
            self.assertFalse(read(body(80), "20260102000000"))
            self.assertFalse(read(body(90), "20260103000000"))  # a different short text: not confirmed
            self.assertTrue(read(body(90), "20260104000000"))
            self.assertFalse(read(b"<p>Page not found</p>", "20260105000000"))
            self.assertFalse(read(b"<p>Page not found</p>", "20260106000000"))


class Health(unittest.TestCase):
    NOW = dt.datetime(2026, 12, 17, 12, tzinfo=dt.timezone.utc)

    def test_recent_read_is_healthy(self):
        self.assertEqual(cli.stale([{"id": "a", "last_ok_ts": "20261216120000"}], self.NOW, 3), [])

    def test_old_read_and_never_read_are_reported(self):
        policies = [{"id": "a", "last_ok_ts": "20261201120000", "check": {"detail": "HTTP 404"}}, {"id": "b"}]
        late = dict(cli.stale(policies, self.NOW, 3))
        self.assertIn("HTTP 404", late["a"])
        self.assertIn("never", late["b"])


class Site(unittest.TestCase):
    NOW = dt.datetime(2026, 12, 17, 12, tzinfo=dt.timezone.utc)
    POLICY = {"id": "plan-a", "insurer": "Plan A", "title": "Surgery & care", "url": "https://example.org/p.pdf",
              "meta": {"effective": None}, "last_ok_ts": "20261201120000", "check": {"detail": "HTTP 404"}}

    def build(self, changes, reviews=None, config=None):
        folder = Path(tempfile.mkdtemp())
        site.write(folder, [self.POLICY], changes, reviews or {}, config or {}, self.NOW)
        return folder

    def test_every_internal_link_resolves(self):
        import re
        out = self.build([_change("plan-a-20260302")], {"plan-a-20260302": {"summary": "S", "checked": "2026-12-17"}})
        for page in out.rglob("*.html"):
            if page.name == "404.html":
                continue
            for href in re.findall(r'(?:href|src)="([^"#]+)', page.read_text()):
                if href.startswith(("http", "mailto")):
                    continue
                target = (page.parent / href).resolve()
                self.assertTrue((target / "index.html").exists() or target.is_file(), f"{page}: {href}")

    def test_policy_text_is_escaped(self):
        page = (self.build([_change("plan-a-20260302")]) / "changes/plan-a-20260302/index.html").read_text()
        self.assertIn("not &lt;covered&gt;", page)
        self.assertIn("Surgery &amp; care", page)

    def test_unread_policy_is_flagged_not_shown_as_current(self):
        out = self.build([])
        self.assertIn("Not read since Dec 1, 2026: HTTP 404", (out / "policies/index.html").read_text())
        self.assertIn("could not be read", (out / "index.html").read_text())

    def test_no_changes_says_so(self):
        self.assertIn("No change has been recorded", (self.build([]) / "policies/plan-a/index.html").read_text())

    def test_unchecked_change_is_labeled(self):
        page = (self.build([_change("plan-a-20260302")]) / "changes/plan-a-20260302/index.html").read_text()
        self.assertIn("not checked further", page)

    def test_only_a_person_review_says_a_person_read_it(self):
        key = "plan-a-20260302"
        def page(by):
            review = {key: {"summary": "S", "checked": "2026-12-17", "by": by}}
            return (self.build([_change(key)], review) / f"changes/{key}/index.html").read_text()
        self.assertIn("not yet read by a person", page("ai"))
        self.assertNotIn("Read by a person against both copies", page("ai"))
        self.assertIn("Read by a person against both copies", page("person"))

    def test_copies_far_apart_are_not_given_one_date(self):
        far = _change("plan-a-20260302", version_date=["effective", "Feb. 1, 2026"])  # copies 14 months apart
        out = self.build([far])
        for page in ("index.html", "changes/index.html", "changes/plan-a-20260302/index.html"):
            self.assertIn("Between January 2025 and March 2026", (out / page).read_text())
        near = {**far, "previous_ts": "20260101120000"}
        self.assertIn("Effective Feb. 1, 2026", (self.build([near]) / "changes/index.html").read_text())

    def test_search_covers_the_quoted_text(self):
        index = json.loads((self.build([_change("plan-a-20260302")]) / "search.json").read_text())
        self.assertIn("surgery is covered not <covered> when", index["plan-a-20260302"])

    def test_policy_page_says_where_its_history_starts(self):
        folder = Path(tempfile.mkdtemp())
        policy = {**self.POLICY, "first_ts": "20250101120000", "first_meta": {"effective": "Jan. 1, 2025"}}
        site.write(folder, [policy], [], {}, {}, self.NOW)
        page = (folder / "policies/plan-a/index.html").read_text()
        self.assertIn("oldest copy this site has is from Jan 1, 2025, marked effective Jan. 1, 2025", page)

    def test_front_page_finds_an_insurer_without_a_script(self):
        home = (self.build([_change("plan-a-20260302")]) / "index.html").read_text()
        self.assertIn('data-find="plan a surgery care"', home)
        self.assertLess(home.index("Find your insurer"), home.index("Latest changes"))
        self.assertNotIn("tl-rows", home)

    def test_what_people_type_finds_the_insurer(self):
        words = site._find_words("BCBS of Michigan", ["Blue Cross Blue Shield of Michigan"]).split()
        for typed in ("bcbs", "bluecross", "blue", "bcbsm", "michigan"):
            self.assertIn(typed, words)
        self.assertEqual(set(site._ALIASES) - {site._company(p["insurer"]) for p in json.loads(Path("sources.json").read_text())}, set())

    def test_plan_type_comes_only_from_the_name(self):
        kind = lambda insurer, title: site.plan_type({"insurer": insurer, "title": title})
        self.assertEqual(kind("UnitedHealthcare", "Gender Dysphoria Treatment (Community Plan)"), "Medicaid")
        self.assertEqual(kind("Excellus", "Surgery, Commercial and Medicare Advantage"), "Medicare Advantage and Commercial")
        self.assertEqual(kind("Aetna", "Gender Affirming Surgery"), "")

    def test_insurer_note_leads_only_when_whole(self):
        note = lambda text: site.whole_notes({"notes": [text]})
        whole = "Added language to indicate this policy does not apply to the state of Idaho"
        self.assertEqual(note(whole), [whole])
        self.assertEqual(note("07/01/2026 | " + whole + " Supporting Information"), [whole])
        self.assertEqual(note("Focused Review | No clinical policy statement changes. | 9/15/2026"), ["No clinical policy statement changes."])
        for scrap in ("Reviews, Revisions, and Approvals | Revision Date | Approval Date",
                      "Added language, unless one of the following applies:",
                      "Removed the histrelin criteria for Central Precocious Puberty",
                      "Archived previous policy version BIP185.V and others"):
            self.assertEqual(note(scrap), [], scrap)

    def test_does_not_apply_is_explained_only_when_added(self):
        change = _change("plan-a-20260302")
        says = lambda mark: site.says_not_applicable({**change, "notes": [], "edits": [
            {"row": "", "edits": 1, "parts": [[mark, "This policy does not apply to Idaho."]]}]})
        self.assertTrue(says("+"))
        self.assertFalse(says("-"))
        self.assertFalse(says("="))
        lifted = {**change, "edits": [], "notes": ["Removed language indicating this policy does not apply to the state of Colorado"]}
        self.assertFalse(site.says_not_applicable(lifted))

    def test_a_change_is_filed_by_what_its_changed_words_name(self):
        change = {"id": "x", "edits": [{"row": "", "parts": [["=", "surgery"], ["+", "12 months of hormone therapy"]]}]}
        self.assertEqual(site.mentions(change), ["hormones"])
        self.assertEqual(site.topics(change), ["surgery", "hormones"])
        self.assertEqual(site.mentions({"edits": [{"parts": [["+", "histrelin implant"]]}]}), ["hormones"])

    def test_every_page_about_a_policy_says_what_to_do_next(self):
        out = self.build([_change("plan-a-20260302")])
        for page in ("changes/plan-a-20260302/index.html", "policies/plan-a/index.html"):
            self.assertIn("A policy is not your plan", (out / page).read_text())

    def test_search_words_stay_out_of_the_address(self):
        self.assertIn('name !== "q"', (site.ASSETS / "filter.js").read_text())
        self.assertNotIn("location", (site.ASSETS / "find.js").read_text())

    def test_csv_columns_match_the_dictionary(self):
        import csv
        out = self.build([_change("plan-a-20260302")], config={"site_url": "https://example.org"})
        rows = list(csv.reader((out / "data/changes.csv").read_text().splitlines()))
        self.assertEqual(len(rows[0]), len(rows[1]))
        row = dict(zip(*rows))
        self.assertEqual(row["page"], "https://example.org/changes/plan-a-20260302/")
        self.assertEqual(row["long_gap"], "yes")

    def test_site_names_the_project_and_how_to_reach_it(self):
        page = lambda config: (self.build([], config=config) / "about/index.html").read_text()
        self.assertIn("contact address will be listed here before", page({}))
        self.assertNotIn(">Contact</a>", page({}))
        reachable = page({"contact_url": "mailto:hello@example.org"})
        self.assertIn('<a href="mailto:hello@example.org">contact the project</a> (hello@example.org)', reachable)
        self.assertIn(">Contact</a>", reachable)

    def test_feed_is_well_formed_and_sitemap_needs_an_address(self):
        import xml.etree.ElementTree as ET
        out = self.build([_change("plan-a-20260302")])
        self.assertEqual(len(ET.parse(out / "feed.xml").getroot().findall("{http://www.w3.org/2005/Atom}entry")), 1)
        self.assertFalse((out / "sitemap.xml").exists())
        out = self.build([_change("plan-a-20260302")], config={"site_url": "https://example.org"})
        ET.parse(out / "sitemap.xml")
        self.assertIn("https://example.org/changes/plan-a-20260302/", (out / "feed.xml").read_text())

    def test_no_third_party_requests(self):
        import re
        out = self.build([_change("plan-a-20260302")])
        for page in out.rglob("*.html"):
            loads = re.findall(r'<(?:script|link|img|iframe)[^>]+(?:src|href)="(https?:[^"]+)', page.read_text())
            self.assertEqual(loads, [], page)


def _feature_change(parts, **extra):
    base = {"key": "x-20260101", "id": "x", "insurer": "Example", "title": "Policy", "url": "https://example.org/p.pdf",
            "seen_ts": "20260301000000", "previous_ts": "20260101000000", "origin": "live", "version_date": None,
            "meta_before": {"effective": "01/01/2025"}, "meta_after": {"effective": "03/01/2026", "last_review": "02/15/2026"},
            "kind": "criteria", "counts": {"criteria": 1}, "edits": [{"parts": parts, "edits": 1}], "notes": []}
    return {**base, **extra}


class Features(unittest.TestCase):
    def test_labels_come_from_changed_words_only(self):
        change = _feature_change([["=", "Members under age 18 in Colorado"], ["+", "need a letter from a mental health professional"]])
        self.assertEqual([s for s, _ in site.mention_labels(change)], ["letters"])

    def test_labels_name_states_and_care(self):
        change = _feature_change([["-", "In Oregon and Utah, members under 18 may have a mastectomy"]])
        labels = dict(site.mention_labels(change))
        self.assertEqual(labels["state"], "Oregon and Utah")
        self.assertEqual(labels["age"], "age or minors")
        self.assertIn("top-surgery", labels)

    def test_many_states_are_counted(self):
        change = _feature_change([["+", "Ohio Iowa Texas Utah"]])
        self.assertEqual(dict(site.mention_labels(change))["state"], "4 states")

    def test_everyday_words_find_printed_words(self):
        index = site.search_index([_feature_change([["+", "subcutaneous mastectomy"], ["-", "leuprolide"]])], {})
        text = index["x-20260101"]
        self.assertIn("top surgery", text)
        self.assertIn("puberty blockers", text)
        self.assertNotIn("bottom surgery", text)

    def test_citation_cites_copies(self):
        lines = site.change_citation(_feature_change([["+", "x"]]))
        self.assertIn('Example. "Policy." Version effective 03/01/2026, last reviewed 02/15/2026.', lines[0])
        self.assertIn("https://example.org/p.pdf", lines[1])
        self.assertIn("web.archive.org/web/20260101000000/", lines[2])

    def test_versions_leave_gaps_unknown(self):
        policy = {"first_ts": "20251201000000", "last_ok_ts": "20260401000000", "meta": {}, "url": "u"}
        rows = site.version_rows(policy, [_feature_change([["+", "x"]])])
        self.assertEqual([(r["kind"], r["from"][:8], r["to"][:8]) for r in rows], [
            ("version", "20251201", "20260101"), ("gap", "20260101", "20260301"), ("version", "20260301", "20260401")])

    def test_versions_without_changes(self):
        policy = {"first_ts": "20251201000000", "last_ok_ts": "20260401000000", "meta": {"effective": "1/1/2025"}, "url": "u"}
        self.assertEqual([r["kind"] for r in site.version_rows(policy, [])], ["version"])


if __name__ == "__main__":
    unittest.main()
