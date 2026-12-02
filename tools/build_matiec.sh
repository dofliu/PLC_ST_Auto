#!/usr/bin/env bash
# 建置開源 IEC 61131-3 編譯器 matiec(beremiz/matiec,OpenPLC 使用),作為交叉驗證的獨立參考實作。
# 需要:git、gcc/g++、make、autoconf/automake、bison、flex。
# 用法:tools/build_matiec.sh [安裝目錄]   (預設 ~/.cache/plc_st/matiec;可用環境變數 MATIEC_HOME 指定)
set -euo pipefail
DEST="${1:-${MATIEC_HOME:-$HOME/.cache/plc_st/matiec}}"
COMMIT="dd35fae5004b5c678a8e31d0afe96fd504f7166b"   # 2026-11-15 master,固定版本確保可重現
if [ -x "$DEST/iec2c" ] && [ "$(cat "$DEST/.commit" 2>/dev/null)" = "$COMMIT" ]; then
  echo "matiec 已存在:$DEST"; exit 0
fi
for t in git g++ make autoreconf bison flex; do
  command -v "$t" >/dev/null || { echo "缺少 $t(Debian/Ubuntu:apt-get install -y build-essential autoconf automake bison flex)" >&2; exit 2; }
done
rm -rf "$DEST"; mkdir -p "$(dirname "$DEST")"
git clone --quiet https://github.com/beremiz/matiec.git "$DEST"
cd "$DEST"
git -c advice.detachedHead=false checkout --quiet "$COMMIT"
autoreconf -i >/dev/null 2>&1
./configure >/dev/null
make -j"$(nproc 2>/dev/null || echo 2)" >/dev/null
echo "$COMMIT" > .commit
echo "matiec 建置完成:$DEST/iec2c"
