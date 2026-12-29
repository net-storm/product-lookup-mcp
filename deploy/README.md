# Деплой на VM (Ubuntu)

0. Проверить, что chp.co.il отвечает с этой машины (ждём 200 и JSON с товаром):

       curl -s -w '\n%{http_code}\n' 'https://chp.co.il/autocompletion/product_extended?term=<штрихкод>&from=0'

1. Скопировать проект в `/opt/product-lookup` (владелец `ubuntu`) и установить (нужен Python 3.12+):

       cd /opt/product-lookup && python3 -m venv .venv && .venv/bin/pip install .

2. Перенести `overrides.json` и `cache.json` в `/opt/product-lookup/data`.
3. `deploy/product-lookup.env.example` скопировать в `/etc/product-lookup.env`, задать токен и домен, затем `chmod 600`.
4. `deploy/product-lookup.service` скопировать в `/etc/systemd/system/`, затем `systemctl enable --now product-lookup`.
5. Установить Caddy, положить `deploy/Caddyfile` (со своим доменом) в `/etc/caddy/`, перезагрузить Caddy.
   Открыть порты 80 и 443 в Security List облака и в firewall самой VM.
6. Claude → custom connector: URL `https://<домен>/mcp`, Request headers: `Authorization` = `Bearer <токен>`.

Если поля Request headers нет: оставить токен пустым и задать длинный случайный путь, например
`PRODUCT_LOOKUP_HTTP_PATH=/mcp-<случайная строка от 32 символов>`. Это слабее токена: путь может попасть в логи.
