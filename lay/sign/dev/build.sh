#!/bin/bash
# build.sh <name>: compiles dev/<name>.cpp in a container (the shell of this session gets hardly any processor time)
D=$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd); cd $D/dev; MEM=1200 $D/h.sh g++ -O2 -std=c++17 -static -Wall -o $D/dev/$1 $D/dev/$1.cpp 2>&1 | grep -v agent-proxy | grep -E "error|warning" | head -20
