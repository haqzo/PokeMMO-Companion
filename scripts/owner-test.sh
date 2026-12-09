#!/usr/bin/env bash
# Development-only launcher. Never installs or updates the public application.
set -euo pipefail
origin=https://github.com/haqzo/PokeMMO-Companion.git
workspace=${COMPANION_DEV_WORKSPACE:-/mnt/development/Workspace/PokeMMO-Companion/clean-alpha-dev}
marker=docs/roadmap/owner-test-candidate.txt
real_home=$HOME
fail() { printf 'Companion Dev: %s\n' "$*" >&2; exit 1; }
case "${1:-}" in
  --install)
    bindir="$real_home/.local/bin"
    appdir="$real_home/.local/share/applications"
    mkdir -p "$bindir" "$appdir"
    dest="$bindir/pokemmo-companion-dev"
    if [[ -e $dest ]] && ! cmp -s "$0" "$dest"; then fail "Existing launcher at $dest; preserve and review it first."; fi
    if [[ $(readlink -f "$0") != $(readlink -f "$dest") ]]; then install -m 755 "$0" "$dest"; fi
    # Refuse a home path that cannot be represented safely in a desktop Exec line.
    [[ $dest != *'"'* && $dest != *'\'* && $dest != *'%'* && $dest != *$'\n'* && $dest != *'`'* && $dest != *'$'* ]] || fail 'Unsupported home path for launcher.'
    cat > "$appdir/pokemmo-companion-dev.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=PokeMMO Companion Dev
Comment=Run the isolated, explicitly selected development candidate
Exec="$dest"
Terminal=true
Icon=applications-development
Categories=Development;Game;
EOF
    printf 'Installed PokeMMO Companion Dev in your application menu.\n'
    exit 0;;
  --status)
    printf 'Workspace: %s\n' "$workspace"
    for key in prepared last-clean-exit; do
      printf '%s: ' "$key"
      if [[ -f $workspace/$key ]]; then cat "$workspace/$key"; else printf 'none\n'; fi
    done
    exit 0;;
  ''|--offline|--prepare) ;;
  *) fail 'Use --install, --status, --prepare, --offline or no option.';;
esac
for tool in git python3 flock sha256sum; do command -v "$tool" >/dev/null || fail "$tool is required."; done
mkdir -p "$workspace"
workspace=$(realpath "$workspace")
# Reject a dangerous override pointing at the user's normal home, repository or public profile.
case "$workspace" in /|"$real_home"|"$real_home/.local"|"$real_home/.local/share"|"$real_home/.config"|*/Projects/PokeMMO-Companion|*/pokemmo-companion|*/PokeMMO-Companion.AppImage) fail 'Choose a separate test workspace.';; esac
if [[ ! -f $workspace/.companion-dev-workspace ]]; then
  [[ -z $(find "$workspace" -mindepth 1 -maxdepth 1 -print -quit) ]] || fail "Nonempty unrecognized workspace; preserve it and select a fresh test directory."
  printf "Companion clean development workspace\n" > "$workspace/.companion-dev-workspace"
fi
exec 9>"$workspace/owner-test.lock"
flock -n 9 || fail 'A development launcher is already running.'
repo="$workspace/source-cache.git"
mkdir -p "$workspace/candidates" "$workspace/venvs" "$workspace/profile" "$workspace/home" "$workspace/xdg/config" "$workspace/xdg/data" "$workspace/xdg/cache" "$workspace/logs"
if [[ ${1:-} == --offline ]]; then
  [[ -f $workspace/prepared ]] || fail 'No prepared candidate is available offline.'
  candidate=$(cat "$workspace/prepared")
else
  if [[ ! -d $repo ]]; then
    git init --bare "$repo"
    git -C "$repo" remote add origin "$origin"
  fi
  [[ $(git -C "$repo" remote get-url origin) == "$origin" ]] || fail 'Unexpected source-cache origin.'
  git -C "$repo" fetch --no-tags origin refs/heads/develop:refs/remotes/origin/develop
  candidate=$(git -C "$repo" show "refs/remotes/origin/develop:$marker")
fi
[[ $candidate =~ ^[0-9a-f]{40}$ ]] || fail 'No valid pinned candidate commit.'
git -C "$repo" cat-file -e "$candidate^{commit}"
git -C "$repo" merge-base --is-ancestor "$candidate" refs/remotes/origin/develop || fail 'Candidate is not part of fetched develop history.'
source_dir="$workspace/candidates/$candidate"
if [[ ! -d $source_dir ]]; then
  [[ ${1:-} != --offline ]] || fail 'Candidate files are missing offline.'
  git -C "$repo" worktree add --detach "$source_dir" "$candidate"
fi
[[ $(git -C "$source_dir" rev-parse HEAD) == "$candidate" ]] || fail 'Candidate checkout does not match the pinned commit.'
[[ -z $(git -C "$source_dir" status --porcelain --untracked-files=all) ]] || fail 'Candidate checkout contains local changes; preserve and review it.'
[[ -f $source_dir/companion/__main__.py && -f $source_dir/requirements-native.txt && -f $source_dir/ui/index.html ]] || fail 'Incomplete candidate.'
# Protect the real home, startup settings and data; keep X11 authorization intact.
if [[ -z ${XAUTHORITY:-} && -f $real_home/.Xauthority ]]; then export XAUTHORITY="$real_home/.Xauthority"; fi
export HOME="$workspace/home" XDG_CONFIG_HOME="$workspace/xdg/config" XDG_DATA_HOME="$workspace/xdg/data" XDG_CACHE_HOME="$workspace/xdg/cache"
export COMPANION_NO_SPAWN=1
unset QTWEBENGINE_REMOTE_DEBUGGING POKEMMO_DUMPS_DIR POKEMMO_COMPANION_DATA PYTHONPATH PYTHONHOME APPIMAGE APPDIR || true
# Pin the baseline Qt version; a reviewed dependency update can change this launcher.
qt_version=6.10.2
fingerprint=$( { sha256sum "$source_dir/requirements-native.txt" | cut -d' ' -f1; python3 -c 'import sys; print(sys.version); print(sys.executable)'; printf '%s\n' "$qt_version"; } | sha256sum | cut -d' ' -f1)
venv="$workspace/venvs/$fingerprint"
if [[ ! -f $venv/.ready ]]; then
  [[ ${1:-} != --offline ]] || fail 'Native dependencies are not ready offline.'
  python3 -m venv "$venv"
  "$venv/bin/python" -m pip install --disable-pip-version-check -r "$source_dir/requirements-native.txt" "PySide6==$qt_version"
  touch "$venv/.ready"
fi
py="$venv/bin/python"
cd "$source_dir"
# Fail rather than silently using the CLI's browser fallback.
"$py" -c 'from companion.shell.qt_shell import run_qt; from PySide6 import __version__; print("Native Qt:", __version__)'
probe=$(mktemp -d "$workspace/.preflight.XXXXXXXX")
trap 'rm -rf -- "$probe"' EXIT
"$py" -m companion --check --data-dir "$probe"
rm -rf -- "$probe"
trap - EXIT
printf '%s\n' "$candidate" > "$workspace/prepared.tmp"
mv "$workspace/prepared.tmp" "$workspace/prepared"
printf 'Prepared development source: %s\nTest profile: %s\n' "$candidate" "$workspace/profile"
[[ ${1:-} != --prepare ]] || exit 0
# Same real Qt shell, with an explicit, persistent test profile. No game launch.
set +e
"$py" -c 'from companion.shell.qt_shell import run_qt; from companion.__main__ import main; raise SystemExit(main())' --data-dir "$workspace/profile" 2>&1 | tee "$workspace/logs/$candidate.log"
status=${PIPESTATUS[0]}
set -e
if [[ $status == 0 ]]; then printf '%s\n' "$candidate" > "$workspace/last-clean-exit"; fi
exit "$status"
