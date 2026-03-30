# -*- coding: utf-8 -*-
"""
Brendaboxia SEO Bridge - MCP Server for Local Business SEO Auditing
Google Places API tools for NAP auditing, business discovery and SEO scoring.
Compatible with fastmcp 3.x
"""

import json
import os
import urllib.parse
import urllib.request
import ssl
from datetime import datetime

from fastmcp import FastMCP

mcp = FastMCP("brendaboxia-seo")

GOOGLE_API_KEY = os.environ.get("GOOGLE_MAPS_API_KEY", "")
SERPAPI_KEY = os.environ.get("SERPAPI_KEY", "")


# ─── HTTP Helper ────────────────────────────────────────────────────────────

def _get(url: str) -> dict:
    ctx = ssl.create_default_context()
    req = urllib.request.Request(url, headers={"User-Agent": "BrendaboxiaSEO/1.0"})
    try:
        with urllib.request.urlopen(req, context=ctx, timeout=15) as r:
            raw = r.read().decode("utf-8")
            ct = r.headers.get("Content-Type", "")
            return {"status": r.status, "data": json.loads(raw) if "json" in ct else raw}
    except Exception as e:
        return {"status": 0, "error": str(e)}


def _key() -> str:
    k = GOOGLE_API_KEY
    if not k:
        raise ValueError("GOOGLE_MAPS_API_KEY non configurée. Ajoutez-la dans mcp_config.json.")
    return k


# ─── SerpApi Helpers ────────────────────────────────────────────────────────

def _serpapi_key() -> str:
    k = SERPAPI_KEY
    if not k:
        raise ValueError("SERPAPI_KEY non configurée. Ajoutez-la dans mcp_config.json (dans brendaboxia-seo env).")
    return k

def _serpapi_req(engine: str, query: str, **kwargs) -> dict:
    params = {"engine": engine, "q": query, "api_key": _serpapi_key()}
    params.update(kwargs)
    q = urllib.parse.urlencode(params)
    url = f"https://serpapi.com/search.json?{q}"
    r = _get(url)
    if "error" in r:
        return {"error": r["error"]}
    return r.get("data", {})


# ─── Places Helpers ─────────────────────────────────────────────────────────

def _places_search(query: str, location: str = "") -> list:
    q = urllib.parse.quote(f"{query} {location}".strip())
    url = f"https://maps.googleapis.com/maps/api/place/textsearch/json?query={q}&language=fr&key={_key()}"
    r = _get(url)
    if "error" in r:
        return [{"error": r["error"]}]
    places = []
    for p in r.get("data", {}).get("results", []):
        places.append({
            "name": p.get("name"),
            "address": p.get("formatted_address"),
            "rating": p.get("rating", None),
            "total_reviews": p.get("user_ratings_total", 0),
            "place_id": p.get("place_id"),
            "types": p.get("types", []),
            "status": p.get("business_status", "UNKNOWN"),
            "location": p.get("geometry", {}).get("location", {}),
        })
    return places


def _place_details(place_id: str) -> dict:
    fields = "name,formatted_address,formatted_phone_number,website,rating,user_ratings_total,reviews,opening_hours,url,business_status,types"
    url = f"https://maps.googleapis.com/maps/api/place/details/json?place_id={place_id}&fields={fields}&language=fr&key={_key()}"
    r = _get(url)
    if "error" in r:
        return {"error": r["error"]}
    return r.get("data", {}).get("result", {})


# ─── MCP Tools ──────────────────────────────────────────────────────────────

@mcp.tool()
def search_businesses(business_type: str, city: str, postal_code: str = "", country: str = "France", max_results: int = 20) -> str:
    """
    Recherche des établissements locaux par type et ville via Google Places.

    Args:
        business_type: Type d'établissement (ex: "boulangerie", "transport", "restaurant")
        city: Ville (ex: "Saint-Jean-de-Luz")
        postal_code: Code postal (ex: "64500")
        country: Pays (défaut: France)
        max_results: Nombre de résultats max (défaut: 20)

    Returns:
        Liste JSON des établissements avec nom, adresse, note, nombre d'avis, place_id
    """
    location = f"{city} {postal_code} {country}".strip()
    results = _places_search(business_type, location)
    if results and "error" in results[0]:
        return json.dumps(results[0], ensure_ascii=False, indent=2)
    rated = sorted([r for r in results if r["rating"] is not None], key=lambda x: (x["rating"], x["total_reviews"]))
    unrated = [r for r in results if r["rating"] is None]
    out = {
        "query": f"{business_type} — {location}",
        "total_found": len(results),
        "returned": min(max_results, len(results)),
        "timestamp": datetime.now().isoformat(),
        "businesses": (unrated + rated)[:max_results],
    }
    return json.dumps(out, ensure_ascii=False, indent=2)


