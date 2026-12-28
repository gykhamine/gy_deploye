"""Prévisions et relevés récents en ligne (Open-Meteo), demandés PAR LE SERVEUR, comme les tuiles et les adresses.
Le service gratuit est réservé à l'usage NON commercial : en usage commercial, définir GYPLATFORM_METEO_CLE (abonnement)."""
import json
import math
import os
import time
import urllib.parse
import urllib.request

from . import meteo

GRATUIT = "https://api.open-meteo.com/v1/forecast"
PAYANT = "https://customer-api.open-meteo.com/v1/forecast"
VARIABLES = {"temperature": "temperature_2m", "humidite": "relative_humidity_2m", "pluie": "precipitation",
             "vent": "wind_speed_10m", "pression": "pressure_msl"}
JOURS_PASSES, JOURS_PREVUS = 30, 7
_cache = {}


class ErreurMeteo(ValueError):
    pass


def _telecharger(url):
    try:
        requete = urllib.request.Request(url, headers={"User-Agent": "AgentGY-meteo", "Accept": "application/json"})
        with urllib.request.urlopen(requete, timeout=10) as r:
            return json.loads(r.read(2_000_000))
    except (OSError, ValueError):
        raise ErreurMeteo("Service météo injoignable. Vérifiez la connexion, puis réessayez.")


def obtenir(lat, lon):
    """{"passe": mesures, "prevision": mesures} par jour, à l'heure du lieu. Cache d'une heure."""
    try:
        lat, lon = round(float(lat), 2), round(float(lon), 2)
    except (TypeError, ValueError):
        raise ErreurMeteo("Indiquez une latitude et une longitude.")
    if not (math.isfinite(lat) and math.isfinite(lon) and abs(lat) <= 90 and abs(lon) <= 180):
        raise ErreurMeteo("Coordonnées hors limites.")
    garde = _cache.get((lat, lon))
    if garde and time.time() - garde[0] < 3600:
        return garde[1]
    cle = os.environ.get("GYPLATFORM_METEO_CLE", "").strip()
    params = {"latitude": lat, "longitude": lon, "hourly": ",".join(VARIABLES.values()), "timezone": "auto",
              "past_days": JOURS_PASSES, "forecast_days": JOURS_PREVUS}
    if cle:
        params["apikey"] = cle
    rep = _telecharger((PAYANT if cle else GRATUIT) + "?" + urllib.parse.urlencode(params))
    try:
        h = rep["hourly"]
        lignes = [dict({k: h[v][i] for k, v in VARIABLES.items()}, date=t) for i, t in enumerate(h["time"])]
    except (KeyError, TypeError, IndexError):
        raise ErreurMeteo("Réponse du service météo illisible.")
    jours = sorted({x["date"][:10] for x in lignes})
    if len(jours) <= JOURS_PASSES:
        raise ErreurMeteo("Le service météo n'a pas renvoyé de prévision.")
    aujourdhui, choix = jours[JOURS_PASSES], {k: k for k in VARIABLES}
    res = {"passe": meteo.analyser([x for x in lignes if x["date"][:10] < aujourdhui], "date", choix),
           "prevision": meteo.analyser([x for x in lignes if x["date"][:10] >= aujourdhui], "date", choix)}
    if len(_cache) >= 200:
        _cache.clear()
    _cache[(lat, lon)] = (time.time(), res)
    return res
