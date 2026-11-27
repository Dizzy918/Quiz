from django.contrib import admin

from .models import Capital, Game, GamePlayer, Round, RoundAnswer, Territory


class GamePlayerInline(admin.TabularInline):
    model = GamePlayer
    extra = 0


class RoundInline(admin.TabularInline):
    model = Round
    extra = 0
    fields = ("number", "status", "question_type", "choice_question", "numeric_question")
    show_change_link = True


class RoundAnswerInline(admin.TabularInline):
    model = RoundAnswer
    extra = 0


@admin.register(Game)
class GameAdmin(admin.ModelAdmin):
    list_display = ("id", "created_by", "status", "created_at", "started_at", "finished_at")
    list_filter = ("status",)
    search_fields = ("created_by__username",)
    inlines = [GamePlayerInline, RoundInline]


@admin.register(GamePlayer)
class GamePlayerAdmin(admin.ModelAdmin):
    list_display = ("game", "user", "player_order", "score", "is_active")
    list_filter = ("is_active", "game__status")
    search_fields = ("user__username",)


@admin.register(Round)
class RoundAdmin(admin.ModelAdmin):
    list_display = ("game", "number", "status", "question_type")
    list_filter = ("status", "question_type")
    search_fields = ("choice_question__text", "numeric_question__text")
    inlines = [RoundAnswerInline]


@admin.register(RoundAnswer)
class RoundAnswerAdmin(admin.ModelAdmin):
    list_display = ("round", "player", "is_correct", "points_awarded", "submitted_at")
    list_filter = ("is_correct",)


class StructureLockedAdmin(admin.ModelAdmin):
    """Territories and capitals are created only by game initialization (M05).

    The admin can look at them and edit the game state fields (score/health),
    which are validated by the model, but cannot add, delete or rewire them.
    """

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Territory)
class TerritoryAdmin(StructureLockedAdmin):
    list_display = ("name", "slug", "game", "owner", "score", "neighbor_list")
    list_filter = ("game", "owner")
    search_fields = ("name", "slug")
    fields = ("game", "name", "slug", "owner", "neighbor_list", "score")
    readonly_fields = ("game", "name", "slug", "owner", "neighbor_list")

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related("neighbors")

    @admin.display(description="Neighbors")
    def neighbor_list(self, obj):
        return ", ".join(sorted(neighbor.name for neighbor in obj.neighbors.all()))


@admin.register(Capital)
class CapitalAdmin(StructureLockedAdmin):
    list_display = ("territory", "player", "health")
    list_filter = ("territory__game",)
    search_fields = ("player__user__username", "territory__name", "territory__slug")
    fields = ("territory", "player", "health")
    readonly_fields = ("territory", "player")
