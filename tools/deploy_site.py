# -*- coding: utf-8 -*-
"""Выкладывает панель `site/` на сервер по SSH.

    set SKYNET_DEPLOY_PASS=...
    python tools/deploy_site.py 217.147.15.75

Аутентификация — ключом из ~/.ssh или ssh-агента. Пароль берётся только из
переменной окружения SKYNET_DEPLOY_PASS и только как запасной путь; в
репозитории паролей нет и быть не должно.

На сервере статика лежит в /var/www/skynet, её отдаёт nginx — тот самый,
который уже обслуживает остальные сайты машины. Скрипт ничего не
переконфигурирует: он только обновляет файлы и перечитывает конфиг.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

try:
    import paramiko
except ImportError:  # pragma: no cover
    sys.exit("нужен paramiko: python -m pip install paramiko")

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "site"
DST = "/var/www/skynet"


def connect(host: str, user: str) -> paramiko.SSHClient:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    # Сначала ключ из ~/.ssh или агента, пароль — только запасной путь: на
    # боевой машине PasswordAuthentication выключен, и это правильно.
    client.connect(host, username=user,
                   password=os.environ.get("SKYNET_DEPLOY_PASS"),
                   timeout=30, look_for_keys=True, allow_agent=True)
    return client


def run(client: paramiko.SSHClient, cmd: str) -> str:
    _, stdout, stderr = client.exec_command(cmd, timeout=300)
    out = stdout.read().decode("utf-8", "replace")
    code = stdout.channel.recv_exit_status()
    if code:
        raise RuntimeError("%s -> %d\n%s" % (cmd, code, stderr.read().decode("utf-8", "replace")))
    return out


def upload(client: paramiko.SSHClient) -> int:
    sftp = client.open_sftp()
    sent = 0
    for path in sorted(SRC.rglob("*")):
        target = DST + "/" + path.relative_to(SRC).as_posix()
        if path.is_dir():
            try:
                sftp.mkdir(target)
            except IOError:
                pass
            continue
        sftp.put(str(path), target)
        sent += 1
        print("  %-24s %7.1f КБ" % (path.name, path.stat().st_size / 1024))
    sftp.close()
    return sent


def main() -> None:
    ap = argparse.ArgumentParser(description="Выкладка панели на сервер")
    ap.add_argument("host")
    ap.add_argument("--user", default="root")
    args = ap.parse_args()

    if not (SRC / "index.html").exists():
        sys.exit("нет site/index.html — сначала python tools/export_site_data.py")

    client = connect(args.host, args.user)
    try:
        run(client, "mkdir -p %s/data" % DST)
        print("Загружаю %s -> %s:%s" % (SRC.name, args.host, DST))
        sent = upload(client)
        run(client, "chown -R www-data:www-data %s && chmod -R a+rX %s" % (DST, DST))
        run(client, "nginx -t && systemctl reload nginx")
        code = run(client, 'curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1/')
        print("Файлов: %d. Сервер отвечает: %s" % (sent, code.strip()))
    finally:
        client.close()


if __name__ == "__main__":
    main()
