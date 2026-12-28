#!/bin/sh
# Offline test of backup.sh with a stand-in docker (no Docker needed). Run: ./test_backup.sh
set -u
here=$(cd "$(dirname "$0")" && pwd) T=$(mktemp -d) bad=0
trap 'rm -rf "$T"' EXIT
mkdir -p "$T/bin" "$T/my backups" "$T/my"; echo K=x > "$T/s.env"; echo keep | tee "$T/my/file" > "$T/my backups/movie.part"
cat > "$T/bin/docker" <<'D'
#!/bin/sh
echo "$*" >> "$LOG"
[ "$1" = "${FAIL:-}" ] && exit 1
case "$1 $2" in "volume ls") printf 'p_data\np_more\np_src\np_ram\np-other_data\n';; "ps -q") echo c1;; "run --rm") echo data;; esac
D
chmod +x "$T/bin/docker"
run() { : > "$T/log"; env "$@" LOG="$T/log" PATH="$T/bin:$PATH" PROJECT=p BACKUPS="$T/my backups" V2_SECRETS="$T/s.env" "$here/backup.sh" >/dev/null 2>&1; }
check() { if eval "$2"; then echo "PASS $1"; else echo "FAIL $1"; bad=1; fi; }
for i in 1 2 3 4 5 6 7 8; do mkdir "$T/my backups/2020-01-0$i-000000"; done
n() { ls "$T/my backups" | wc -l; }
run FAIL=volume; check "no Docker: an error, no backup deleted" "[ $? != 0 ] && [ $(n) = 9 ]"
run FAIL=run; check "a copy fails: an error, no backup deleted, the container goes on" "[ $? != 0 ] && [ $(ls -d "$T/my backups"/2020* | wc -l) = 8 ] && grep -q 'unpause c1' '$T/log'"
( flock 9; run X=; echo $? > "$T/code" ) 9>"$T/my backups/.lock"; check "a second run at the same time is refused" "[ $(cat "$T/code") != 0 ] && ! grep -q pause '$T/log'"
run X=; check "a good run: 7 kept, leftovers gone, only this project's volumes, not src" "[ $? = 0 ] && [ $(ls -d "$T/my backups"/20* | wc -l) = 7 ] && [ \$(ls '$T/my backups'/202[1-9]* | tr '\n' ' ' | sed 's/ //g') = p_data.tgzp_more.tgzsecrets.env ]"
check "each volume: paused, copied, resumed" "[ \"\$(grep -oE '^(pause|run|unpause)' '$T/log' | tr '\n' ' ')\" = 'pause run unpause pause run unpause ' ]"
check "a space in the path: nothing else deleted, nor another program's .part" "[ -s '$T/my/file' ] && [ -s '$T/my backups/movie.part' ]"
exit $bad
