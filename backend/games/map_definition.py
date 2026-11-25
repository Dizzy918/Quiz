"""The single project map used by every game.

The map is a logical graph: each territory is a node and each pair in
``ADJACENCIES`` is one undirected edge. An edge is listed exactly once;
``("skali", "dunavia")`` already means that both territories are neighbours.

The layout is a 3 x 4 grid, so every territory touches the ones directly
left/right and above/below it:

    skali    - dunavia - zhitno-pole - kaliakra
      |          |           |            |
    sredets  - balkania - madara     - pelikania
      |          |           |            |
    pirina   - ezera    - leventa    - tsarevo

This module only describes the map. Games get their own Territory records
from it when they are initialized (M05).
"""

TERRITORIES = [
    ("skali", "Скали"),
    ("dunavia", "Дунавия"),
    ("zhitno-pole", "Житно поле"),
    ("kaliakra", "Калиакра"),
    ("sredets", "Средец"),
    ("balkania", "Балкания"),
    ("madara", "Мадара"),
    ("pelikania", "Пеликания"),
    ("pirina", "Пирина"),
    ("ezera", "Езера"),
    ("leventa", "Левента"),
    ("tsarevo", "Царево"),
]

ADJACENCIES = [
    # rows
    ("skali", "dunavia"),
    ("dunavia", "zhitno-pole"),
    ("zhitno-pole", "kaliakra"),
    ("sredets", "balkania"),
    ("balkania", "madara"),
    ("madara", "pelikania"),
    ("pirina", "ezera"),
    ("ezera", "leventa"),
    ("leventa", "tsarevo"),
    # columns
    ("skali", "sredets"),
    ("sredets", "pirina"),
    ("dunavia", "balkania"),
    ("balkania", "ezera"),
    ("zhitno-pole", "madara"),
    ("madara", "leventa"),
    ("kaliakra", "pelikania"),
    ("pelikania", "tsarevo"),
]

# One valid choice of three capitals: no two of them are neighbours.
EXAMPLE_CAPITALS = ("skali", "kaliakra", "ezera")
