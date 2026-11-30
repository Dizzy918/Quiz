from django.contrib.admin.sites import site
from django.test import RequestFactory, TestCase
from django.urls import reverse

from games.models import Capital, Territory
from games.tests.factories import create_game, create_player, create_territory, create_user


class TerritoryCapitalAdminTests(TestCase):
    def setUp(self):
        self.admin_user = create_user("admin")
        self.admin_user.is_staff = True
        self.admin_user.is_superuser = True
        self.admin_user.save()
        self.client.force_login(self.admin_user)
        self.request = RequestFactory().get("/")
        self.request.user = self.admin_user

    def test_changelists_work_without_games(self):
        for model in ("territory", "capital"):
            response = self.client.get(reverse(f"admin:games_{model}_changelist"))
            self.assertEqual(response.status_code, 200)

    def test_structure_cannot_be_added_or_deleted(self):
        for model in (Territory, Capital):
            model_admin = site._registry[model]
            self.assertFalse(model_admin.has_add_permission(self.request))
            self.assertFalse(model_admin.has_delete_permission(self.request))
            self.assertNotIn("delete_selected", model_admin.get_actions(self.request))

    def test_only_state_fields_are_editable(self):
        territory_admin = site._registry[Territory]
        capital_admin = site._registry[Capital]
        self.assertEqual(
            set(territory_admin.fields) - set(territory_admin.readonly_fields), {"score"}
        )
        self.assertEqual(
            set(capital_admin.fields) - set(capital_admin.readonly_fields), {"health"}
        )

    def test_invalid_health_is_rejected_in_admin(self):
        game = create_game()
        player = create_player(game)
        territory = create_territory(game, "skali", "Скали", owner=player)
        capital = Capital.objects.create(territory=territory, player=player)

        response = self.client.post(
            reverse("admin:games_capital_change", args=[capital.pk]), {"health": 7}
        )

        self.assertEqual(response.status_code, 200)
        capital.refresh_from_db()
        self.assertEqual(capital.health, 3)

    def test_changelist_with_data_and_filters(self):
        game = create_game()
        create_territory(game, "skali", "Скали")
        url = reverse("admin:games_territory_changelist")
        response = self.client.get(url, {"game__id__exact": game.pk, "q": "ska"})
        self.assertContains(response, "Скали")
