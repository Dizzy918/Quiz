import random

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models import Q
from django.db.models.functions import Lower
from django.db.models.signals import m2m_changed
from django.dispatch import receiver

from questions.models import AnswerOption, ChoiceQuestion, NumericQuestion

from .map_validation import SLUG_PATTERN, name_key, normalize_name, normalize_slug


class Game(models.Model):
    WAITING = "waiting"
    IN_PROGRESS = "in_progress"
    FINISHED = "finished"
    CANCELLED = "cancelled"

    STATUS_CHOICES = [
        (WAITING, "Waiting"),
        (IN_PROGRESS, "In Progress"),
        (FINISHED, "Finished"),
        (CANCELLED, "Cancelled"),
    ]

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_games",
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=WAITING)
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Game {self.pk} ({self.status})"


class GamePlayer(models.Model):
    RED = "red"
    BLUE = "blue"
    GREEN = "green"
    YELLOW = "yellow"

    COLOR_CHOICES = [
        (RED, "Red"),
        (BLUE, "Blue"),
        (GREEN, "Green"),
        (YELLOW, "Yellow"),
    ]

    game = models.ForeignKey(Game, on_delete=models.CASCADE, related_name="players")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="game_players",
    )
    player_order = models.PositiveSmallIntegerField()
    color = models.CharField(max_length=20, choices=COLOR_CHOICES, default=RED)
    score = models.IntegerField(default=0)
    is_active = models.BooleanField(default=True)
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["player_order"]
        constraints = [
            models.UniqueConstraint(
                fields=["game", "user"], name="unique_user_per_game"
            ),
            models.UniqueConstraint(
                fields=["game", "player_order"], name="unique_player_order_per_game"
            ),
        ]

    def __str__(self):
        return f"{self.user} in game {self.game_id}"

    def save(self, *args, **kwargs):
        if self.pk is not None:
            previous_game_id = (
                GamePlayer.objects.filter(pk=self.pk)
                .values_list("game_id", flat=True)
                .first()
            )
            if previous_game_id is not None and previous_game_id != self.game_id:
                if self.territories.exists() or Capital.objects.filter(player=self).exists():
                    raise ValidationError(
                        {"game": ["A player who owns territories cannot change game."]}
                    )
        super().save(*args, **kwargs)

    def get_capital(self):
        """The player's capital, or None when the player has none yet."""
        return Capital.objects.filter(player=self).select_related("territory").first()


class WaitingPlayer(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="waiting_entry",
    )
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["joined_at"]

    def __str__(self):
        return f"{self.user} waiting"

    @classmethod
    def busy_user_ids(cls):
        return GamePlayer.objects.filter(
            game__status__in=[Game.WAITING, Game.IN_PROGRESS, "active"]
        ).values_list("user_id", flat=True)

    @classmethod
    def can_wait(cls, user):
        return not GamePlayer.objects.filter(
            user=user,
            game__status__in=[Game.WAITING, Game.IN_PROGRESS, "active"],
        ).exists()

    @classmethod
    def enqueue(cls, user):
        if cls.objects.filter(user=user).exists():
            return False
        if not cls.can_wait(user):
            return False

        cls.objects.create(user=user)
        cls.try_form_game()
        return True

    @classmethod
    def withdraw(cls, user):
        deleted, _ = cls.objects.filter(user=user).delete()
        return deleted > 0

    @classmethod
    def try_form_game(cls):
        with transaction.atomic():
            eligible = list(
                cls.objects.select_for_update()
                .exclude(user_id__in=cls.busy_user_ids())
                .select_related("user")
            )
            if len(eligible) < 3:
                return None

            chosen = random.sample(eligible, 3)
            available_colors = [choice[0] for choice in GamePlayer.COLOR_CHOICES]
            chosen_colors = random.sample(available_colors, 3)

            game = Game.objects.create(
                created_by=chosen[0].user,
                status=Game.WAITING,
            )

            for order, (entry, color) in enumerate(zip(chosen, chosen_colors), start=1):
                GamePlayer.objects.create(
                    game=game,
                    user=entry.user,
                    player_order=order,
                    color=color,
                    score=0,
                )

            cls.objects.filter(pk__in=[entry.pk for entry in chosen]).delete()
            return game


