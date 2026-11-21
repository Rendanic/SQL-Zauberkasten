#!/bin/bash
#
# Starts rman with 'rman target /'.
# rlwrap is used for a readline history of commands and for the tab completion of the rman commands
# (see ../rlwrap/README.md).
#
# Parameters: all values are passed to rman like:
#   rman <all parameters>
# Without parameters 'rman target /' is used.
#
# Environment: see zk_lib.sh (ZK_RLWRAP, ZK_NORLWRAP, ZK_NOCOMPLETE, ZK_RLWRAP_OPT)

set -u
# shellcheck source=zk_lib.sh
. "$(dirname "$(readlink -f "$0")")/zk_lib.sh"

zk_require_oracle_home rman

if [ $# -eq 0 ]; then
  set -- target /
fi

# tab completion of the rman commands (rlwrap filter), only for rman, see ../rlwrap/README.md
export ZK_COMPLETE_RMAN=1
zk_run "${ORACLE_HOME}/bin/rman" "$@"
