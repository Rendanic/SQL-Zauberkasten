#!/bin/bash
#
# Starts dgmgrl with 'dgmgrl /' (operating system authentication).
# rlwrap is used for a readline history of commands and for the tab completion of the dgmgrl commands,
# of the databases, properties and instances of the configuration (see ../rlwrap/README.md).
#
# Parameters: all values are passed to dgmgrl like:
#   dgmgrl <all parameters>
# Without parameters 'dgmgrl /' is used.
#
# Environment: see zk_lib.sh (ZK_RLWRAP, ZK_NORLWRAP, ZK_NOCOMPLETE, ZK_RLWRAP_OPT)

set -u
# shellcheck source=zk_lib.sh
. "$(dirname "$(readlink -f "$0")")/zk_lib.sh"

zk_require_oracle_home dgmgrl

if [ $# -eq 0 ]; then
  set -- /
fi

# tab completion of the dgmgrl commands (rlwrap filter), only for dgmgrl, see ../rlwrap/README.md
export ZK_COMPLETE_DG=1
zk_run "${ORACLE_HOME}/bin/dgmgrl" "$@"
