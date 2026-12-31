"""Focused checks for public contact and release-facing terminology."""

from __future__ import annotations

import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PUBLIC_EMAIL = "mailing.scdlds@ifre.org.in"
EMAIL_PATTERN = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def test_public_copy_contains_only_the_approved_contact_email() -> None:
    public_copy = "\n".join(
        read(path)
        for path in (
            "index.html",
            "src/main.ts",
            "src/pages/archive.ts",
            "src/pages/forecast.ts",
            "src/pages/global.ts",
            "src/pages/outlook.ts",
            "src/pages/team.ts",
            "public/meeting.html",
        )
    )
    assert set(EMAIL_PATTERN.findall(public_copy)) == {PUBLIC_EMAIL}


def test_shared_footer_has_mail_and_institutional_links() -> None:
    shell = read("src/main.ts")
    assert f'href="mailto:{PUBLIC_EMAIL}"' in shell
    assert "https://scdlds.ashoka.edu.in/" in shell
    assert "Update schedule" not in shell
    assert "Limitations & contact" in shell
    footer = shell.split('<footer class="site-footer"', 1)[1].split("</footer>", 1)[0]
    assert 'src="./brand/vachani-school.webp"' in footer
    assert 'alt="Vachani School of Advanced Computing, Ashoka University"' in footer
    assert (ROOT / "public/brand/vachani-school.webp").is_file()


def test_dated_global_demo_copy_is_consistent() -> None:
    copy = "\n".join(
        read(path)
        for path in (
            "index.html",
            "README.md",
            "src/pages/global.ts",
        )
    )
    assert "global beta" not in copy.casefold()
    assert "dated global demo" in copy.casefold()
    assert f'href="mailto:{PUBLIC_EMAIL}"' in read("src/pages/global.ts")


def test_navigation_does_not_use_lab_branding() -> None:
    shell = read("src/main.ts")
    assert "S2S Lab" not in shell
    assert 'data-route="models"' not in shell


def test_header_uses_the_official_scdlds_lockup() -> None:
    shell = read("src/main.ts")
    assert 'class="institution-brand"' in shell
    assert 'class="institution-brand__ashoka"' in shell
    assert 'class="institution-brand__centre"' in shell
    assert shell.count('./brand/scdlds-centre.png') == 1
    assert shell.count('./brand/ashoka-university.png') == 1
    assert "institution-brand__badge" not in shell
    assert "institution-brand__divider" not in shell
    assert "Go to the latest India forecast — Safexpress Centre for Data, Learning and Decision Sciences, Ashoka University" in shell
    assert './brand/s2s-research-mark.svg' not in shell
    assert "Loading latest issue" in shell


def test_primary_navigation_is_india_focused() -> None:
    shell = read("src/main.ts")
    assert 'data-route="india"' in shell
    assert 'data-route="archive"' in shell
    assert 'data-route="briefing"' in shell
    assert 'data-route="team"' in shell
    assert 'data-route="forecast"' not in shell
    assert 'data-route="outlook"' not in shell
    assert "?view=global" not in shell


def test_custom_domain_and_presentation_are_published() -> None:
    assert read("public/CNAME").strip() == "s2s.scdlds.com"
    presentation = read("presentation.html")
    assert "FuXi Extremes · Implementation Presentation" in presentation
    assert 'href="./?source=ifs&issue=20260926#india"' in presentation


def test_archive_exposes_an_exact_initialization_date_filter() -> None:
    archive = read("src/pages/archive.ts")
    assert 'id="archive-date-filter"' in archive
    assert '<option value="all">All dates</option>' in archive
    assert "issue.initialization === dateFilter.value" in archive
    assert "refreshDateOptions();" in archive


def test_member_count_is_not_promoted_in_the_public_interface() -> None:
    forecast = read("src/pages/forecast.ts")
    archive = read("src/pages/archive.ts")
    briefing = read("src/pages/briefing.ts")
    assert "${forecast.issue.members} members" not in forecast
    assert "member ensemble mean" not in forecast
    assert "Current 100-member proxy" not in forecast
    assert "${issue.members} members" not in archive
    assert "FEATURED_REPORT.ensemble" not in briefing


