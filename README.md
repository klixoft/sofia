# Sofia

Диспетчер баннерных проектов. Берёт тикеты из MRM, запускает для каждого фоновую сессию
Claude Code с `/banner-kit:banner-brief`, присылает ссылку на кампанию во Flow в Telegram и
передаёт ваши правки обратно в ту же сессию.

Сама София ничего не меняет в banner-kit, MRM и Flow — всё делает сессия Claude Code.

## Что нужно на компьютере

- Claude Code, вошедший в аккаунт в терминале: `claude auth login`
  (вход терминала отдельный от приложения; от него же берутся коннекторы MRM и Flow)
- плагин banner-kit и его рабочая папка
- Python 3 (на Mac уже есть). Сторонних библиотек нет.

## Установка

```
claude plugin marketplace add ppavlushka/sofia
claude plugin install sofia@sofia-marketplace
```

Перезапустите Claude Code, затем:

- `/sofia:setup` — подключить бота и группу в Telegram, проверить готовность
- `/sofia:start` — включить (сразу и при каждом входе в систему)
- `/sofia:status` — что сейчас в работе
- `/sofia:stop` — выключить

Обновление: `claude plugin marketplace update sofia-marketplace && claude plugin update sofia@sofia-marketplace`,
перезапуск Claude Code, затем `~/.sofia/app/bin/sofia restart`.

## Windows и веб-панель вместо Telegram

На Windows София говорит с вами не через Telegram, а через страницу в браузере: **http://localhost:8788**
(открывается только на этом компьютере; ярлык «Sofia» на рабочем столе). Там то же, что у бота: пауза и снятие паузы,
авто / ручной режим, модель координатора, «Проверить MRM», список проектов со статусами (собирается, ждёт ответа,
на проверке, в очереди, не взят) и пометками brief ready / бриф не готов / proactive, кнопки «Взять», «Одобрить»,
«Внести правки», «Веду сам», «Собрать с нуля», и лента каждого проекта — правки, ответы и файлы пишутся туда.

Нужно: Python 3 с python.org (галочка «Add python.exe to PATH»), Git for Windows (Git Bash), Claude Code,
вошедший в аккаунт (`claude auth login`), плагины banner-kit и sofia. Затем в Claude Code на этой машине:

- `/sofia:setup` — выберет веб-панель сама (или в Git Bash: `~/.sofia/app/bin/sofia setup --web [папка с баннерами]`);
- `/sofia:start` — запустит Софию сейчас и при каждом входе в Windows (ярлык в папке «Автозагрузка»).

Команды (Git Bash): `~/.sofia/app/bin/sofia open` — открыть панель, `… restart` — перезапустить после обновления,
`… uninstall` — остановить и убрать автозапуск. Другой порт: `sofia setup --web --port=8789`.
На Mac панель тоже работает (`sofia setup --web`), а без этого Mac остаётся на Telegram, как раньше.
**Одна София на все компьютеры:** включая её на Windows, выключите Софию на Mac (`/sofia:stop`), иначе обе возьмут
одни и те же тикеты.

## Как она работает

- Раз в 30 минут спрашивает MRM о тикетах на вас на двух досках, по одним правилам (список досок — `boards` в
  `config.json`):
  - `Design Mockups`: `Assigned` — собрать, `Rework Needed` — правки, одобрение → `Waiting Review`;
  - `Design Production`: `Assigned` — собрать, `Sent but needs revision` — правки, одобрение → `Ready`.
  Тикет ваш, если вы его дизайнер на доске, или если дизайнера на доске нет, а тикет назначен на вас.
  Тот же тикет в Production — отдельный проект со своей темой («… · Production»). Если у тикета уже есть
  демо-ссылка Flow и клиент не просит новую — обновляется эта кампания; иначе — новая с нуля.
- В самый первый раз ничего не запускает, а присылает список с кнопками «Взять».
- Тикеты, появившиеся позже, берёт сама: **proactive** — сразу, **RFP и тикеты без типа** —
  только с меткой brief ready (ждёт её и берёт, когда появится).
- Сама (авторежим, Rework Needed из MRM) держит одновременно до 4 проектов; порядок — приоритет, затем срок.
  То, что запускаете вы — кнопка «Взять», /restart, ваше сообщение в теме — стартует сразу, без лимита.
- На каждый тикет — своя тема в группе, она создаётся до первого сообщения о нём: ход работы раз в 10 минут, предупреждение, если
  сессия молчит 20 минут, итог со ссылкой на Flow, вопросы агента.
- Сообщение в теме (текст, фото, файл) уходит в ту же сессию. Кнопка «Одобрить» закрывает тикет.
- Тикет, которого две проверки подряд нет в MRM на вас (например, вы перенесли его вручную), София
  закрывает только у себя в журнале и пишет об этом в группе; в MRM ничего не меняет. Вернётся в MRM — продолжит.
- **Правки к сданному тикету.** Напишите их (или приложите PDF) в теме тикета — София продолжит ту же
  сессию и внесёт правки в ту же кампанию во Flow, пришлёт ту же ссылку с кнопкой «Одобрить»; одобрение
  переводит тикет в `Waiting Review`. Сообщение в самой группе — она спросит кнопками, к какому тикету.
- **Rework Needed / Sent but needs revision.** Сданный тикет, вернувшийся с правками, София берёт сама и
  смотрит ОБА места: комментарии клиента в showcase тикета (`https://mrm.sofiapulse.com/p/<slug>`, по каждому
  юниту — последняя реакция и что ещё не сделано) и бриф (свежий Google Doc / PDF). Правки вносит в ту же
  кампанию. Ссылка на Flow — `demo_url` showcase, так что тикет, собранный не ею, тоже правит без вопросов;
  спросит ссылку, только если showcase нет. Вручную: `~/.sofia/app/bin/sofia showcase <slug|url> [--since ISO]`.
