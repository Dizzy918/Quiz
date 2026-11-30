from django.core.exceptions import ValidationError
from django.test import SimpleTestCase

from games import map_definition
from games.map_validation import (
    definition_errors,
    find_independent_triple,
    validate_definition,
)

# A small valid map: a ring of 9 territories.
RING = [(f"t{i}", f"Territory {i}") for i in range(9)]
RING_EDGES = [(f"t{i}", f"t{(i + 1) % 9}") for i in range(9)]


class ProjectMapTests(SimpleTestCase):
    def test_project_map_is_valid(self):
        validate_definition()

    def test_project_map_has_an_allowed_size(self):
        self.assertIn(len(map_definition.TERRITORIES), (9, 12, 15, 18, 21))

    def test_example_capitals_are_not_neighbours(self):
        edges = {frozenset(pair) for pair in map_definition.ADJACENCIES}
        a, b, c = map_definition.EXAMPLE_CAPITALS
        for pair in ((a, b), (a, c), (b, c)):
            self.assertNotIn(frozenset(pair), edges)


class DefinitionRuleTests(SimpleTestCase):
    def assertHasError(self, territories, edges, text):
        errors = definition_errors(territories, edges)
        self.assertTrue(
            any(text in error for error in errors), f"'{text}' not in {errors}"
        )

    def test_ring_is_valid(self):
        self.assertEqual(definition_errors(RING, RING_EDGES), [])

    def test_wrong_size(self):
        self.assertHasError(RING[:8], RING_EDGES[:7] + [("t7", "t0")], "9, 12, 15, 18 or 21")

    def test_duplicate_slug(self):
        territories = RING[:-1] + [("T0", "Other")]
        self.assertHasError(territories, RING_EDGES, "used more than once")

    def test_duplicate_name_ignores_case_and_spaces(self):
        territories = RING[:-1] + [("t8", "  territory   0 ")]
        self.assertHasError(territories, RING_EDGES, "Name 'territory 0' is used more than once")

    def test_empty_name_and_bad_slug(self):
        territories = RING[:-2] + [("t7", " "), ("bad slug", "Bad")]
        errors = definition_errors(territories, RING_EDGES)
        self.assertTrue(any("empty name" in e for e in errors))
        self.assertTrue(any("single dashes" in e for e in errors))

    def test_unknown_territory_in_adjacency(self):
        self.assertHasError(RING, RING_EDGES + [("t0", "nowhere")], "unknown territory")

    def test_self_reference(self):
        self.assertHasError(RING, RING_EDGES + [("t0", "t0")], "its own neighbour")

    def test_reversed_edge_is_a_duplicate(self):
        self.assertHasError(RING, RING_EDGES + [("t1", "t0")], "more than once")

    def test_territory_needs_two_neighbours(self):
        edges = [e for e in RING_EDGES if e != ("t8", "t0")]
        self.assertHasError(RING, edges, "at least 2 neighbours")

    def test_disconnected_map(self):
        # Two separate cycles: t0-t1-t2 and t3..t8.
        edges = [("t0", "t1"), ("t1", "t2"), ("t2", "t0")] + [
            (f"t{i}", f"t{i + 1}") for i in range(3, 8)
        ] + [("t8", "t3")]
        self.assertHasError(RING, edges, "not connected")

    def test_map_without_independent_triple(self):
        # Complete graph: every territory touches every other one.
        edges = [
            (f"t{i}", f"t{j}") for i in range(9) for j in range(i + 1, 9)
        ]
        self.assertHasError(RING, edges, "three territories")

    def test_find_independent_triple(self):
        neighbors = {"a": {"b"}, "b": {"a", "c"}, "c": {"b"}, "d": set()}
        self.assertEqual(find_independent_triple(neighbors), ("a", "c", "d"))

    def test_validate_definition_raises(self):
        with self.assertRaises(ValidationError):
            validate_definition(RING, [])
