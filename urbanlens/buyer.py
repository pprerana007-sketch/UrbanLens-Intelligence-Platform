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


DUE_DILIGENCE_ITEMS = [
    {
        "key": "bhoomi",
        "title": "Land Records, RTC & Title Chain",
        "authority": "Bhoomi (Karnataka Land Records)",
        "status": "Manual Verification Required",
        "url": "https://landrecords.karnataka.gov.in/",
        "guidance": (
            "Match survey number, RTC (Pahani), mutation register, and DC conversion order against "
            "the sale deed and obtain an Encumbrance Certificate via Kaveri."
        ),
    },
    {
        "key": "rera",
        "title": "Project Registration & Promoter Filings",
        "authority": "RERA Karnataka",
        "status": "Manual Verification Required",
        "url": "https://rera.karnataka.gov.in/",
        "guidance": (
            "Where RERA applies, verify registration ID, approved plans, completion timeline, and "
            "occupancy/completion certificates for the exact project phase."
        ),
    },
    {
        "key": "bda",
        "title": "Master Plan Land Use, Zoning & Buffers",
        "authority": "BDA Master Plan / Zoning",
        "status": "Manual Verification Required",
        "url": "https://bdabangalore.org/",
        "guidance": (
            "Confirm current Master Plan land-use zoning, layout sanction/plot release, road-widening "
            "reservations, and statutory storm-drain or lake buffer setbacks."
        ),
    },
    {
        "key": "eaasthi",
        "title": "Municipal Khata & Property Tax Assessment",
        "authority": "BBMP / GBA e-Aasthi (Khata)",
        "status": "Manual Verification Required",
        "url": "https://bbmpeaasthi.karnataka.gov.in/",
        "guidance": (
            "Verify the municipal Khata / e-Aasthi PID/EPID entry, recorded owner and dimensions, "
            "building plan sanction, and up-to-date property tax receipts."
        ),
    },
    {
        "key": "bwssb",
        "title": "Water & Sewerage Service Connection",
        "authority": "BWSSB Water Connection",
        "status": "Manual Verification Required",
        "url": "https://bwssb.karnataka.gov.in/",
        "guidance": (
            "Confirm active RR/connection status, pro-rata charges, supply schedule, and sewer "
            "connection — mapped pipeline proximity does not verify household supply."
        ),
    },
]


def parcel_due_diligence_checklist(lat: float, lon: float, ward: dict | None = None) -> dict:
    """Return read-only manual parcel due-diligence checklist for a Bengaluru coordinate."""
    return {
        "location": {
            "lat": round(float(lat), 6),
            "lon": round(float(lon), 6),
            "ward": ward,
        },
        "automated_verification_available": False,
        "disclaimer": (
            "UrbanLens provides spatial screening only and does NOT verify legal ownership, "
            "title clearance, encumbrances, khata authenticity, zoning compliance, or building "
            "approvals. Manual verification with the issuing authorities is required."
        ),
        "items": [dict(item) for item in DUE_DILIGENCE_ITEMS],
    }
