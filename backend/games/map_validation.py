"""Validation of the project map definition and of a game's territories.

Every function here only reads data. Nothing is created or changed.
"""

import re
from itertools import combinations

from django.core.exceptions import ValidationError

from . import map_definition

ALLOWED_TERRITORY_COUNTS = (9, 12, 15, 18, 21)
MIN_NEIGHBORS = 2
SLUG_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def normalize_name(value):
    """Trim the name and collapse inner whitespace to single spaces."""
    return " ".join((value or "").split())


def name_key(value):
    """Key used to compare names: normalized and case-insensitive."""
    return normalize_name(value).casefold()


def normalize_slug(value):
    """Slugs are stored trimmed and in lower case."""
    return (value or "").strip().lower()


def edge(a, b):
    """An undirected edge: (a, b) and (b, a) give the same value."""
    return frozenset((a, b))


def definition_errors(territories, adjacencies):
    """Return a list of problems with a map definition (empty when valid).

    ``territories`` is a list of (slug, name) pairs and ``adjacencies`` a list
    of (slug, slug) pairs, each describing one undirected edge.
    """
    errors = []

    if len(territories) not in ALLOWED_TERRITORY_COUNTS:
        errors.append(
            f"The map must have 9, 12, 15, 18 or 21 territories, got {len(territories)}."
        )

    slugs = set()
    names = set()
    for slug, name in territories:
        clean_slug = normalize_slug(slug)
        if not clean_slug:
            errors.append("A territory has an empty slug.")
        elif not SLUG_PATTERN.match(clean_slug):
            errors.append(f"Slug '{slug}' may only use a-z, 0-9 and single dashes.")
        elif clean_slug in slugs:
            errors.append(f"Slug '{clean_slug}' is used more than once.")
        slugs.add(clean_slug)

        key = name_key(name)
        if not key:
            errors.append(f"Territory '{slug}' has an empty name.")
        elif key in names:
            errors.append(f"Name '{normalize_name(name)}' is used more than once.")
        names.add(key)

    neighbors = {slug: set() for slug in slugs}
    seen_edges = set()
    for a, b in adjacencies:
        a, b = normalize_slug(a), normalize_slug(b)
        missing = [slug for slug in (a, b) if slug not in neighbors]
        if missing:
            errors.append(f"Adjacency {a}-{b} points to an unknown territory.")
            continue
        if a == b:
            errors.append(f"Territory '{a}' cannot be its own neighbour.")
            continue
        if edge(a, b) in seen_edges:
            errors.append(f"Adjacency {a}-{b} is listed more than once.")
            continue
        seen_edges.add(edge(a, b))
        neighbors[a].add(b)
        neighbors[b].add(a)

    for slug, adjacent in neighbors.items():
        if len(adjacent) < MIN_NEIGHBORS:
            errors.append(
                f"Territory '{slug}' needs at least {MIN_NEIGHBORS} neighbours, "
                f"has {len(adjacent)}."
            )

    if neighbors and not _is_connected(neighbors):
        errors.append("The map is not connected.")

    if neighbors and find_independent_triple(neighbors) is None:
        errors.append(
            "The map needs three territories with no adjacency between any of them."
        )

    return errors


def _is_connected(neighbors):
    start = next(iter(neighbors))
    visited = {start}
    stack = [start]
    while stack:
        for nxt in neighbors[stack.pop()]:
            if nxt not in visited:
                visited.add(nxt)
                stack.append(nxt)
    return len(visited) == len(neighbors)


def find_independent_triple(neighbors):
    """Return three territories with no edge between them, or None."""
    for triple in combinations(sorted(neighbors), 3):
        if all(b not in neighbors[a] for a, b in combinations(triple, 2)):
            return triple
    return None


def validate_definition(
    territories=map_definition.TERRITORIES,
    adjacencies=map_definition.ADJACENCIES,
):
    errors = definition_errors(territories, adjacencies)
    if errors:
        raise ValidationError(errors)


def expected_map():
    """The project map as ({slug: name}, {edge, ...})."""
    names = {
        normalize_slug(slug): normalize_name(name)
        for slug, name in map_definition.TERRITORIES
    }
    edges = {
        edge(normalize_slug(a), normalize_slug(b))
        for a, b in map_definition.ADJACENCIES
    }
    return names, edges


def game_map_errors(game):
    """Compare the territories of ``game`` with the project definition.

    An empty or partial map is reported as incomplete; this is a normal state
    for a game that has not been initialized yet.
    """
    from .models import Territory

    expected_names, expected_edges = expected_map()
    territories = list(Territory.objects.filter(game=game).prefetch_related("neighbors"))

    if not territories:
        return ["The game has no territories yet."]

    errors = []
    actual_names = {territory.slug: territory.name for territory in territories}

    missing = sorted(set(expected_names) - set(actual_names))
    extra = sorted(set(actual_names) - set(expected_names))
    if missing:
        errors.append(f"Missing territories: {', '.join(missing)}.")
    if extra:
        errors.append(f"Unknown territories: {', '.join(extra)}.")

    for slug in sorted(set(expected_names) & set(actual_names)):
        if name_key(actual_names[slug]) != name_key(expected_names[slug]):
            errors.append(
                f"Territory '{slug}' is named '{actual_names[slug]}', "
                f"expected '{expected_names[slug]}'."
            )

    actual_edges = set()
    for territory in territories:
        for neighbor in territory.neighbors.all():
            if neighbor.game_id != game.pk:
                errors.append(
                    f"Territory '{territory.slug}' has a neighbour from another game."
                )
            actual_edges.add(edge(territory.slug, neighbor.slug))

    for missing_edge in sorted(expected_edges - actual_edges, key=sorted):
        errors.append(f"Missing adjacency: {'-'.join(sorted(missing_edge))}.")
    for extra_edge in sorted(actual_edges - expected_edges, key=sorted):
        errors.append(f"Unexpected adjacency: {'-'.join(sorted(extra_edge))}.")

    return errors


def is_complete_map(game):
    return not game_map_errors(game)
