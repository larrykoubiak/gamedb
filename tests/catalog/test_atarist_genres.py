import pytest

from gamedb.catalog.atarist_genres import atarist_genre
from gamedb.catalog.computer_publication import _game


@pytest.mark.parametrize("value, expected", [
    ("Adventure - RPG (3-D)", "Role-Playing"),
    ("Adventure - Point and Click", "Graphic Adventure"),
    ("Arcade - Fighting", "Fighting"),
    ("Arcade - Beat'em Up!", "Beat 'em Up"),
    ("Arcade - Platformer (Scrolling)", "Platform"),
    ("Shoot'em Up! - Vertical Scrolling", "Shoot 'em Up"),
    ("Adventure / Arcade - 2-D", "Action-Adventure"),
    ("Sports - Soccer", "Sports"),
    ("Education - Quiz", "Education"),
    ("Brain - Trivia / Quiz", "Quiz"),
    ("Strategy - Wargame", "Wargame"),
    ("Unmapped - Category", "Unmapped - Category"),
])
def test_st_categories(value, expected):
    assert atarist_genre(value) == expected


def test_st_groups_multiple_editions_without_rewriting_provider_labels():
    labels = ["Adventure - RPG (2-D)", "Adventure - RPG (3-D)"]
    records = {str(n): {"title": "Game", "url": "https://www.atarimania.com/game",
                        "artwork": [], "fields": {"Genre": [label]}} for n, label in enumerate(labels)}
    work = {"key": "1" * 32, "title": "Game", "names": [], "recordIds": list(records), "releases": []}
    game = _game(work, {"platform": "atarist", "records": records})
    assert game["genres"] == ["Role-Playing"]
    assert game["sourceGenres"] == labels
    assert [row["fields"]["Genre"][0] for row in game["editions"]] == labels
    assert _game(work, {"platform": "atari8", "records": records})["genres"] == labels
