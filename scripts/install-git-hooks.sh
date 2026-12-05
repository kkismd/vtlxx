#!/bin/sh
set -eu

root=$(git rev-parse --show-toplevel)
existing=$(git config --get core.hooksPath || :)
if [ -n "$existing" ] && [ "$existing" != .githooks ]; then
    printf '既存の core.hooksPath (%s) は変更しません。フックを手動で統合してください。\n' "$existing" >&2
    exit 1
fi
if [ -z "$existing" ]; then
    hooks_dir=$(git -C "$root" rev-parse --git-path hooks)
    case "$hooks_dir" in
        /*) ;;
        *) hooks_dir="$root/$hooks_dir" ;;
    esac
    for hook in "$hooks_dir"/*; do
        case "$hook" in *.sample) continue ;; esac
        if [ -f "$hook" ] && [ -x "$hook" ]; then
            printf '既存の実行可能フック (%s) は変更しません。手動で統合してください。\n' "$hook" >&2
            exit 1
        fi
    done
fi
git -C "$root" config --local core.hooksPath .githooks
printf 'pre-push フックを登録しました。\n'
