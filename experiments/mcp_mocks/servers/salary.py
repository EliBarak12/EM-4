"""Mock of the tech salary survey MCP server: same tool names, parameters and Hebrew enum values, fake numbers."""

from __future__ import annotations

import hashlib
from typing import Literal

from mcp.server.mcpserver import MCPServer

Family = Literal["Customer", "Data", "Design", "Executive", "Finance", "Hardware", "Infra", "Marketing", "Ops", "People",
                 "Product", "QA", "Sales", "Security", "Software"]
Role = Literal["Customer - Account Management / CSM", "Customer - Technical Support / Customer Engineer", "Data - BI / Data Analyst",
               "Data - Data Engineer", "Data - Data Science", "Data - Research Scientist", "Design - Product / UX/UI", "Executive - CTO",
               "Executive - other", "Hardware - Chip Design (RTL)", "Hardware - Verification", "Infra - DevOps", "Infra - IT / Sysadmin",
               "Infra - Platform / SRE", "Marketing - Growth / Performance", "Ops - Operations", "Product - Product Manager",
               "Product - Project / Program Manager", "QA - Automation", "QA - Manual", "Security - Research", "Software - AI/ML Engineer",
               "Software - Algorithms / Research", "Software - Architect", "Software - Backend", "Software - Embedded / Firmware",
               "Software - Frontend", "Software - Fullstack", "Software - General / Other", "Software - LLM / GenAI", "Software - Mobile"]
Seniority = Literal["Junior", "Mid-level", "Senior", "Staff / Principal", "Tech Lead", "Team Lead", "Group Manager / Director", "VP", "C-Level"]
Experience = Literal["פחות משנה", "1-2 שנים", "2-4 שנים", "4-7 שנים", "7-10 שנים", "10-13 שנים", "13-17 שנים", "17 שנים או יותר"]
Location = Literal["המשרד בחו״ל", "הרצליה / רעננה", "חיפה והצפון", "יקנעם", "ירושלים", "יש כמה משרדים בארץ", "נתניה והשרון",
                   "פתח תקווה / ראש העין", "ראשון לציון והשפלה", "רחובות / נס ציונה", "רמת גן / בני ברק", "תל אביב"]
Size = Literal["עד 20", "עד 100", "עד 200", "עד 400", "עד 1000", "עד 5000", "5000+"]
Metric = Literal["bonus", "equity_type", "equity_refresher", "vacation_days", "wfh_policy", "tenbis", "health_insurance", "parental_leave",
                 "referral_bonus", "ai_usage_freq", "ai_licenses", "laid_off", "job_search", "satisfaction", "daily_hours",
                 "is_global_dev_center", "founding_plans"]

FAM_BASE = {"Software": 30000, "Data": 29000, "Infra": 29500, "Security": 31000, "Hardware": 31500, "Product": 31000, "QA": 21000,
            "Design": 24000, "Customer": 19000, "Marketing": 22000, "Sales": 25000, "Ops": 18000, "People": 19000, "Finance": 22000, "Executive": 52000}
SEN = {"Junior": 0.6, "Mid-level": 0.85, "Senior": 1.1, "Staff / Principal": 1.35, "Tech Lead": 1.25, "Team Lead": 1.3,
       "Group Manager / Director": 1.55, "VP": 1.9, "C-Level": 2.2}
IMPORTANCE = ["role", "family", "seniority", "experience", "manager", "company_type", "company_size", "location", "company_public", "gender"]
SMALL = {("Software - LLM / GenAI", "ירושלים"), ("Hardware - Verification", "חיפה והצפון")}


def _n(f: dict) -> int:
    h = int(hashlib.md5(repr(sorted(f.items())).encode()).hexdigest(), 16)
    return 15 + h % 400 - 30 * len(f) if f else 8123


def _relax(f: dict) -> tuple[dict, list[str]]:
    f = {k: v for k, v in f.items() if v}
    if len(f) > 4:
        raise ValueError("At most 4 filters are allowed")
    dropped = []
    while f and (_n(f) < 20 or (f.get("role"), f.get("location")) in SMALL):
        k = next(k for k in reversed(IMPORTANCE) if k in f)
        dropped.append(k)
        f.pop(k)
    return f, dropped


def _salary(f: dict) -> dict:
    fam = (f.get("role") or "").split(" - ")[0] or f.get("family") or "Software"
    base = FAM_BASE.get(fam, 26000) * SEN.get(f.get("seniority", ""), 1.0)
    if "Backend" in f.get("role", "") or "LLM" in f.get("role", ""):
        base *= 1.05
    base *= {"חברה זרה": 1.12, "חברה ישראלית": 0.95}.get(f.get("company_type", ""), 1)
    base *= {"ירושלים": 0.88, "חיפה והצפון": 0.9, "תל אביב": 1.03}.get(f.get("location", ""), 1)
    base *= {"מנהל/ת": 1.2}.get(f.get("manager", ""), 1)
    r = lambda x: int(round(x / 500) * 500)
    n = _n(f)
    out = {"n": n, "p25": r(base * 0.82), "median": r(base), "p75": r(base * 1.2)}
    if n >= 100:
        out |= {"p10": r(base * 0.7), "p90": r(base * 1.42)}
    return out


