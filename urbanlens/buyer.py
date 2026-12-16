"""Public-data provenance and buyer verification tasks shared by UI and PDF."""

PORTALS = [
    ("Ownership and registered transactions", "Bhoomi and Kaveri",
     "Match the survey number and site dimensions across the sale deed, survey sketch and revenue record. Obtain an encumbrance certificate and have a property lawyer review the title chain and any restrictions.",
     "https://bengaluruurban.nic.in/en/service/land-records/", "https://kaveri.karnataka.gov.in/"),
    ("Land use and plot approval", "BDA and GBA",
     "Ask the competent planning authority for the current zoning, sanctioned layout and plot release status. Verify any required land conversion, road widening reservation, setbacks and legal access.",
     "https://bda.karnataka.gov.in/", "https://www.gba.karnataka.gov.in/"),
    ("Municipal property entry and dues", "Bengaluru e-Aasthi",
     "Use the exact property ID to cross-check the municipal entry and tax account. Ask for the current khata and paid receipts, then reconcile the recorded dimensions and owner with the deed and survey.",
     "https://bbmpeaasthi.karnataka.gov.in/office/frmBBMPSearchKaveriProperties.aspx",
     "https://bbmptax.karnataka.gov.in/"),
    ("Builder and project filings", "Karnataka RERA",
     "Where applicable, match the registration to the exact project phase and check the filed approvals and completion timeline. For a built home, obtain the sanctioned plan and applicable completion or occupancy documents.",
     "https://rera.karnataka.gov.in/", None),
    ("Utilities and recurring costs", "BWSSB and BESCOM",
     "Request the water and sewer connection records, recent bills, supply schedule, power load and backup arrangements. Ask residents about tanker reliance, outages, broadband and waste pickup.",
     "https://bwssb.karnataka.gov.in/", "https://bescom.karnataka.gov.in/"),
    ("Flooding and access", "KSDMA and GBA",
     "Walk the plot and its access roads after rain. Ask for the survey-number drainage and lake-buffer maps, compare road and plot levels, and ask neighbours for dated waterlogging evidence.",
     "https://ksdma.karnataka.gov.in/storage/pdf-files/ActionplanforFloodriskmanagement2021.pdf", "https://www.gba.karnataka.gov.in/"),
    ("Price and holding costs", "Kaveri and GBA property services",
     "Check the official guidance value for the exact property and compare recent registered transactions where available. Budget for registration, taxes, utility connections and maintenance.",
     "https://kaveri.karnataka.gov.in/", "https://www.gba.karnataka.gov.in/"),
    ("Commute, air and noise", "BMRCL and CPCB",
     "Test door-to-door routes at the times you actually travel. Check current air monitoring, listen for traffic and commercial noise, and inspect footpaths and crossings after dark.",
     "https://english.bmrc.co.in/", "https://airquality.cpcb.gov.in/"),
]

def checklist():
    return [dict(title=title, agency=agency, task=task, url=url, secondary=secondary)
            for title, agency, task, url, secondary in PORTALS]