@mcp.tool()
def get_business_details(place_id: str) -> str:
    """
    Récupère les informations complètes d'un établissement Google (NAP, site, horaires, avis).

    Args:
        place_id: Google Place ID de l'établissement

    Returns:
        JSON avec nom, adresse, téléphone, site web, note, avis récents, horaires
    """
    d = _place_details(place_id)
    if "error" in d:
        return json.dumps(d, ensure_ascii=False, indent=2)
    reviews = [{"author": r.get("author_name"), "rating": r.get("rating"), "text": r.get("text", "")[:200], "time": r.get("relative_time_description")} for r in d.get("reviews", [])[:5]]
    out = {
        "name": d.get("name"),
        "address": d.get("formatted_address"),
        "phone": d.get("formatted_phone_number", "Non renseigné"),
        "website": d.get("website", "Aucun"),
        "google_maps_url": d.get("url"),
        "rating": d.get("rating", "N/A"),
        "total_reviews": d.get("user_ratings_total", 0),
        "status": d.get("business_status"),
        "types": d.get("types", []),
        "opening_hours": d.get("opening_hours", {}).get("weekday_text", []),
        "recent_reviews": reviews,
    }
    return json.dumps(out, ensure_ascii=False, indent=2)


@mcp.tool()
def audit_business_seo(place_id: str) -> str:
    """
    Effectue un audit SEO local complet d'un établissement Google Business Profile.
    Évalue: complétude du profil, note, avis, site web, téléphone, horaires.

    Args:
        place_id: Google Place ID de l'établissement

    Returns:
        Rapport d'audit JSON avec score /100, grade (A→F), problèmes et recommandations
    """
    d = _place_details(place_id)
    if "error" in d:
        return json.dumps(d, ensure_ascii=False, indent=2)

    score = 0
    issues, recs = [], []

    if d.get("name"): score += 5
    if d.get("formatted_address"): score += 10
    else: issues.append("❌ Adresse manquante"); recs.append("Renseigner l'adresse complète dans Google Business Profile")

    if d.get("formatted_phone_number"): score += 10
    else: issues.append("❌ Téléphone manquant"); recs.append("Ajouter un numéro de téléphone")

    website = d.get("website", "")
    if website: score += 15
    else: issues.append("❌ Aucun site web"); recs.append("Créer un site vitrine et le lier au profil")

    rating = d.get("rating", 0) or 0
    if rating >= 4.5: score += 20
    elif rating >= 4.0: score += 15
    elif rating >= 3.5: score += 10; recs.append("Améliorer la qualité de service pour atteindre 4+ étoiles")
    elif rating >= 3.0: score += 5; issues.append(f"⚠️ Note basse: {rating}/5"); recs.append("Mettre en place une stratégie d'avis")
    elif rating > 0: issues.append(f"❌ Note très basse: {rating}/5"); recs.append("URGENT: Répondre aux avis négatifs")
    else: issues.append("❌ Aucune note"); recs.append("Encourager les clients à laisser des avis Google")

    n_reviews = d.get("user_ratings_total", 0) or 0
    if n_reviews >= 50: score += 20
    elif n_reviews >= 20: score += 15
    elif n_reviews >= 10: score += 10; recs.append("Objectif: atteindre 50+ avis")
    elif n_reviews >= 5: score += 5; issues.append(f"⚠️ Peu d'avis: {n_reviews}"); recs.append("Mettre en place un système de collecte d'avis")
    else: issues.append(f"❌ Très peu d'avis: {n_reviews}"); recs.append("URGENT: Obtenir des avis Google")

    if d.get("opening_hours", {}).get("weekday_text"): score += 10
    else: issues.append("❌ Horaires non renseignés"); recs.append("Ajouter les horaires d'ouverture")

    status = d.get("business_status", "UNKNOWN")
    if status == "OPERATIONAL": score += 10
    elif status == "CLOSED_TEMPORARILY": issues.append("⚠️ Établissement temporairement fermé")
    elif status == "CLOSED_PERMANENTLY": issues.append("❌ Établissement fermé définitivement")

    grade = "A" if score >= 80 else "B" if score >= 60 else "C" if score >= 40 else "D" if score >= 20 else "F"
    priority = "HAUTE" if score < 40 else "MOYENNE" if score < 60 else "BASSE"

    return json.dumps({
        "name": d.get("name"),
        "address": d.get("formatted_address"),
        "audit_date": datetime.now().isoformat(),
        "score": f"{score}/100",
        "grade": grade,
        "rating": rating,
        "total_reviews": n_reviews,
        "has_website": bool(website),
        "website": website or "Aucun",
        "has_phone": bool(d.get("formatted_phone_number")),
        "issues": issues,
        "recommendations": recs,
        "priority": priority,
    }, ensure_ascii=False, indent=2)