class Round(models.Model):
    PENDING = "pending"
    OPEN = "open"
    CLOSED = "closed"
    EVALUATED = "evaluated"

    ROUND_STATUS_CHOICES = [
        (PENDING, "Pending"),
        (OPEN, "Open"),
        (CLOSED, "Closed"),
        (EVALUATED, "Evaluated"),
    ]

    CHOICE = "choice"
    NUMERIC = "numeric"

    QUESTION_TYPE_CHOICES = [
        (CHOICE, "Choice"),
        (NUMERIC, "Numeric"),
    ]

    game = models.ForeignKey(Game, on_delete=models.CASCADE, related_name="rounds")
    number = models.PositiveIntegerField()
    status = models.CharField(
        max_length=20, choices=ROUND_STATUS_CHOICES, default=PENDING
    )
    question_type = models.CharField(max_length=20, choices=QUESTION_TYPE_CHOICES)
    choice_question = models.ForeignKey(
        ChoiceQuestion,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="rounds",
    )
    numeric_question = models.ForeignKey(
        NumericQuestion,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="rounds",
    )
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["number"]
        constraints = [
            models.UniqueConstraint(
                fields=["game", "number"], name="unique_round_number_per_game"
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        question_type="choice",
                        choice_question__isnull=False,
                        numeric_question__isnull=True,
                    )
                    | Q(
                        question_type="numeric",
                        numeric_question__isnull=False,
                        choice_question__isnull=True,
                    )
                ),
                name="round_has_exactly_one_question",
            ),
        ]

    def __str__(self):
        return f"Round {self.number} of game {self.game_id}"

    @property
    def question(self):
        return (
            self.choice_question
            if self.question_type == self.CHOICE
            else self.numeric_question
        )

    def clean(self):
        super().clean()
        if self.question_type == self.CHOICE and self.choice_question_id is None:
            raise ValidationError(
                {"choice_question": ["A choice round needs a choice question."]}
            )
        if self.question_type == self.NUMERIC and self.numeric_question_id is None:
            raise ValidationError(
                {"numeric_question": ["A numeric round needs a numeric question."]}
            )
        if self.question_type == self.CHOICE and self.numeric_question_id is not None:
            raise ValidationError(
                {"numeric_question": ["A choice round cannot hold a numeric question."]}
            )
        if self.question_type == self.NUMERIC and self.choice_question_id is not None:
            raise ValidationError(
                {"choice_question": ["A numeric round cannot hold a choice question."]}
            )


class RoundAnswer(models.Model):
    round = models.ForeignKey(Round, on_delete=models.CASCADE, related_name="answers")
    player = models.ForeignKey(
        GamePlayer, on_delete=models.CASCADE, related_name="answers"
    )
    selected_option = models.ForeignKey(
        AnswerOption,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="round_answers",
    )
    numeric_value = models.IntegerField(null=True, blank=True)
    is_correct = models.BooleanField(null=True, blank=True)
    points_awarded = models.IntegerField(default=0)
    submitted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["round", "player"]
        constraints = [
            models.UniqueConstraint(
                fields=["round", "player"], name="unique_answer_per_player_per_round"
            ),
            models.CheckConstraint(
                condition=(
                    Q(selected_option__isnull=False, numeric_value__isnull=True)
                    | Q(selected_option__isnull=True, numeric_value__isnull=False)
                ),
                name="round_answer_has_exactly_one_value",
            ),
        ]

    def __str__(self):
        return f"Answer of {self.player_id} in round {self.round_id}"

    def clean(self):
        super().clean()
        if self.round_id and self.player_id:
            if self.round.game_id != self.player.game_id:
                raise ValidationError(
                    {"player": ["The player does not take part in this game."]}
                )

            if (
                self.round.question_type == Round.CHOICE
                and self.selected_option_id is None
            ):
                raise ValidationError(
                    {"selected_option": ["A choice round expects a selected option."]}
                )
            if (
                self.round.question_type == Round.NUMERIC
                and self.numeric_value is None
            ):
                raise ValidationError(
                    {"numeric_value": ["A numeric round expects a numeric value."]}
                )