def build() -> MCPServer:
    s = MCPServer("tech-salary-survey-2026")

    @s.tool()
    def get_salary(role: Role | None = None, family: Family | None = None, seniority: Seniority | None = None,
                   experience: Experience | None = None, location: Location | None = None, company_size: Size | None = None,
                   company_type: Literal["חברה ישראלית", "חברה זרה"] | None = None, company_public: Literal["פרטית", "ציבורית"] | None = None,
                   manager: Literal["מנהל/ת", "לא מנהל/ת"] | None = None, gender: Literal["גבר", "אישה"] | None = None) -> dict:
        """Monthly GROSS base salary in ILS (full-time) for a group, as p25/median/p75 (plus p10/p90 for groups of 100+)
        rounded to 500. Up to 4 filters. Small groups (<20) get the least important filters relaxed - see 'dropped'."""
        f, dropped = _relax(dict(role=role, family=family, seniority=seniority, experience=experience, location=location,
                                 company_size=company_size, company_type=company_type, company_public=company_public,
                                 manager=manager, gender=gender))
        return {"filters_used": f, "dropped": dropped, **_salary(f), "currency": "ILS", "period": "monthly gross base"}

    @s.tool()
    def compare_salaries(groups: list[dict]) -> dict:
        """Compare salary percentiles of 2-4 groups side by side. Each group is a dict of the same filters as get_salary."""
        if not 2 <= len(groups) <= 4:
            raise ValueError("Give 2-4 groups")
        out = []
        for g in groups:
            f, dropped = _relax(dict(g))
            out.append({"filters_used": f, "dropped": dropped, **_salary(f)})
        return {"groups": out}

    @s.tool()
    def get_distribution(metric: Metric, role: Role | None = None, family: Family | None = None, seniority: Seniority | None = None,
                         experience: Experience | None = None, location: Location | None = None, company_size: Size | None = None,
                         company_type: Literal["חברה ישראלית", "חברה זרה"] | None = None) -> dict:
        """Share (%) of each answer for a non-salary question (bonus, equity type, vacation days, WFH, meal allowance,
        AI usage, layoffs, satisfaction...) within a group. Returns not_enough_data for groups under 20."""
        f = {k: v for k, v in dict(role=role, family=family, seniority=seniority, experience=experience, location=location,
                                   company_size=company_size, company_type=company_type).items() if v}
        if f and _n(f) < 20:
            return {"metric": metric, "not_enough_data": True, "n": _n(f)}
        answers = {"wfh_policy": {"0": 6, "1": 14, "2": 41, "3": 27, "4": 7, "5 (fully remote)": 5},
                   "equity_type": {"options": 48, "RSU": 37, "none": 15}, "bonus": {"0": 38, "up to 1": 33, "1-2": 19, "2+": 10},
                   "vacation_days": {"<16": 12, "16-20": 46, "21-25": 35, "25+": 7}, "laid_off": {"yes": 17, "no": 83},
                   "job_search": {"yes": 29, "maybe": 33, "no": 38}, "satisfaction": {"1": 4, "2": 9, "3": 27, "4": 41, "5": 19}}
        return {"metric": metric, "filters_used": f, "n": _n(f), "share_pct": answers.get(metric, {"yes": 55, "no": 45})}

    @s.tool()
    def get_equity_grant(role: Role | None = None, family: Family | None = None, seniority: Seniority | None = None,
                         experience: Experience | None = None, company_size: Size | None = None,
                         company_type: Literal["חברה ישראלית", "חברה זרה"] | None = None,
                         company_public: Literal["פרטית", "ציבורית"] | None = None) -> dict:
        """Value of the FIRST equity grant in USD (as reported) for a group, percentiles rounded to $1,000. Up to 4 filters."""
        f, dropped = _relax(dict(role=role, family=family, seniority=seniority, experience=experience, company_size=company_size,
                                 company_type=company_type, company_public=company_public))
        m = _salary(f)["median"] * 2.2
        r = lambda x: int(round(x / 1000) * 1000)
        return {"filters_used": f, "dropped": dropped, "currency": "USD", "basis": "first grant total value",
                "p25": r(m * 0.5), "median": r(m), "p75": r(m * 1.8)}

    @s.tool()
    def list_filters() -> dict:
        """All filter keys and their allowed values (exact strings to pass to other tools)."""
        return {"filters": ["role", "family", "seniority", "experience", "location", "company_size", "company_type",
                            "company_public", "manager", "gender"], "note": "Use the exact enum strings from the tool schemas.",
                "not_available": "no company names, no countries outside Israel, single survey year (2026)"}

    @s.tool()
    def about_survey() -> dict:
        """Methodology, sample, and privacy rules of the 2026 Israeli tech salary survey."""
        return {"year": 2026, "respondents": 8123, "salary": "monthly gross base ILS, full-time", "min_group": 20,
                "excludes": "bonuses and equity in salary figures; company names are never collected"}

    return s
