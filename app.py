"""UrbanLens local server. Run this file from PyCharm."""
from contextlib import asynccontextmanager
from hashlib import sha256
from io import StringIO
import csv
from pathlib import Path
import hmac
import re
import secrets
import time
from typing import Literal

from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
import httpx

from urbanlens import analysis as an, db, service
from urbanlens.routes import router as intelligence_router
from urbanlens.geocode import find_places, reverse_location

Mode = Literal["demo","osm"]
ISSUES = Literal["Flooding","Waterlogging","Drainage","Road damage","Traffic","Garbage","Waste management","Water scarcity","Encroachment","Air pollution","Noise","Street lighting","Other"]

@asynccontextmanager
async def lifespan(_):
    db.init()
    yield

app = FastAPI(title="UrbanLens",version="3.0.0",lifespan=lifespan)
app.include_router(intelligence_router)
DIST = Path(__file__).resolve().parent / "frontend" / "dist"
if (DIST / "assets").exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

@app.get("/", include_in_schema=False)
def home():
    if not (DIST/"index.html").exists():
        return Response("Frontend missing. Run npm ci and npm run build in frontend.",status_code=503)
    return FileResponse(DIST/"index.html")

def area_or_404(conn, key):
    a = db.locality(conn,key)
    if not a:
        raise HTTPException(404,"Locality not found")
    return a

@app.get("/api/areas")
def catalog(q: str = Query("",max_length=100)):
    with db.engine.connect() as c:
        rows = [dict(x) for x in c.execute(select(db.areas).order_by(db.areas.c.name)).mappings()]
    needle = q.casefold().strip()
    return [a for a in rows if needle in (a["name"]+" "+a["aliases"]).casefold()]

@app.get("/api/lookup")
def lookup(q: str = Query(min_length=3,max_length=120)):
    try:
        return find_places(q.strip())
    except TimeoutError as err:
        raise HTTPException(429,"Please wait a moment before searching OpenStreetMap again.") from err
    except (httpx.HTTPError, ValueError, KeyError) as err:
        raise HTTPException(503,"OpenStreetMap search is temporarily unavailable. Use the city catalog or add a study point.") from err

@app.get("/api/near-address")
def near_address(lat: float = Query(ge=12.72,le=13.23), lon: float = Query(ge=77.38,le=77.95)):
    try:
        return reverse_location(lat,lon)
    except TimeoutError as err:
        raise HTTPException(429,"Please wait a moment before looking up another address.") from err
    except (httpx.HTTPError, ValueError, KeyError) as err:
        raise HTTPException(503,"The address lookup service is temporarily unavailable. Use the mapped pin.") from err

class Place(BaseModel):
    name: str = Field(min_length=2,max_length=85)
    lat: float = Field(ge=12.72,le=13.23)
    lon: float = Field(ge=77.38,le=77.95)

@app.post("/api/areas",status_code=201)
def add_area(body: Place):
    name = " ".join(body.name.split())
    if len(name) < 2:
        raise HTTPException(422,"Enter a locality or study point name.")
    key = db.slug(name)
    if not key:
        key = "custom-" + sha256(body.name.encode()).hexdigest()[:12]
    with db.engine.begin() as c:
        existing = db.locality(c,key)
        if existing:
            if an.distance(existing["lat"],existing["lon"],body.lat,body.lon) < 25:
                return existing
            key = key[:75] + "-" + sha256(f"{body.lat:.5f},{body.lon:.5f}".encode()).hexdigest()[:10]
            if same_point := db.locality(c,key):
                return same_point
        a = dict(id=key, name=name,lat=body.lat,lon=body.lon,region="Custom",aliases="")
        c.execute(db.areas.insert().values(**a))
        return a

@app.get("/api/areas/{key}")
def detail(key: str, mode: Mode = "osm"):
    with db.engine.connect() as c:
        return service.dashboard(c,area_or_404(c,key),mode)

@app.post("/api/areas/{key}/refresh")
def refresh(key: str):
    with db.engine.begin() as c:
        a = area_or_404(c,key)
        try:
            service.refresh(c,a)
        except (httpx.HTTPError, ValueError, KeyError) as err:
            raise HTTPException(503,"OpenStreetMap data service is unavailable. Try again later or use Demo data.") from err
        return service.dashboard(c,a,"osm")

def account(c, request):
    token = request.cookies.get("urbanlens_session","")
    if not token:
        return None
    s = db.sessions
    return c.scalar(select(s.c.email).where(s.c.token == sha256(token.encode()).hexdigest(),s.c.expires > time.time()))

class Credentials(BaseModel):
    email: str = Field(min_length=5,max_length=254)
    password: str = Field(min_length=8,max_length=128)

