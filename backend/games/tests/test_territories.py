from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import RestrictedError
from django.test import TestCase

from games.map_validation import game_map_errors, is_complete_map
from games.models import Capital, GamePlayer, Territory
from games.tests.factories import (
    build_project_map,
    create_game,
    create_player,
    create_territory,
    create_user,
)


class TerritoryFieldTests(TestCase):
    def setUp(self):
        self.game = create_game()

    def test_defaults(self):
        territory = create_territory(self.game, "skali", "Скали")
        self.assertEqual(territory.score, 0)
        self.assertIsNone(territory.owner)

    def test_name_and_slug_are_normalized(self):
        territory = create_territory(self.game, "  Zhitno-Pole ", "  Житно   поле ")
        self.assertEqual(territory.slug, "zhitno-pole")
        self.assertEqual(territory.name, "Житно поле")

    def test_empty_name_or_slug_is_rejected(self):
        with self.assertRaises(ValidationError):
            create_territory(self.game, "skali", "   ")
        with self.assertRaises(ValidationError):
            create_territory(self.game, "   ", "Скали")

    def test_invalid_slug_format_is_rejected(self):
        with self.assertRaises(ValidationError):
            create_territory(self.game, "bad slug", "Скали")

    def test_slug_is_unique_in_a_game(self):
        create_territory(self.game, "skali", "Скали")
        with self.assertRaises(ValidationError):
            create_territory(self.game, "SKALI", "Други скали")

    def test_name_is_unique_in_a_game_ignoring_case(self):
        create_territory(self.game, "sofia", "Средец")
        with self.assertRaises(ValidationError):
            create_territory(self.game, "sredets", "СРЕДЕЦ")

    def test_database_rejects_duplicate_slug(self):
        create_territory(self.game, "skali", "Скали")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Territory.objects.bulk_create([Territory(game=self.game, slug="skali", name="X")])

    def test_same_names_are_allowed_in_different_games(self):
        other = create_game(created_by=create_user("other-host"))
        create_territory(self.game, "skali", "Скали")
        create_territory(other, "skali", "Скали")
        self.assertEqual(Territory.objects.filter(slug="skali").count(), 2)

    def test_negative_score_is_rejected(self):
        territory = create_territory(self.game, "skali", "Скали")
        territory.score = -1
        with self.assertRaises(ValidationError):
            territory.save()

    def test_territory_cannot_move_to_another_game(self):
        territory = create_territory(self.game, "skali", "Скали")
        territory.game = create_game(created_by=create_user("other-host"))
        with self.assertRaises(ValidationError):
            territory.save()


class NeighborTests(TestCase):
    def setUp(self):
        self.game = create_game()
        self.a = create_territory(self.game, "a", "A")
        self.b = create_territory(self.game, "b", "B")

    def test_neighbours_are_symmetric(self):
        self.a.neighbors.add(self.b)
        self.assertIn(self.a, self.b.neighbors.all())

    def test_adding_reverse_link_does_not_duplicate(self):
        self.a.neighbors.add(self.b)
        self.b.neighbors.add(self.a)
        self.assertEqual(self.a.neighbors.count(), 1)

    def test_self_reference_is_rejected(self):
        with self.assertRaises(ValidationError):
            self.a.neighbors.add(self.a)

    def test_neighbour_from_another_game_is_rejected(self):
        other = create_territory(create_game(created_by=create_user("h2")), "c", "C")
        with self.assertRaises(ValidationError):
            self.a.neighbors.add(other)


class OwnershipTests(TestCase):
    def setUp(self):
        self.game = create_game()
        self.player = create_player(self.game)
        self.territory = create_territory(self.game, "skali", "Скали")

    def test_owner_from_same_game(self):
        self.territory.owner = self.player
        self.territory.save()
        self.assertEqual(list(self.player.territories.all()), [self.territory])

    def test_owner_from_another_game_is_rejected(self):
        other_game = create_game(created_by=create_user("h2"))
        stranger = create_player(other_game, user=create_user("stranger"))
        self.territory.owner = stranger
        with self.assertRaises(ValidationError):
            self.territory.save()

    def test_player_owning_territory_cannot_change_game(self):
        self.territory.owner = self.player
        self.territory.save()
        self.player.game = create_game(created_by=create_user("h2"))
        with self.assertRaises(ValidationError):
            self.player.save()

    def test_owner_cannot_be_deleted_directly(self):
        self.territory.owner = self.player
        self.territory.save()
        with self.assertRaises(RestrictedError):
            self.player.delete()