def test_main_forecast_links_target_the_catalog_current_issue() -> None:
    forecast = read("src/pages/forecast.ts")
    archive = read("src/pages/archive.ts")
    assert 'currentForecast(index)' in forecast
    assert 'href="${currentForecastLink}"' in forecast
    assert 'issueUrl(currentSelection.source, currentSelection.issue, activeDomain?.id)' in archive
    assert 'href="${currentHref}"' in archive


def test_featured_report_link_targets_a_valid_public_pdf() -> None:
    shell = read("src/main.ts")
    briefing = read("src/pages/briefing.ts")
    report_metadata = read("src/lib/reports.ts")
    report_path = "reports/s2s-summary-india-2026-12-30.pdf"
    cover_path = "reports/s2s-summary-india-2026-12-30-cover.png"
    report = ROOT / "public" / report_path
    cover = ROOT / "public" / cover_path
    assert f'href: "./{report_path}"' in report_metadata
    assert f'cover: "./{cover_path}"' in report_metadata
    assert 'href="${FEATURED_REPORT.href}"' in briefing
    assert 'src="${FEATURED_REPORT.href}"' in briefing
    assert 'type="application/pdf"' in briefing
    assert 'href="${FEATURED_REPORT.href}" download type="application/pdf"' in briefing
    assert 'aria-describedby="briefing-report-fallback"' in briefing
    assert "30 December 2026 (PDF, 4.3 MB)" in report_metadata
    assert report.read_bytes().startswith(b"%PDF-")
    assert cover.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")


def test_team_navigation_groups_faculty_then_researchers() -> None:
    shell = read("src/main.ts")
    team = read("src/pages/team.ts")
    assert 'href="./#briefing" data-route="briefing"' in shell
    assert 'href="./#team" data-route="team"' in shell
    faculty_in_order = (
        "Manmeet Singh",
        "Sandeep Juneja",
        "Parthasarathi Mukhopadhyay",
    )
    researchers_in_order = ("Saptarishi Dhanuka", "Ayush Raj")
    faculty_at = team.index("const FACULTY: TeamMember[]")
    researchers_at = team.index("const RESEARCHERS: TeamMember[]")
    groups_at = team.index("const TEAM_GROUPS: TeamGroup[]")
    assert faculty_at < researchers_at < groups_at

    # Each person is declared inside their own group, in the published order.
    for name in faculty_in_order:
        assert faculty_at < team.index(name) < researchers_at
    for name in researchers_in_order:
        assert researchers_at < team.index(name) < groups_at
    assert [team.index(name) for name in faculty_in_order] == sorted(
        team.index(name) for name in faculty_in_order
    )
    assert [team.index(name) for name in researchers_in_order] == sorted(
        team.index(name) for name in researchers_in_order
    )
    assert team.index('label: "Faculty"') < team.index('label: "Researchers"')

    for designation in (
        "Assistant Professor",
        "MS Thesis Researcher \u00b7 AI weather research",
        "Professor of Computer Science \u00b7 Centre Director",
        "Visiting Faculty \u00b7 Earth & Environmental Sciences",
        "Research Fellow Associate \u00b7 AI Research for Science, Weather and Forecasting",
    ):
        assert designation in team
    assert "People behind the forecast" not in team
    assert "alphabetically by surname" not in team
    assert "alphabetically by first name" not in team
    assert 'id="team-title">Research contributors</h1>' in team
    assert "Grouped by role: faculty first, then researchers." in team
    assert "mailing.scdlds@ifre.org.in" in team
    assert 'id="team-contact-title">Talk to the research team</h2>' in team
    assert 'href="mailto:${CONTACT_EMAIL}"' in team
    assert "questions about the forecast, data access, or research" in team
    assert "not an operational weather" in team
    assert "publication workflow" not in team.casefold()
    assert "website maintenance" not in team.casefold()


