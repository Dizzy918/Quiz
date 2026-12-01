# Quiz Conquest

Викторина с Django REST Framework backend и React + Vite frontend.

## Структура

```text
Quiz/
├── backend/        # Django проект (config) и приложения accounts, questions, games
└── frontend/       # React + Vite клиент
```

## Backend

### Инсталиране

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Windows PowerShell: `py -m venv .venv` и `.\.venv\Scripts\Activate.ps1`.

### Миграции

```bash
python manage.py migrate
```

### Начална банка с въпроси

```bash
python manage.py loaddata questions/question_bank.json
```

Зарежда 6 категории, 12 въпроса с избираем отговор, 48 отговора и 12 въпроса
с числов отговор.

### Администратор

```bash
python manage.py createsuperuser
```

### Стартиране

```bash
python manage.py runserver
```

Backend: `http://127.0.0.1:8000/`, Django admin: `http://127.0.0.1:8000/admin/`.

### Тестове

```bash
python manage.py test
```

Само едно приложение: `python manage.py test accounts`, `python manage.py test questions`,
`python manage.py test games`.

## Frontend

```bash
cd frontend
npm install
npm run dev
```

Frontend: `http://localhost:5173/`. Vite проксира `/api` към
`http://127.0.0.1:8000`, за да останат session cookie-то и CSRF token-ът
same-origin по време на разработка. Двата сървъра се стартират паралелно.

## API

| Method | Endpoint | Достъп |
|---|---|---|
| `GET` | `/api/auth/csrf/` | Public |
| `POST` | `/api/auth/register/` | Public |
| `POST` | `/api/auth/login/` | Public |
| `POST` | `/api/auth/logout/` | Authenticated |
| `GET` | `/api/auth/me/` | Authenticated |
| `PATCH` | `/api/auth/me/` | Authenticated |

Authentication: Django session authentication. Unsafe заявките изискват
`X-CSRFToken` header. Грешките се връщат в единен формат:

```json
{ "errors": { "email": ["User with this email already exists."] } }
```

## Карта и територии (M04)

### Карта

Проектът използва една карта с **12 територии**, подредени като решетка 3 × 4.
Дефиницията е в `backend/games/map_definition.py`.

```text
Скали    – Дунавия  – Житно поле – Калиакра
  |          |           |            |
Средец   – Балкания – Мадара     – Пеликания
  |          |           |            |
Пирина   – Езера    – Левента    – Царево
```

| Slug | Име | Съседи |
|---|---|---|
| `skali` | Скали | dunavia, sredets |
| `dunavia` | Дунавия | skali, zhitno-pole, balkania |
| `zhitno-pole` | Житно поле | dunavia, kaliakra, madara |
| `kaliakra` | Калиакра | zhitno-pole, pelikania |
| `sredets` | Средец | skali, balkania, pirina |
| `balkania` | Балкания | dunavia, sredets, madara, ezera |
| `madara` | Мадара | zhitno-pole, balkania, pelikania, leventa |
| `pelikania` | Пеликания | kaliakra, madara, tsarevo |
| `pirina` | Пирина | sredets, ezera |
| `ezera` | Езера | balkania, pirina, leventa |
| `leventa` | Левента | madara, ezera, tsarevo |
| `tsarevo` | Царево | pelikania, leventa |

17 съседства общо. Допустима тройка столици: **Скали, Калиакра, Езера** (никои две
от тях не са съседи).

### Представяне

- Дефиницията е Python модул: `TERRITORIES` е списък от `(slug, име)`, а
  `ADJACENCIES` е списък от двойки slug-ове. Всяко неориентирано ребро е записано
  **веднъж**: `("skali", "dunavia")` означава и Дунавия – Скали.
- `games/map_validation.py` проверява дефиницията: размер 9/12/15/18/21, непразни и
  уникални имена и slug-ове, ребра само към съществуващи територии, без self-reference
  и без повторено ребро (A–B и B–A са едно), свързан граф, поне 2 съседа на територия и
  поне една тройка без ребра помежду им. `ProjectMapTests` проверява реалната карта.
- В базата всяка игра има собствени `Territory` записи (без споделен статичен модел).
  Съседствата са симетрично `ManyToManyField("self")`, така Django пази и двете посоки.
- Картата на игра се сравнява с дефиницията чрез `game_map_errors(game)` /
  `is_complete_map(game)` – по slug, име и логически ребра. Празна или частична карта
  не е пълна (нормално за `waiting` игра). Валидацията само чете данни.

### Модели

- **Territory:** `game`, `name`, `slug`, `neighbors`, `owner` (`GamePlayer` или празно),
  `score` (≥ 0, по подразбиране 0).
- **Capital:** `territory` (OneToOne), `player` (OneToOne към `GamePlayer`),
  `health` (0–3, по подразбиране 3). Играта се взима през `capital.territory.game`.
  Health 0 не изтрива записа и не сменя собственика.

### Цялост

- **Входни точки:** `Territory.save()` и `Capital.save()` винаги извикват
  `full_clean()`, а добавянето на съсед минава през `m2m_changed` проверка.
  Така правилата важат за кода, тестовете и Admin. `bulk_create`/`update()` и SQL
  заобикалят приложната валидация и не са публичен интерфейс.
- **Нормализиране:** името се изчиства от интервали в началото/края и
  поредните интервали стават един; сравнява се без значение от регистъра
  (`casefold`, работи и за кирилица). Slug-ът се записва с малки букви и
  допуска само `a-z`, `0-9` и единични тирета.
- **Ограничения в базата:** уникален slug в игра, уникално `lower(name)` в игра,
  непразни name/slug, `score >= 0`, `0 <= health <= 3`, OneToOne за столицата
  (най-много една на player и на територия). SQLite прави `lower()` само за латиница,
  затова уникалността на кирилски имена без регистър се пази в `clean()`.
- **Приложни правила:** owner е от същата игра; съседите са от същата игра и не
  са самата територия; територия не сменя играта си; столицата е собственост на
  своя player и нейните `territory`/`player` не се сменят; player, който притежава
  територии или столица, не сменя играта си.
- **Изтриване:** изтриването на `Game` изтрива players, територии и столици заедно.
  Директно изтриване на `GamePlayer`, който притежава територия или столица, се
  отказва (`on_delete=RESTRICT`).
- **Достъп:** `game.territories`, `player.territories`, `player.get_capital()`.
  `get_capital()` връща `None`, ако играчът още няма столица, и не създава запис.

### Admin

Територии и столици не могат да се добавят или трият през Admin (и няма масово
изтриване). Game, name, slug, owner, съседите и връзките на столицата са само за
преглед. Редактират се само `Territory.score` и `Capital.health`, като моделната
валидация отказва невалидни стойности.

## Milestones

| Tag | Съдържание |
|---|---|
| `m0-setup` | Начална структура, Django + DRF, React + Vite |
| `m1-auth` | Custom user, профил, регистрация, вход, изход, `/me` |
| `m2-question-bank` | Категории, въпроси, answer options, fixture |
| `m3-games-and-rounds` | Игри, участници, рундове, отговори |
| `m4-territories-and-map` | Територии, столици, карта, валидация, Admin |
