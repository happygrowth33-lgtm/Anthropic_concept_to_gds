#!/bin/bash
# A test build in a container of its own with the compiler and Python of this machine (read only): host.sh <command ...>
S=$S
exec docker run --rm --name die_$$ --cpus 1 -m ${MEM:-1500m} -v /usr:/usr:ro -v /etc/alternatives:/etc/alternatives:ro -v "$S/eda:$S/eda:ro" -v "$S/lay:$S/lay" -v "$S/build/lay_die:$S/build/lay_die" \
  -v "$S/spec:$S/spec:ro" -w "lay/rtl_die" -e PATH="$S/eda/bin:/usr/local/bin:/usr/bin:/bin" -e BUILD_ROOT="$S/build/lay_die" -e JOBS=1 -e HOME=/tmp --entrypoint /usr/bin/bash openroad/orfs:latest -c "$*"
