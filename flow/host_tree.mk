# Clock tree and reserves of my blocks: the tree of `write` (strong buffers, clusters of 25, the last buffers corrected, clock of the neighbours
# taken from the finished tree). Measured by him on hbf_wr_dir: 160 to 199 ps; without it mine had 194 to 241 (hbf_mgt) and 368 to 478 (adapter).
# My blocks are laid out for 900 or 950 ps and needed at 1,000, so half of his reserve for the set-up time is enough.
include /proj/flow/hbf_wr_cores_tree.mk
export SETUP_SLACK_MARGIN  = 30
