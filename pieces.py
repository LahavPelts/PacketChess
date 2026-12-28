__author__ = 'lahav pelts'

# Draws the chess pieces from simple shapes, so the game needs no image files.
# Coordinates are on a 100 x 100 square with (0, 0) at the top left.

from functools import lru_cache

import pygame

WHITE, BLACK = (250, 246, 236), (44, 40, 40)

BASE = [("box", (24, 80, 52, 10)), ("shape", [(32, 72), (68, 72), (73, 81), (27, 81)])]

SHAPES = {
    "P": [("ball", (50, 36, 13)), ("shape", [(44, 44), (56, 44), (65, 74), (35, 74)]), ("box", (36, 47, 28, 6))],
    "R": [("shape", [(28, 20), (38, 20), (38, 28), (45, 28), (45, 20), (55, 20), (55, 28), (62, 28), (62, 20),
                     (72, 20), (72, 37), (64, 43), (66, 74), (34, 74), (36, 43), (28, 37)])],
    "N": [("shape", [(33, 74), (37, 61), (50, 50), (46, 47), (33, 55), (24, 51), (23, 42), (34, 30), (39, 14),
                     (47, 21), (60, 24), (69, 36), (73, 54), (70, 74)])],
    "B": [("ball", (50, 15, 5)), ("shape", [(50, 18), (60, 28), (65, 41), (60, 52), (40, 52), (35, 41), (40, 28)]),
          ("box", (36, 52, 28, 6)), ("shape", [(43, 56), (57, 56), (66, 74), (34, 74)])],
    "Q": [("ball", (21, 27, 5)), ("ball", (39, 19, 5)), ("ball", (61, 19, 5)), ("ball", (79, 27, 5)),
          ("shape", [(21, 27), (35, 48), (39, 19), (50, 44), (61, 19), (65, 48), (79, 27), (69, 74), (31, 74)])],
    "K": [("box", (47, 8, 6, 24)), ("box", (41, 13, 18, 6)),
          ("shape", [(50, 28), (58, 38), (70, 34), (79, 43), (69, 74), (31, 74), (21, 43), (30, 34), (42, 38)])],
}

# Lines drawn on top in the outline color
DETAILS = {
    "R": [((36, 45), (64, 45))],
    "N": [((43, 33), (47, 33))],
    "B": [((50, 28), (50, 42)), ((44, 35), (56, 35))],
    "Q": [((33, 62), (67, 62))],
    "K": [((33, 62), (67, 62))],
}


@lru_cache(maxsize=None)
def piece_image(letter: str, size: int) -> pygame.Surface:
    """Return a picture of a piece. Uppercase letters are white, lowercase are black."""
    fill, line = (WHITE, BLACK) if letter.isupper() else (BLACK, WHITE)
    big = size * 4                       # drawn large and scaled down, which smooths the edges
    unit = big / 100
    scale = lambda *numbers: tuple(round(n * unit) for n in numbers)

    silhouette = pygame.Surface((big, big), pygame.SRCALPHA)
    for kind, data in SHAPES[letter.upper()] + BASE:
        if kind == "ball":
            x, y, radius = scale(*data)
            pygame.draw.circle(silhouette, fill, (x, y), radius)
        elif kind == "box":
            pygame.draw.rect(silhouette, fill, scale(*data), border_radius=round(2 * unit))
        else:
            pygame.draw.polygon(silhouette, fill, [scale(*point) for point in data])

    # The outline is the same silhouette in the other color, stamped in a small circle around the piece
    edge = pygame.mask.from_surface(silhouette).to_surface(setcolor=line, unsetcolor=(0, 0, 0, 0))
    image = pygame.Surface((big, big), pygame.SRCALPHA)
    for step in range(24):
        offset = pygame.Vector2(2.2 * unit, 0).rotate(step * 15)
        image.blit(edge, (round(offset.x), round(offset.y)))
    image.blit(silhouette, (0, 0))
    for start, end in DETAILS.get(letter.upper(), []):
        pygame.draw.line(image, line, scale(*start), scale(*end), round(3 * unit))
    return pygame.transform.smoothscale(image, (size, size))