- **Сдача правок.** После правок в ту же кампанию ссылка в тикете уже есть — при одобрении София только
  меняет статус, ссылку не добавляет и не трогает. Если MRM не даёт сменить статус (на доске у тикета нет
  дизайнера или он другой — `not_yours`), ссылка считается сданной, а статус София просит поставить вас.
- Если сессии падают сразу после запуска, ставит очередь на паузу и пишет об этом.

Команды боту: `/status`, `/list`, `/restart`, `/pause`, `/ready` (`/resume`), `/poll`, `/model`.

`/mode` — режим: 🤖 автоматический (новые тикеты и Rework Needed София берёт сама) или ✋ ручной (она
только сообщает о них с кнопкой и запускает то, что вы выберете); `/auto`, `/manual` — переключить сразу.
Режим хранится в `config.json`.

`/byhand` в теме тикета (или кнопка «✋ Веду сам») — тикет ведёте вы: София его не трогает, правки из MRM
не берёт и в MRM его не сдаёт; он виден в `/list` в разделе «✋ Ведёте вы». Написали в его теме — он снова у неё.
Сессия, которая ничего не изменила, отвечает `manual` и тоже не попадает «на проверку».
Остановленная по лимиту времени сессия пишет, на каком этапе была и есть ли ссылка; «продолжай» продолжает её.

`/pause` — мягкая пауза: начатые проекты София доделывает (и пишет, когда закончит), ваши правки
выполняет, MRM проверяет, но новые тикеты и Rework Needed не начинает до `/ready`.

**Модель координатора — `/model`.** Кнопки Fable · Opus · Sonnet · «Как в Claude Code» (модель из
`~/.claude/settings.json`); `/model opus` — сразу. Выбор хранится в `~/.sofia/config.json` (`build_model`) и
действует со следующего запуска: новые тикеты и следующие правки. Агенты внутри сборки (исследователь, сборщики,
арт-директор, QA, публикатор) работают на моделях из своих описаний в banner-kit. Когда кончается лимит одной
модели («You've hit your Fable limit»), София сразу предлагает кнопки других — выберите и отправьте `/ready`.

## MRM Lobby v2: campaign chat (staff test)

In MRM's **Lobby v2** (`mrm.sofiapulse.com/lobby-v2`), a Sofia staff member opens a campaign and writes in **Chat with
Sofia**. Sofia, on this computer, answers in one Claude Code session per campaign and person (`sofia/lobby.py`).

- **She acts in MRM as the person writing.** For each message she collects that person's 1-hour MRM token from MRM
  (`POST /api/sofia/lobby-grant`, with the shared secret) and gives it to the session in its own MCP config
  (`mrm` server, deleted after the run). This computer's MRM connector (`mrm_server`) is switched off in those
  sessions, so MRM checks every call against that person's own permissions. The token never passes through Redis.
- **No shell or file writing** in these sessions (Bash, Write, Edit, NotebookEdit are off): the messages come from the web.
- Uses the same Upstash Redis as the Vercel panel (keys `sofia:lobby:*`), and works with Telegram or the web panel.

Turn it on (once): connect the Redis (`sofia relay <.env file>`), put MRM's `SOFIA_LOBBY_SECRET` in a file, then

```
~/.sofia/app/bin/sofia lobby <file with the secret> [https://api.beepath.io]
~/.sofia/app/bin/sofia restart
```

then delete the file. `sofia lobby off` turns it off. Settings: `lobby_api`, `lobby_timeout_minutes` (30).

## Ограничения

- **Один компьютер.** Журнал взятых тикетов локальный, а бот отдаёт сообщения одному
  получателю: две Софии возьмут один тикет дважды. Это уйдёт, когда MRM научится менять статус.
- **Статус и ссылку в MRM София не пишет** — после одобрения она напоминает сделать это вручную.
- **Голосовые не расшифровываются** (можно подключить свою команду: `transcribe_cmd`).
- **Не публикуйте banner-kit, пока идут сборки:** сессии читают кит на ходу.

## Где что лежит

| Путь | Что |
|---|---|
| `~/.sofia/app/` | копия программы из плагина, заменяется при каждом обновлении |
| `~/.sofia/config.json` | настройки (токен бота хранится здесь, права 600) |
| `~/.sofia/state.json` | журнал тикетов |
| `~/.sofia/runs/<тикет>/` | ответы сессий |
| `~/.sofia/logs/sofia.log` | журнал самой Софии |
| `~/.sofia/web.json` | сообщения веб-панели |

Настройки в `config.json` (всё необязательно): `max_parallel` (4), `poll_minutes` (30),
`mrm_space`, `mrm_status`, `mrm_server`, `permission_mode` (auto), `build_model`,
`progress_minutes` (10), `stall_minutes` (20), `run_timeout_minutes` (240), `transcribe_cmd`,
`credit_usd` (0.15 — цена одного кредита), `credit_limits` (`{"email": кредиты}`; кого нет — без лимита),
`channel` (`telegram` / `web`; по умолчанию web на Windows, telegram на остальных), `web_port` (8788).

## Разработка

Код — в `plugins/sofia/app`. Проверка: `python3 plugins/sofia/app/tests/test_flow.py`
(полный цикл на поддельных Telegram и Claude Code) и `python3 plugins/sofia/app/tests/test_web.py` (веб-панель). Перед публикацией поднимите `version`
в `plugins/sofia/.claude-plugin/plugin.json`.
