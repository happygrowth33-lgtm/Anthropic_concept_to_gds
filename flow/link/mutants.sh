#!/bin/bash
# mutants.sh [regular expression]: 45 planted bugs in the base die's end, against the model of the NPU's end; every one has to be caught
S=${S:?the folder that holds lay/, build/ and eda/}; cd lay/rtl_link
HOST=model JOBS=1 ONLY="$1" BUILD_ROOT=$S/build/lay_link_mut PATH=$S/eda/bin:$PATH nice -n 5 python tb/link/mutate.py
