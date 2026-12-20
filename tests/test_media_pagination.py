from types import SimpleNamespace
import uuid

from app import main


class QueryArgs(dict):
    def get(self, key, default=None, type=None):
        value = super().get(key, default)
        if type is not None:
            try:
                return type(value)
            except (TypeError, ValueError):
                return default
        return value


def test_media_search_paginates_combined_images_and_videos(monkeypatch):
    marker = "mediaregression" + uuid.uuid4().hex
    with main.conn() as db:
        for n, added in ((1, 10), (2, 20)):
            db.execute(
                "INSERT INTO images(url,source_page,title,filename,source,local_path,added_at,discovery_method) VALUES(?,?,?,?,?,?,?,?)",
                (f"https://example.invalid/{marker}-{n}.jpg", "https://example.invalid/", f"{marker} {n}", f"{marker}-{n}.jpg", "web", None, added, "test"),
            )
        for n, added in ((3, 30), (4, 40)):
            db.execute(
                "INSERT INTO videos(url,source_page,title,filename,source,local_path,added_at) VALUES(?,?,?,?,?,?,?)",
                (f"https://example.invalid/{marker}-{n}.mp4", "https://example.invalid/", f"{marker} {n}", f"{marker}-{n}.mp4", "web", None, added),
            )

    monkeypatch.setattr(main, "request", SimpleNamespace(args=QueryArgs({
        "q": marker, "source": "all", "kind": "all", "discovered": "all",
        "sort": "oldest", "limit": "2", "offset": "1",
    })))
    monkeypatch.setattr(main, "jsonify", lambda **kwargs: kwargs)
    result = main.media_search()

    assert result["total"] == 4
    assert result["images"] == 2
    assert result["videos"] == 2
    assert [item["title"] for item in result["results"]] == [f"{marker} 2", f"{marker} 3"]