@mcp.tool()
def find_seo_opportunities(business_type: str, city: str, postal_code: str = "", country: str = "France", top_n: int = 5) -> str:
    """
    Identifie les établissements avec le plus faible score SEO dans une zone.
    Idéal pour trouver des prospects pour Brendaboxia.

    Args:
        business_type: Type d'établissement (ex: "restaurant", "coiffeur")
        city: Ville cible
        postal_code: Code postal
        country: Pays (défaut: France)
        top_n: Nombre de pires établissements à retourner (défaut: 5)

    Returns:
        Liste des N établissements les plus faibles avec évaluation rapide et opportunité SEO
    """
    location = f"{city} {postal_code} {country}".strip()
    results = _places_search(business_type, location)
    if results and "error" in results[0]:
        return json.dumps(results[0], ensure_ascii=False, indent=2)

    rated = sorted([r for r in results if r["rating"] is not None], key=lambda x: (x["rating"], x["total_reviews"]))
    unrated = [r for r in results if r["rating"] is None]
    worst = (unrated + rated)[:top_n]

    output = []
    for i, b in enumerate(worst, 1):
        rating = b.get("rating")
        reviews = b.get("total_reviews", 0)
        flags = []
        if rating is None: flags.append("🔴 Aucune note")
        elif rating < 3.5: flags.append(f"🔴 Note très basse ({rating}/5)")
        elif rating < 4.0: flags.append(f"🟡 Note moyenne ({rating}/5)")
        if reviews < 5: flags.append(f"🔴 Très peu d'avis ({reviews})")
        elif reviews < 15: flags.append(f"🟡 Peu d'avis ({reviews})")
        opportunity = "HAUTE" if (rating is None or (isinstance(rating, float) and rating < 3.5) or reviews < 10) else "MOYENNE"
        output.append({"rank": i, "name": b.get("name"), "address": b.get("address"), "rating": rating, "total_reviews": reviews, "place_id": b.get("place_id"), "flags": flags, "seo_opportunity": opportunity})

    return json.dumps({"search": f"{business_type} — {location}", "total_found": len(results), "prospects": output, "timestamp": datetime.now().isoformat()}, ensure_ascii=False, indent=2)


@mcp.tool()
def check_nap_consistency(business_name: str, place_id: str) -> str:
    """
    Vérifie la cohérence NAP (Nom, Adresse, Téléphone) d'un établissement depuis Google Places.
    Utile pour auditer les fiches Olano et autres clients.

    Args:
        business_name: Nom attendu de l'établissement
        place_id: Google Place ID

    Returns:
        Rapport de cohérence NAP avec alertes si des données sont manquantes ou incohérentes
    """
    d = _place_details(place_id)
    if "error" in d:
        return json.dumps(d, ensure_ascii=False, indent=2)

    actual_name = d.get("name", "")
    address = d.get("formatted_address", "")
    phone = d.get("formatted_phone_number", "")

    alerts = []
    if business_name.lower() not in actual_name.lower():
        alerts.append(f"⚠️ Nom différent — attendu: '{business_name}', trouvé: '{actual_name}'")
    if not address:
        alerts.append("❌ Adresse absente dans Google")
    if not phone:
        alerts.append("❌ Téléphone absent dans Google")

    return json.dumps({
        "checked_name": business_name,
        "google_name": actual_name,
        "address": address or "MANQUANT",
        "phone": phone or "MANQUANT",
        "website": d.get("website", "MANQUANT"),
        "nap_complete": bool(actual_name and address and phone),
        "alerts": alerts,
        "status": "✅ NAP cohérent" if not alerts else "⚠️ Problèmes détectés",
        "audit_date": datetime.now().isoformat(),
    }, ensure_ascii=False, indent=2)


