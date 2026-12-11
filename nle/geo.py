"""Google Maps link -> locality name (best effort, needs internet)."""
import re
from urllib.parse import unquote

import requests

UA = {"User-Agent": "NLE-Solar-Report-Studio/1.0"}


def _coords(url):
    for pat in (r"!3d(-?\d+\.\d+)!4d(-?\d+\.\d+)", r"@(-?\d+\.\d+),(-?\d+\.\d+)",
                r"[?&](?:q|ll|query)=(-?\d+\.\d+)(?:,|%2C)(-?\d+\.\d+)"):
        m = re.search(pat, url)
        if m:
            return float(m.group(1)), float(m.group(2))
    return None


def resolve_map_link(link):
    try:
        r = requests.get(link, headers=UA, timeout=8, allow_redirects=True)
        r.raise_for_status()
        url = r.url
        xy = _coords(url) or _coords(r.text[:200000])
        name = None
        m = re.search(r"/maps/place/([^/@]+)", url)
        if m:
            name = unquote(m.group(1)).replace("+", " ")
        if name:
            return dict(locality=name.split(",")[0].strip(), place=name)
        if xy:
            geo_response = requests.get(
                "https://nominatim.openstreetmap.org/reverse", headers=UA, timeout=8,
                params=dict(lat=xy[0], lon=xy[1], format="jsonv2", zoom=16, addressdetails=1))
            geo_response.raise_for_status()
            j = geo_response.json()
            if not isinstance(j, dict):
                return None
            a = j.get("address", {})
            for k in ("neighbourhood", "suburb", "city_district", "town", "city", "village", "county"):
                if a.get(k):
                    return dict(locality=a[k], place=name)
        if name:
            return dict(locality=name.split(",")[0], place=name)
    except (requests.RequestException, ValueError):
        pass
    return None
