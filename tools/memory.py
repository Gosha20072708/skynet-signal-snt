# -*- coding: utf-8 -*-
"""Читает чужую память из main и публикует свою — из любой ветки.

Зачем так. Память должна лежать в main, иначе до мерджа её никто не видит.
Но переключать ветку посреди работы нельзя — потеряешь контекст и незакоммиченные
правки. Поэтому скрипт держит служебное рабочее дерево в .memory-main и публикует
файл через него. Твоя ветка и твои правки не трогаются.

Дерево сидит на отсоединённом HEAD, а не на ветке main: иначе git считает main
занятой и ты не сможешь сделать `git checkout main` у себя.

Правило: свой файл пишешь только ты. Чужие не трогаются, поэтому конфликтов нет.

Запуск:
    python tools/memory.py           прочитать чужие записи и опубликовать свою
    python tools/memory.py read      только прочитать
    python tools/memory.py push      только опубликовать
    python tools/memory.py --who ivan
"""

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MEM = ROOT / "memory"
WORKTREE = ROOT / ".memory-main"   # служебное дерево на main, в .gitignore
BRANCH = "main"
RETRIES = 3


def git(*args, cwd=ROOT, check=True, quiet=False):
    res = subprocess.run(["git"] + list(args), cwd=str(cwd),
                         capture_output=True, text=True, encoding="utf-8")
    if check and res.returncode != 0 and not quiet:
        sys.stderr.write((res.stderr or res.stdout).strip() + "\n")
        raise SystemExit("git " + " ".join(args) + " — не выполнилось")
    return res


def whoami(explicit=None):
    """Ник берём из аргумента, из переменной среды или из git config."""
    if explicit:
        return explicit.strip().lower()
    env = os.getenv("MEMORY_NICK", "").strip()
    if env:
        return env.lower()
    name = git("config", "user.name").stdout.strip()
    known = {"ivan chumakov": "ivan", "georgy linchevskiy": "gl1nk"}
    nick = known.get(name.lower())
    if nick:
        return nick
    raise SystemExit(
        "Не знаю, кто ты. Запусти с --who <ник> или задай MEMORY_NICK.\n"
        "git config user.name = %r" % name)


def read_others(nick):
    """Печатает записи остальных из main."""
    git("fetch", "-q", "origin", "+%s:refs/remotes/origin/%s" % (BRANCH, BRANCH))
    listing = git("ls-tree", "--name-only", "origin/" + BRANCH, "memory/").stdout
    files = [line.strip() for line in listing.splitlines()
             if line.strip().endswith(".md") and not line.strip().endswith("README.md")]
    mine = "memory/%s.md" % nick
    others = [f for f in files if f != mine]
    if not others:
        print("В main пока нет чужих записей.")
        return
    for path in others:
        body = git("show", "origin/%s:%s" % (BRANCH, path)).stdout.rstrip()
        print("\n" + "=" * 72)
        print("### " + path)
        print("=" * 72)
        print(body)
    print()


def ensure_worktree():
    """Служебное дерево для публикации, чтобы не переключать свою ветку.

    HEAD там отсоединён: занятую ветку main нельзя было бы потом забрать себе.
    """
    current = git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    if current == BRANCH:
        return ROOT, False
    # git печатает пути через прямой слэш даже на Windows, сравниваем нормализованно
    listed = [Path(line.split(" ", 1)[1]).resolve()
              for line in git("worktree", "list", "--porcelain").stdout.splitlines()
              if line.startswith("worktree ")]
    if WORKTREE.resolve() not in listed:
        if WORKTREE.exists() and any(WORKTREE.iterdir()):
            raise SystemExit("Папка %s занята, а рабочего дерева в ней нет." % WORKTREE)
        git("fetch", "-q", "origin", "+%s:refs/remotes/origin/%s" % (BRANCH, BRANCH))
        git("worktree", "add", "-q", "--detach", str(WORKTREE), "origin/" + BRANCH)
        print("Создал служебное дерево для публикации: %s" % WORKTREE)
    return WORKTREE, True


def push_mine(nick):
    source = MEM / ("%s.md" % nick)
    if not source.exists():
        raise SystemExit("Нет файла %s. Создай его и напиши, где остановился." % source)

    tree, separate = ensure_worktree()
    rel = "memory/%s.md" % nick

    def copy_onto_fresh_main():
        """Служебное дерево: берём свежий main и кладём на него только свой файл."""
        git("fetch", "-q", "origin", "+%s:refs/remotes/origin/%s" % (BRANCH, BRANCH))
        git("reset", "-q", "--hard", "origin/" + BRANCH, cwd=tree)
        target = tree / "memory" / ("%s.md" % nick)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)

    def commit_if_changed():
        if not git("status", "--porcelain", "--", rel, cwd=tree).stdout.strip():
            return False
        git("add", "--", rel, cwd=tree)
        git("commit", "-q", "-m", "memory: %s" % nick, "--", rel, cwd=tree)
        return True

    if separate:
        copy_onto_fresh_main()
    # Когда мы уже на main, правка лежит прямо здесь незакоммиченной:
    # сначала коммитим её, и только потом подтягиваем чужое, иначе
    # pull --rebase откажется работать с грязным деревом.
    if not commit_if_changed():
        print("Память не менялась, публиковать нечего.")
        return

    for attempt in range(RETRIES):
        res = git("push", "-q", "origin", "HEAD:" + BRANCH, cwd=tree, check=False)
        if res.returncode == 0:
            print("Опубликовал %s в %s." % (rel, BRANCH))
            return
        # кто-то успел запушить раньше
        if separate:
            copy_onto_fresh_main()
            if not commit_if_changed():
                print("Чужой пуш уже содержит эту версию памяти.")
                return
        else:
            git("pull", "-q", "--rebase", "origin", BRANCH, cwd=tree)
    raise SystemExit("Не смог запушить память за %d попытки." % RETRIES)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("action", nargs="?", default="sync", choices=["sync", "read", "push"])
    ap.add_argument("--who", default=None, help="ник, если git config не помог")
    args = ap.parse_args()

    nick = whoami(args.who)
    if args.action in ("sync", "read"):
        read_others(nick)
    if args.action in ("sync", "push"):
        push_mine(nick)


if __name__ == "__main__":
    main()