def test_team_page_no_longer_publishes_internal_project_roles() -> None:
    team = read("src/pages/team.ts")
    style = read("src/styles/operational.css")
    assert "projectRole" not in team
    assert "team-person-card__project-role" not in team
    assert "team-person-card__project-role" not in style
    assert "<span>Project role</span>" not in team
    for retired_role in (
        "Principal Investigator",
        "Lead Scientist",
        "Senior Scientist",
        "Lead Researcher",
    ):
        assert retired_role not in team


def test_saptarishi_research_focus_lists_the_ai_x_science_areas() -> None:
    team = read("src/pages/team.ts")
    focus = (
        "AI x Science, Earth Systems & Climate: Radar, Finetuning, "
        "Ensembling, Monsoons, S2S, Pollutants, EO Foundational Models"
    )
    assert focus in team
    assert (
        team.index('name: "Saptarishi Dhanuka"')
        < team.index(focus)
        < team.index('image: "./team/saptarishi-dhanuka.jpg"')
    )
    assert "Artificial intelligence for weather, climate" not in team


def test_briefing_is_report_only_and_keeps_the_complete_pdf() -> None:
    briefing = read("src/pages/briefing.ts")
    summary_at = briefing.index('class="briefing-feature briefing-report-summary"')
    report_at = briefing.index('class="briefing-report"')
    assert summary_at < report_at
    assert 'class="briefing-team"' not in briefing
    assert "TEAM_MEMBERS" not in briefing
    assert "People behind the forecast" not in briefing
    assert 'class="briefing-report__viewer"' in briefing
    assert 'title="Full ${FEATURED_REPORT.title} for ${FEATURED_REPORT.date}"' in briefing
    assert "Your browser cannot display embedded PDFs." in briefing
    assert "If the embedded report is unavailable," in briefing


def test_briefing_leads_with_the_issue_and_only_essential_report_facts() -> None:
    briefing = read("src/pages/briefing.ts")
    refresh = read("src/styles/operational.css")
    assert 'class="briefing-issue-date">${FEATURED_REPORT.date}</time>' in briefing
    assert '<h1 id="latest-briefing-title">${FEATURED_REPORT.title}</h1>' in briefing
    assert "Latest forecast briefing" not in briefing
    assert "<dt>Initialized</dt>" not in briefing
    assert [briefing.index(label) for label in (
        "<dt>Valid period</dt>",
        "<dt>Forecast range</dt>",
        "<dt>Document</dt>",
    )] == sorted(briefing.index(label) for label in (
        "<dt>Valid period</dt>",
        "<dt>Forecast range</dt>",
        "<dt>Document</dt>",
    ))
    assert 'aria-describedby="briefing-document-details"' in briefing
    assert "opens in a new tab" in briefing
    assert 'class="briefing-outlook"' in briefing
    assert "${FEATURED_REPORT.outlook}" in briefing
    assert "In Week 1, rainfall is forecast to be close to normal over most of mainland India, with drier than normal conditions near the southern Nicobar Islands." in read(
        "src/lib/reports.ts"
    )
    assert ".briefing-issue-date" in refresh
    assert "min-height: 48px" in refresh


def test_team_portraits_are_local_assets() -> None:
    portraits = {
        "ayush-raj.webp": b"RIFF",
        "sandeep-juneja.jpg": b"\xff\xd8\xff",
        "parthasarathi-mukhopadhyay.jpg": b"\xff\xd8\xff",
        "manmeet-singh.jpg": b"\xff\xd8\xff",
        "saptarishi-dhanuka.jpg": b"\xff\xd8\xff",
    }
    team = read("src/pages/team.ts")
    for filename, signature in portraits.items():
        assert f'./team/{filename}' in team
        assert (ROOT / "public" / "team" / filename).read_bytes().startswith(signature)


def test_plan_is_explicitly_a_historical_record() -> None:
    plan = read("PLAN.md")
    assert plan.startswith("# Historical Design Record:")
    assert "It is not the current operations\n> plan or roadmap." in plan
    assert "Historical next milestones (superseded)" in plan
