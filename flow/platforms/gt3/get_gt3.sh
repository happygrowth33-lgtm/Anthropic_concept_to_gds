#!/bin/bash
# Fetch the files OpenROAD needs from GT3, the open 3 nm GAAFET PDK of Georgia
# Tech (BSD-3-Clause), and prepare them. Writes lef/ lib/ gds/ next to this script.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
commit=${GT3_COMMIT:-d417274}
src=$(mktemp -d)
trap 'rm -rf "${src:?}"' EXIT
git clone -q --filter=blob:none --no-checkout https://github.com/azadnaeemi/GT3 "$src/GT3"
git -C "$src/GT3" checkout -q "$commit" -- LICENSE lef lib gds techlef nxtgrd/GT3.itf
mkdir -p "$here/lef" "$here/lib" "$here/gds"
cp "$src"/GT3/lef/*.lef "$here/lef/"
cp "$src"/GT3/lib/*.lib "$here/lib/"
cp "$src"/GT3/gds/*.gds "$here/gds/"
cp "$src/GT3/LICENSE" "$here/LICENSE.GT3"
python3 "$here/prepare.py" "$src/GT3/techlef/gt3_tech.lef" "$src/GT3/nxtgrd/GT3.itf" "$here"
