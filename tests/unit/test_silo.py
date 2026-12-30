import pytest
import responses
from responses import matchers

import main
import silo

API = "http://silo.test/api/v2"


@pytest.fixture(autouse=True)
def silo_settings(monkeypatch):
    monkeypatch.setattr(silo, "SILO_URL", "http://silo.test")
    monkeypatch.setattr(silo, "SILO_API_KEY", "key")
    monkeypatch.setattr(silo, "SILO_LIBRARY_ID", "4")


@responses.activate
def test_get_items_follows_the_cursor_for_movies_and_series():
    def page(params, items, cursor=None):
        responses.get(f"{API}/admin/catalog/items",
                      json={"items": items, "page": {"has_more": bool(cursor), "next_cursor": cursor}},
                      match=[matchers.query_param_matcher({"library_id": "4", "limit": 200, **params})])

    page({"type": "movie"}, [{"content_id": "m1", "title": "One"}], "next")
    page({"type": "movie", "cursor": "next"}, [{"content_id": "m2", "title": "Two"}])
    page({"type": "series"}, [{"content_id": "s1", "title": "Show"}])

    assert silo.get_items() == [
        {"Id": "m1", "Name": "One", "Type": "Movie"},
        {"Id": "m2", "Name": "Two", "Type": "Movie"},
        {"Id": "s1", "Name": "Show", "Type": "Series"},
    ]


@pytest.mark.parametrize(("poster_url", "fetched"), [
    ("/api/v2/artwork/a.webp?sig=x", "http://silo.test/api/v2/artwork/a.webp?sig=x"),
    ("https://cdn.test/a.jpg", "https://cdn.test/a.jpg"),
])
@responses.activate
def test_download_poster_never_sends_the_key_with_the_image_request(poster_url, fetched):
    responses.get(f"{API}/catalog/items/m1", json={"poster_url": poster_url},
                  match=[matchers.header_matcher({"X-Profile-Id": "p1", "Authorization": "Bearer key"})])
    responses.get(fetched, body=b"image")

    assert silo.download_poster("m1", "p1") == b"image"
    assert "Authorization" not in responses.calls[1].request.headers


@pytest.mark.parametrize(("library_id", "expected"), [("4", True), ("9", False)])
@responses.activate
def test_library_exists(monkeypatch, library_id, expected):
    monkeypatch.setattr(silo, "SILO_LIBRARY_ID", library_id)
    responses.get(f"{API}/libraries", json={"items": [{"id": "4", "name": "Kino", "type": "movies"}]})

    assert silo.library_exists() is expected


@pytest.mark.parametrize(("settings", "expected"), [
    ({"URL": "u", "KEY": "k"}, True),
    ({"URL": "", "KEY": ""}, False),
])
def test_is_configured(settings, expected):
    assert main.is_configured(settings) is expected


def test_is_configured_names_the_missing_setting():
    with pytest.raises(SystemExit, match="missing: KEY"):
        main.is_configured({"URL": "u", "KEY": ""})


@pytest.mark.parametrize(("jellyfin", "with_silo", "expected"), [
    (True, True, ["jellyfin", "silo"]),
    (True, False, ["jellyfin"]),
    (False, True, ["silo"]),
])
def test_main_runs_only_the_configured_servers(monkeypatch, jellyfin, with_silo, expected):
    ran = []
    monkeypatch.setattr(main.time, "sleep", lambda _: None)
    monkeypatch.setattr(main, "JELLYFIN_ENABLED", jellyfin)
    monkeypatch.setattr(main, "SILO_ENABLED", with_silo)
    monkeypatch.setattr(main, "process_jellyfin", lambda: ran.append("jellyfin"))
    monkeypatch.setattr(main, "process_silo", lambda: ran.append("silo"))

    main.main()

    assert ran == expected
