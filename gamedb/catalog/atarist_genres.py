"""Map Atari ST categories to the shared GameDB genre names."""

# Atarimania uses the same separator for subgenres, named games, sports,
# subjects and camera angles. Split only this provider's known ST categories.
_ST_FAMILIES = {
    "Adventure": "Adventure", "Adventure / Arcade": "Action-Adventure",
    "Arcade": "Action", "Board Game": "Board Game", "Brain": "Puzzle",
    "Cards": "Card Game", "Education": "Education", "Gambling": "Casino",
    "Miscellaneous": "Miscellaneous", "Pinball": "Pinball", "Racing": "Racing",
    "Shoot'em Up!": "Shoot 'em Up", "Simulation": "Simulation", "Sports": "Sports",
    "Strategy": "Strategy", "Various": "Miscellaneous",
}
_ST_SUBGENRES = {
    "Adventure - RPG": "Role-Playing",
    "Adventure - Point and Click": "Graphic Adventure",
    "Adventure - Text": "Text Adventure",
    "Adventure - Text / Graphics": "Text Adventure",
    "Arcade - Beat'em Up!": "Beat 'em Up",
    "Arcade - Fighting": "Fighting",
    "Arcade - Logical": "Puzzle",
    "Arcade - Maze": "Maze",
    "Arcade - Pac-Man": "Maze",
    "Arcade - Platformer": "Platform",
    "Arcade - Robbo": "Puzzle",
    "Board Game - Jigsaw": "Puzzle",
    "Board Game - Trivia": "Quiz",
    "Brain - Connect Four": "Board Game",
    "Brain - Tic-Tac-Toe": "Board Game",
    "Brain - Trivia / Quiz": "Quiz",
    "Strategy - Wargame": "Wargame",
}


def atarist_genre(value):
    family = value.partition(" - ")[0]
    return _ST_SUBGENRES.get(value.partition(" (")[0], _ST_FAMILIES.get(family, value))