def password_hash(password, salt):
    kdf = Scrypt(salt=salt, length=64, n=2**14, r=8, p=1)
    return kdf.derive(password.encode()).hex()

@app.post("/api/account/{action}")
def login(action: Literal["login","signup"], data: Credentials, response: Response):
    email = data.email.strip().lower()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",email):
        raise HTTPException(422,"Enter a valid email address.")
    token = secrets.token_urlsafe(32)
    try:
        with db.engine.begin() as c:
            if action == "signup":
                salt = secrets.token_bytes(16)
                c.execute(db.accounts.insert().values(email=email,password=salt.hex()+":"+password_hash(data.password,salt)))
            else:
                saved = c.scalar(select(db.accounts.c.password).where(db.accounts.c.email==email))
                salt, hashed = saved.split(":") if saved else ("00"*16,"0"*128)
                if not hmac.compare_digest(password_hash(data.password,bytes.fromhex(salt)),hashed) or not saved:
                    raise HTTPException(401,"Email or password is incorrect.")
            c.execute(db.sessions.insert().values(token=sha256(token.encode()).hexdigest(),email=email,expires=time.time()+86400))
    except IntegrityError as err:
        raise HTTPException(409,"An account already exists for this email.") from err
    response.set_cookie("urbanlens_session",token,max_age=86400,httponly=True,samesite="strict")
    return {"email":email}

@app.get("/api/account")
def me(request: Request):
    with db.engine.connect() as c:
        return {"email":account(c,request)}

@app.post("/api/logout")
def logout(request: Request,response: Response):
    token = request.cookies.get("urbanlens_session","")
    with db.engine.begin() as c:
        c.execute(db.sessions.delete().where(db.sessions.c.token==sha256(token.encode()).hexdigest()))
    response.delete_cookie("urbanlens_session")
    return {"ok":True}

class Issue(BaseModel):
    category: ISSUES
    description: str = Field(min_length=8,max_length=500)
    lat: float
    lon: float

@app.post("/api/areas/{key}/issues",status_code=201)
def report_issue(key: str, body: Issue, request: Request):
    with db.engine.begin() as c:
        a = area_or_404(c,key)
        if not account(c,request):
            raise HTTPException(401,"Sign in to submit a report.")
        if not (-90 <= body.lat <= 90 and -180 <= body.lon <= 180) or an.distance(a["lat"],a["lon"],body.lat,body.lon)>an.RADIUS:
            raise HTTPException(422,"Choose a point inside the study area.")
        c.execute(db.reports.insert().values(area=key,created=an.now(),**body.model_dump()))
    return {"ok":True}

@app.get("/api/compare")
def compare(request: Request, ids: str = Query(max_length=500), mode: Mode = "osm"):
    keys = list(dict.fromkeys(ids.split(",")))
    if not 2 <= len(keys) <= 4:
        raise HTTPException(422,"Select two to four distinct localities.")
    with db.engine.begin() as c:
        results = [service.dashboard(c,area_or_404(c,k),mode) for k in keys]
        email = account(c,request)
        if email:
            c.execute(db.comparisons.insert().values(email=email,areas=keys,created=an.now()))
    return results

@app.get("/api/insights")
def insights(mode: Mode = "osm"):
    from urbanlens.insights import summarize
    with db.engine.connect() as c:
        return summarize(c,mode)

@app.get("/api/areas/{key}/facilities.csv")
def facilities_csv(key: str):
    with db.engine.connect() as conn:
        data = service.dashboard(conn,area_or_404(conn,key),"osm")
    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(["Name","Category","Published address","Distance (m)","Latitude","Longitude","Map URL","OpenStreetMap element"])
    def literal(value):
        return "'" + value if value and value.lstrip().startswith(("=","+","-","@")) else value
    for row in data["points"]:
        lat,lon = row["lat"],row["lon"]
        url = f"https://www.openstreetmap.org/?mlat={lat}&mlon={lon}#map=18/{lat}/{lon}"
        writer.writerow([literal(row["name"]),row["category"],literal(row.get("address","")),
                         row["metres"],lat,lon,url,row.get("osm_id","")])
    return Response("\ufeff"+output.getvalue(),media_type="text/csv",
                    headers={"Content-Disposition":f'attachment; filename="UrbanLens-{key}-facilities.csv"'})

@app.get("/api/areas/{key}/report.pdf")
def download(key: str, mode: Mode = "osm"):
    from urbanlens.pdf import make_pdf
    with db.engine.connect() as c:
        d = service.dashboard(c,area_or_404(c,key),mode)
    return Response(make_pdf(d),media_type="application/pdf",headers={"Content-Disposition":f'attachment; filename="UrbanLens-{key}.pdf"'})

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app,host="127.0.0.1",port=8000)
