#!/bin/bash
# place.sh <netlist> <places> [arguments of room_place.py]: the placer in a container of its own (outside of one my programs get 4 % of a processor)
S=$S
exec docker run --rm --name read_place --cpus 1 --cpu-shares 18432 -m 2200m -v lay/flow:/flow:ro -v lay/read/room:/room openroad/orfs:latest /opt/orfs-python/bin/python3 /flow/room_place.py /room/$1 /room/$2 "${@:3}"
