"""Optional helper: Google-Maps link -> coordinates -> readable locality (best effort, needs internet)."""
import re
from urllib.parse import unquote

def _parse_coords(text):
    text = unquote(text)
    for pat in (r"@(-?\d+\.\d+),(-?\d+\.\d+)", r"!3d(-?\d+\.\d+)!4d(-?\d+\.\d+)",
                r"[?&](?:q|ll|query)=(-?\d+\.\d+)[, ](-?\d+\.\d+)"):
        m = re.search(pat, text)
        if m:
            return float(m.group(1)), float(m.group(2))
    return None

def resolve_map_link(url, timeout=8):
    """Returns dict(lat, lon, locality) or None. Never raises."""
    try:
        import requests
        c = _parse_coords(url)
        final = url
        if not c:
            r = requests.get(url, timeout=timeout, allow_redirects=True,
                             headers={"User-Agent": "Mozilla/5.0 NLE-Solar-App"})
            final = r.url
            c = _parse_coords(final) or _parse_coords(r.text[:200000])
        if not c:
            return None
        out = {"lat": c[0], "lon": c[1], "locality": ""}
        try:
            g = requests.get("https://nominatim.openstreetmap.org/reverse", timeout=timeout,
                             params={"lat": c[0], "lon": c[1], "format": "jsonv2", "zoom": 14},
                             headers={"User-Agent": "NLE-Solar-App/1.0"}).json()
            a = g.get("address", {})
            parts = [a.get(k) for k in ("suburb", "neighbourhood", "village", "town", "city", "state_district") if a.get(k)]
            seen, uniq = set(), []
            for p in parts:
                if p not in seen: seen.add(p); uniq.append(p)
            out["locality"] = ", ".join(uniq[:2])
        except Exception:
            pass
        return out
    except Exception:
        return None
