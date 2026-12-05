#!/bin/sh
set -eu

root=$(git rev-parse --show-toplevel)
existing=$(git config --get core.hooksPath || :)
if [ -n "$existing" ] && [ "$existing" != .githooks ]; then
    printf '既存の core.hooksPath (%s) は変更しません。フックを手動で統合してください。\n' "$existing" >&2
    exit 1
fi
git -C "$root" config --local core.hooksPath .githooks
printf 'pre-push フックを登録しました。\n'