class CapitalTests(TestCase):
    def setUp(self):
        self.game = create_game()
        self.player = create_player(self.game)
        self.territory = create_territory(self.game, "skali", "Скали", owner=self.player)

    def make_capital(self, **kwargs):
        return Capital.objects.create(territory=self.territory, player=self.player, **kwargs)

    def test_default_health_and_game(self):
        capital = self.make_capital()
        self.assertEqual(capital.health, 3)
        self.assertEqual(capital.game, self.game)

    def test_health_bounds(self):
        capital = self.make_capital(health=0)
        self.assertEqual(capital.health, 0)
        capital.health = 4
        with self.assertRaises(ValidationError):
            capital.save()

    def test_health_zero_keeps_the_record(self):
        capital = self.make_capital()
        capital.health = 0
        capital.save()
        self.assertEqual(self.player.get_capital(), capital)
        self.territory.refresh_from_db()
        self.assertEqual(self.territory.owner, self.player)

    def test_capital_territory_must_be_owned_by_player(self):
        free = create_territory(self.game, "dunavia", "Дунавия")
        with self.assertRaises(ValidationError):
            Capital.objects.create(territory=free, player=self.player)

    def test_player_from_another_game_is_rejected(self):
        stranger = create_player(create_game(created_by=create_user("h2")), user=create_user("s"))
        with self.assertRaises(ValidationError):
            Capital.objects.create(territory=self.territory, player=stranger)

    def test_one_capital_per_player_and_per_territory(self):
        self.make_capital()
        second = create_territory(self.game, "dunavia", "Дунавия", owner=self.player)
        with self.assertRaises(ValidationError):
            Capital.objects.create(territory=second, player=self.player)

    def test_capital_owner_cannot_change(self):
        self.make_capital()
        other = create_player(self.game, user=create_user("p2"), player_order=2)
        self.territory.owner = other
        with self.assertRaises(ValidationError):
            self.territory.save()

    def test_capital_links_cannot_change(self):
        capital = self.make_capital()
        capital.territory = create_territory(self.game, "dunavia", "Дунавия", owner=self.player)
        with self.assertRaises(ValidationError):
            capital.save()

    def test_missing_capital_returns_none_without_creating(self):
        self.assertIsNone(self.player.get_capital())
        self.assertEqual(Capital.objects.count(), 0)

    def test_deleting_game_removes_territories_and_capitals(self):
        self.make_capital()
        self.game.delete()
        self.assertEqual(Territory.objects.count(), 0)
        self.assertEqual(Capital.objects.count(), 0)
        self.assertEqual(GamePlayer.objects.count(), 0)

    def test_player_with_capital_cannot_be_deleted_directly(self):
        self.make_capital()
        with self.assertRaises(RestrictedError):
            self.player.delete()


class GameMapValidationTests(TestCase):
    def setUp(self):
        self.game = create_game()

    def test_empty_map_is_not_complete(self):
        self.assertFalse(is_complete_map(self.game))
        self.assertIn("no territories", game_map_errors(self.game)[0])

    def test_full_project_map_is_complete(self):
        build_project_map(self.game)
        self.assertEqual(game_map_errors(self.game), [])

    def test_partial_map_is_not_complete(self):
        build_project_map(self.game)
        Territory.objects.get(game=self.game, slug="tsarevo").delete()
        errors = game_map_errors(self.game)
        self.assertTrue(any("Missing territories: tsarevo" in e for e in errors))

    def test_missing_and_extra_edges_are_reported(self):
        territories = build_project_map(self.game)
        territories["skali"].neighbors.remove(territories["dunavia"])
        territories["skali"].neighbors.add(territories["tsarevo"])
        errors = game_map_errors(self.game)
        self.assertIn("Missing adjacency: dunavia-skali.", errors)
        self.assertIn("Unexpected adjacency: skali-tsarevo.", errors)

    def test_wrong_name_is_reported(self):
        territories = build_project_map(self.game)
        territory = territories["skali"]
        territory.name = "Скалите"
        territory.save()
        self.assertTrue(any("'skali' is named" in e for e in game_map_errors(self.game)))

    def test_validation_does_not_change_data(self):
        build_project_map(self.game)
        before = Territory.objects.count()
        game_map_errors(self.game)
        self.assertEqual(Territory.objects.count(), before)
        self.assertEqual(Capital.objects.count(), 0)
        self.game.refresh_from_db()
        self.assertEqual(self.game.status, "waiting")

    def test_games_have_independent_maps(self):
        other = create_game(created_by=create_user("h2"))
        build_project_map(self.game)
        build_project_map(other)
        self.assertTrue(is_complete_map(self.game))
        self.assertTrue(is_complete_map(other))
        self.assertEqual(Territory.objects.filter(game=other).count(), 12)
