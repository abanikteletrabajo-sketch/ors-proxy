import os
from typing import Optional
from fastapi import FastAPI, HTTPException, Header, Query
from fastapi.middleware.cors import CORSMiddleware
import httpx

app = FastAPI(title="ORS Proxy", version="1.0.0")

# Permitir llamadas desde cualquier origen
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Claves que pondremos luego en Render
ORS_API_KEY = os.getenv("ORS_API_KEY")   # tu clave de OpenRouteService
PROXY_TOKEN = os.getenv("PROXY_TOKEN")   # palabra/clave que inventas tú para proteger el proxy

def check_auth(authorization_header: Optional[str]):
    if not PROXY_TOKEN:
        return
    if not authorization_header or not authorization_header.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Falta Authorization: Bearer <token>")
    token = authorization_header.removeprefix("Bearer ").strip()
    if token != PROXY_TOKEN:
        raise HTTPException(status_code=403, detail="Token incorrecto")

@app.get("/health")
async def health():
    return {"ok": True}

@app.get("/geocode")
async def geocode(
    text: str = Query(..., description="Dirección o lugar a buscar"),
    size: int = Query(5, ge=1, le=20),
    lang: str = Query("es"),
    authorization: Optional[str] = Header(None, alias="Authorization"),
):
    check_auth(authorization)
    if not ORS_API_KEY:
        raise HTTPException(status_code=500, detail="ORS_API_KEY no configurada")

    url = "https://api.openrouteservice.org/geocode/search"
    headers = {
        "Authorization": f"Bearer {ORS_API_KEY}",
    }
    params = {"text": text, "size": size, "lang": lang}

    async with httpx.AsyncClient(timeout=30.0) as client:
        r = await client.get(url, headers=headers, params=params)
        if r.status_code >= 400:
            raise HTTPException(status_code=r.status_code, detail=r.text)
        return r.json()

@app.post("/route")
async def route(
    body: dict,
    authorization: Optional[str] = Header(None, alias="Authorization"),
):
    """
    Espera un JSON como:
    {
      "profile": "driving-car",
      "coordinates": [[lon, lat], [lon, lat]],
      "units": "km"
    }
    """
    check_auth(authorization)
    if not ORS_API_KEY:
        raise HTTPException(status_code=500, detail="ORS_API_KEY no configurada")

    profile = body.get("profile", "driving-car")
    coordinates = body.get("coordinates")
    if not coordinates or not isinstance(coordinates, list) or len(coordinates) < 2:
        raise HTTPException(status_code=422, detail="Se necesitan al menos 2 coordenadas [lon, lat]")

    units = body.get("units", "km")

    url = f"https://api.openrouteservice.org/v2/directions/{profile}"
    headers = {
        "Authorization": f"Bearer {ORS_API_KEY}",
        "Content-Type": "application/json",
    }
    payload = {
        "coordinates": coordinates,
        "units": units,
        "instructions": False
    }

    async with httpx.AsyncClient(timeout=60.0) as client:
        r = await client.post(url, headers=headers, json=payload)
        if r.status_code >= 400:
            raise HTTPException(status_code=r.status_code, detail=r.text)
        data = r.json()

        try:
            summary = data["routes"][0]["summary"]
            distance_m = summary.get("distance", 0.0)
            duration_s = summary.get("duration", 0.0)
            return {
                "ok": True,
                "distance_km": round(distance_m / 1000.0, 3),
                "duration_min": round(duration_s / 60.0, 1),
                "raw": data
            }
        except Exception:
            return {"ok": True, "raw": data}
