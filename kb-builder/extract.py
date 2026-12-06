"""Extract the portal's JS data constants to data/raw/*.json (read-only; portal is never modified).

Playwright/chromium evaluates top-level consts in the live page. There is deliberately no fallback:
a previous node-based fallback could never work (consts wrapped in try{} are block-scoped, so every value
came back undefined) and it executed the remote page's script unsandboxed on the build host.
"""
import sys
from common import RAW, PORTAL_URL, dump

NAMES = ["programs", "jobRoles", "jobBackgrounds", "studyTiers", "rolePrograms",
         "guides", "courseGuides", "books", "REPOS", "glossary", "GH", "agentGuides", "LESSON_DETAILS"]


def via_playwright():
    from playwright.sync_api import sync_playwright
    out = {}
    with sync_playwright() as p:
        b = p.chromium.launch()
        try:
            page = b.new_page()
            page.goto(PORTAL_URL, wait_until="load", timeout=60000)
            page.wait_for_function("typeof programs!=='undefined' && programs.length>0", timeout=30000)
            for n in NAMES:
                # top-level `const` is reachable by identifier (not window.X) in classic scripts
                out[n] = page.evaluate(f"typeof {n}==='undefined' ? null : JSON.parse(JSON.stringify({n}))")
            out["admissions"] = page.evaluate("""() => {
                const a = document.querySelector('#admissions'), t = e => e.textContent.replace(/\\s+/g, ' ').trim();
                const cards = [...a.querySelectorAll('.card')];
                const how = cards.find(c => /how admission works/i.test(c.querySelector('h3')?.textContent || ''));
                return {
                  heading: t(a.querySelector('.section-head p')),
                  timeline: [...a.querySelectorAll('.tl')].map(e => [t(e.querySelector('b')), t(e.querySelector('span'))]),
                  how_steps: how ? [...how.querySelectorAll('ol li')].map(t) : [],
                  who_for: how ? t(how.querySelector('h4 + p') || how) : '',
                  faq: [...a.querySelectorAll('.faq details')].map(d => [t(d.querySelector('summary')), t(d.querySelector('p'))]),
                };}""")
        finally:
            b.close()
    return out


def main():
    try:
        data = via_playwright()
    except Exception as e:
        sys.exit(f"extract: playwright failed ({repr(e)[:300]}). Run `make setup` (installs chromium) and check PORTAL_URL.")
    missing = [n for n in NAMES if data.get(n) is None]
    adm = data.get("admissions") or {}
    if not adm.get("faq") or not adm.get("timeline"):
        missing.append("admissions(faq/timeline)")
    if missing:
        sys.exit(f"extract: missing constants {missing}")
    for n, v in data.items():
        dump(v, RAW / f"{n}.json")
    print("extract[playwright]: " + ", ".join(f"{n}={len(v)}" for n, v in data.items() if hasattr(v, '__len__')))


if __name__ == "__main__":
    main()