class Territory(models.Model):
    """A territory of one concrete game.

    Every game gets its own records; the same name in two games means two
    different territories. Neighbours are stored as a symmetric
    self-referencing many-to-many relation, so A-B and B-A are one link.
    """

    game = models.ForeignKey(Game, on_delete=models.CASCADE, related_name="territories")
    name = models.CharField(max_length=100)
    slug = models.SlugField(max_length=50, allow_unicode=False)
    neighbors = models.ManyToManyField("self", symmetrical=True, blank=True)
    owner = models.ForeignKey(
        GamePlayer,
        null=True,
        blank=True,
        on_delete=models.RESTRICT,
        related_name="territories",
    )
    score = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["game", "slug"]
        verbose_name_plural = "territories"
        constraints = [
            models.UniqueConstraint(
                fields=["game", "slug"], name="unique_territory_slug_per_game"
            ),
            models.UniqueConstraint(
                Lower("name"), "game", name="unique_territory_name_per_game"
            ),
            models.CheckConstraint(
                condition=Q(score__gte=0), name="territory_score_not_negative"
            ),
            models.CheckConstraint(
                condition=~Q(name="") & ~Q(slug=""),
                name="territory_name_and_slug_not_empty",
            ),
        ]

    def __str__(self):
        return f"{self.name} (game {self.game_id})"

    def clean(self):
        super().clean()
        self.name = normalize_name(self.name)
        self.slug = normalize_slug(self.slug)
        errors = {}

        if not self.name:
            errors["name"] = ["The name cannot be empty."]
        if not self.slug:
            errors["slug"] = ["The slug cannot be empty."]
        elif not SLUG_PATTERN.match(self.slug):
            errors["slug"] = ["Use only a-z, 0-9 and single dashes."]

        if self.name and self.game_id:
            # Compared in Python: SQLite only lowercases ASCII letters,
            # so "Средец" and "СРЕДЕЦ" would look different to the database.
            other_names = Territory.objects.filter(game_id=self.game_id).exclude(
                pk=self.pk
            ).values_list("name", flat=True)
            if name_key(self.name) in {name_key(name) for name in other_names}:
                errors["name"] = ["This game already has a territory with this name."]

        if self.pk is not None:
            previous = Territory.objects.filter(pk=self.pk).values("game_id").first()
            if previous and previous["game_id"] != self.game_id:
                errors["game"] = ["A territory cannot move to another game."]

        if self.owner_id is not None and self.owner.game_id != self.game_id:
            errors["owner"] = ["The owner must be a player from the same game."]

        if self.pk is not None:
            capital = Capital.objects.filter(territory_id=self.pk).first()
            if capital is not None and capital.player_id != self.owner_id:
                errors["owner"] = ["A capital must stay owned by its player."]

        if errors:
            raise ValidationError(errors)

    def clean_fields(self, exclude=None):
        # Normalize before the field validators run, so " Skali " is accepted.
        self.name = normalize_name(self.name)
        self.slug = normalize_slug(self.slug)
        super().clean_fields(exclude=exclude)

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)


@receiver(m2m_changed, sender=Territory.neighbors.through)
def check_neighbors(sender, instance, action, reverse, model, pk_set, **kwargs):
    """Reject self-links and links between territories of different games."""
    if action != "pre_add" or not pk_set:
        return
    if instance.pk in pk_set:
        raise ValidationError({"neighbors": ["A territory cannot neighbour itself."]})
    other_games = model.objects.filter(pk__in=pk_set).exclude(game_id=instance.game_id)
    if other_games.exists():
        raise ValidationError(
            {"neighbors": ["Neighbours must belong to the same game."]}
        )


class Capital(models.Model):
    """The capital of one player. Its game is the game of its territory."""

    MAX_HEALTH = 3

    territory = models.OneToOneField(
        Territory, on_delete=models.CASCADE, related_name="capital"
    )
    player = models.OneToOneField(
        GamePlayer, on_delete=models.RESTRICT, related_name="capital"
    )
    health = models.PositiveSmallIntegerField(default=MAX_HEALTH)

    class Meta:
        ordering = ["territory__game", "player__player_order"]
        constraints = [
            models.CheckConstraint(
                condition=Q(health__gte=0) & Q(health__lte=3),
                name="capital_health_between_0_and_3",
            ),
        ]

    def __str__(self):
        return f"Capital {self.territory.name} of {self.player.user}"

    @property
    def game(self):
        return self.territory.game

    def clean(self):
        super().clean()
        errors = {}

        if self.health is not None and not 0 <= self.health <= self.MAX_HEALTH:
            errors["health"] = [f"Health must be between 0 and {self.MAX_HEALTH}."]

        if self.pk is not None:
            previous = (
                Capital.objects.filter(pk=self.pk)
                .values("territory_id", "player_id")
                .first()
            )
            if previous and (
                previous["territory_id"] != self.territory_id
                or previous["player_id"] != self.player_id
            ):
                errors["territory"] = [
                    "The territory and player of a capital cannot be changed."
                ]

        if self.territory_id and self.player_id:
            if self.territory.game_id != self.player.game_id:
                errors["player"] = ["The player and territory must be from one game."]
            elif self.territory.owner_id != self.player_id:
                errors["territory"] = ["The capital territory must be owned by the player."]

        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)
