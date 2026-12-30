import os
from typing import Dict, List, Optional
from urllib.parse import quote, urljoin

import requests

SILO_URL = os.environ.get("SILO_URL", "").rstrip("/")
SILO_API_KEY = os.environ.get("SILO_API_KEY", "")
SILO_LIBRARY_ID = os.environ.get("SILO_LIBRARY_ID", "")

ITEM_TYPES = {"movie": "Movie", "series": "Series"}


def _headers() -> Dict[str, str]:
    return {"Authorization": f"Bearer {SILO_API_KEY}"}


def _get(path: str, params: Optional[Dict] = None, headers: Optional[Dict] = None) -> Dict:
    response = requests.get(f"{SILO_URL}/api/v2{path}", params=params,
                            headers={**_headers(), **(headers or {})}, timeout=30)
    response.raise_for_status()
    return response.json()


def library_exists() -> bool:
    """
    List all Silo libraries and check that the target library is one of them
    """
    try:
        libraries = _get("/libraries").get("items") or []
    except requests.RequestException as e:
        print(f"Error getting Silo libraries: {e}")
        return False

    print("Available Silo libraries:")
    for library in libraries:
        print(f"  {library['name']} ({library['type']}) - ID: {library['id']}")

    if any(library["id"] == SILO_LIBRARY_ID for library in libraries):
        return True
    print(f"⚠ Silo library {SILO_LIBRARY_ID} not found!")
    return False


def get_items() -> Optional[List[Dict]]:
    """
    Fetch all movies and series of the library, in the same shape as Jellyfin items
    """
    items = []
    try:
        for silo_type, item_type in ITEM_TYPES.items():
            params = {"library_id": SILO_LIBRARY_ID, "type": silo_type, "limit": 200}
            while True:
                data = _get("/admin/catalog/items", params)
                items += [{"Id": item["content_id"], "Name": item.get("title", "Unknown"), "Type": item_type}
                          for item in data.get("items") or []]
                cursor = data["page"].get("next_cursor")
                if not cursor:
                    break
                params["cursor"] = cursor
    except requests.RequestException as e:
        print(f"Error fetching items from Silo: {e}")
        return None
    print(f"✓ {len(items)} items found in Silo library {SILO_LIBRARY_ID}")
    return items


def get_profile_id() -> Optional[str]:
    """
    Silo serves full-size posters only to a profile, so use the account's primary one
    """
    try:
        profiles = _get("/profiles").get("items") or []
    except requests.RequestException as e:
        print(f"Error getting Silo profiles: {e}")
        return None
    return next((profile["id"] for profile in profiles if profile.get("is_primary")), None)


def download_poster(item_id: str, profile_id: str) -> Optional[bytes]:
    try:
        item = _get(f"/catalog/items/{quote(item_id, safe='')}",
                    {"image_size": "original"}, {"X-Profile-Id": profile_id})
        if not item.get("poster_url"):
            print(f" ✗ No poster in Silo for {item_id}")
            return None
        # Poster links are signed and may point to another host, so the API key stays out.
        response = requests.get(urljoin(f"{SILO_URL}/", item["poster_url"]), timeout=30)
        response.raise_for_status()
        return response.content
    except requests.RequestException as e:
        print(f" ✗ Error downloading Silo poster for {item_id}: {e}")
        return None


def upload_poster(item_id: str, image_data: bytes) -> bool:
    try:
        response = requests.post(
            f"{SILO_URL}/api/v2/admin/items/{quote(item_id, safe='')}/images/upload",
            headers=_headers(), data={"type": "poster"},
            files={"image": ("poster.jpg", image_data, "image/jpeg")}, timeout=60)
    except requests.RequestException as e:
        print(f" ✗ Error uploading to Silo: {e}")
        return False
    if not response.ok:
        print(f" ✗ Silo upload error: {response.status_code} - {response.text}")
    return response.ok
