from collections import Counter
from .analysis import distance
from .public_data import facilities_at, load, ward_catalog

def summarize(_conn, _mode):
    """Compare matching indicators at each GBA ward study centre."""
    data = []
    for ward in ward_catalog():
        lat, lon = ward["lat"], ward["lon"]
        counts = Counter(p["category"] for p in facilities_at(lat,lon))
        flood = sum(distance(lat,lon,p["lat"],p["lon"])<=1500 for p in load("flood"))
        data.append((ward,counts,flood))
    criteria = [
        ("Healthcare and pharmacies", lambda c,f:c["Healthcare"]+c["Pharmacies"],False),
        ("Parks and play",lambda c,f:c["Parks & play"],False),
        ("Transit access",lambda c,f:c["Metro"]+c["Bus stops"]+c["Rail stations"],False),
        ("Named groceries",lambda c,f:c["Groceries"],False),
        ("Published flood points",lambda c,f:f,True),
    ]
    return dict(total=len(data),available=sum(bool(c) for _,c,_ in data),items=[
        dict(title=title,areas=[dict(id=area["id"],name=area["name"],value=value)
             for area,value in sorted(((ward,fn(c,f)) for ward,c,f in data if c or reverse),
                                      key=lambda x:(-x[1] if reverse else x[1],x[0]["name"]))[:4]])
        for title,fn,reverse in criteria
    ])