@mcp.tool()
def search_serpapi(query: str, engine: str = "bing", location: str = "") -> str:
    """
    Recherche via SerpApi (Bing, Apple Maps, etc.) pour vérifier les présences multi-plateformes.

    Args:
        query: Le terme de recherche (ex: "Olano Saint-Jean-de-Luz")
        engine: Moteur de recherche (ex: "bing", "apple_maps", "google", "yelp")
        location: Localisation optionnelle à cibler (ex: "Saint-Jean-de-Luz, France")

    Returns:
        Résultats pertinents pour l'audit (Organic ou Local)
    """
    params = {}
    if location:
        params["location"] = location

    res = _serpapi_req(engine, query, **params)
    if "error" in res:
        return json.dumps(res, ensure_ascii=False, indent=2)

    out_results = []
    # Bing Local / Google Local
    if "local_results" in res:
        local = res["local_results"]
        if isinstance(local, list):
            out_results = [{"title": r.get("title"), "address": r.get("address") or r.get("snippet"), "phone": r.get("phone"), "rating": r.get("rating")} for r in local[:5]]
        else:
            out_results = local
    # Apple maps / Yelp etc can be different, fallback to organic
    elif "organic_results" in res:
        out_results = [{"title": r.get("title"), "link": r.get("link"), "snippet": r.get("snippet")} for r in res["organic_results"][:5]]

    out = {
        "engine": engine,
        "query": query,
        "location_used": location,
        "results": out_results if out_results else "Aucun résultat structuré direct, vérifiez les paramètres d'API.",
    }
    return json.dumps(out, ensure_ascii=False, indent=2)


@mcp.tool()
def audit_cross_platform_nap(place_id: str) -> str:
    """
    Vérifie la présence et la cohérence NAP d'un établissement sur Google, Bing, et Apple Maps.
    Utilise les coordonnées GPS exactes de Google pour forcer la recherche Apple Maps dans le rayon.

    Args:
        place_id: Le Google Place ID de l'établissement de référence.

    Returns:
        Rapport consolidé avec les données structurées Google, Bing Local et Apple Maps.
    """
    d = _place_details(place_id)
    if "error" in d:
        return json.dumps(d, ensure_ascii=False, indent=2)

    name = d.get("name", "")
    address = d.get("formatted_address", "")
    phone = d.get("formatted_phone_number", "")
    loc = d.get("geometry", {}).get("location", {})
    lat = loc.get("lat")
    lng = loc.get("lng")

    report = {
        "google_baseline": {
            "name": name,
            "address": address,
            "phone": phone,
            "coordinates": f"{lat},{lng}" if lat and lng else "Manquantes"
        },
        "bing_maps": None,
        "apple_maps": None
    }

    # BING LOCAL - on renforce avec nom + adresse
    bing_res = _serpapi_req("bing", query=f"{name} {address}")
    if isinstance(bing_res.get("local_results"), list):
        report["bing_maps"] = [{"id": "bing_local", "title": r.get("title"), "address": r.get("address") or r.get("snippet"), "phone": r.get("phone")} for r in bing_res["local_results"][:3]]
    elif isinstance(bing_res.get("local_results"), dict):
        report["bing_maps"] = [bing_res["local_results"]]
    else:
        report["bing_maps"] = f"Pas de fiche locale Bing stricte trouvée. Essayer de vérifier manuellement le domaine."

    # APPLE MAPS - nécessite ll=@lat,lng,14z
    if lat and lng:
        apple_res = _serpapi_req("apple_maps", query=name, type="search", ll=f"@{lat},{lng},14z")
        if isinstance(apple_res.get("local_results"), list):
             report["apple_maps"] = [{"id": "apple", "title": r.get("title"), "address": r.get("address"), "phone": r.get("phone")} for r in apple_res["local_results"][:3]]
        elif isinstance(apple_res.get("local_results"), dict):
             report["apple_maps"] = [apple_res["local_results"]]
        else:
             report["apple_maps"] = "Aucun point de vente OLANO identifié avec précision par Apple Maps dans ce rayon GPS."
    else:
        report["apple_maps"] = "Coordonnées GPS Google absentes, test Apple Maps impossible."

    return json.dumps(report, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    mcp.run()
