# shellcheck shell=bash
#
# SQL-Zauberkasten: environment for an interactive bash.
#
# Source this file (do not execute it), for example from ~/.bashrc:
#
#     source /path/to/SQL-Zauberkasten/env.sh
#
# What it does
#   It loads the bash completions of the Zauberkasten, so that they do not have to be sourced one by one:
#
#     srvctl-completion/srvctl_completion.bash   srvctl
#     crsctl-completion/crsctl_completion.bash   crsctl
#     asmcmd-completion/asmcmd_completion.bash   asmcmd
#
#   srvctl, crsctl and asmcmd are only completed on a host with Grid Infrastructure or Oracle Restart. All of
#   them need the Oracle Local Registry (OLR), and the file /etc/oracle/olr.loc, which names it, exists on
#   exactly these hosts. Without that file the completions are not loaded (a database server without Grid
#   Infrastructure has a srvctl in its database home, but no clusterware or ASM to ask for names).
#
#   Only an interactive shell gets the completions: a script that sources this file is left alone.
#   The completions need bash 4.2 or newer; in an older bash and in other shells nothing happens.
#
# Variables (optional)
#   ZK_OLR_LOC   path of olr.loc, default /etc/oracle/olr.loc
#
# Not part of this file: the tab completion inside sq.sh (@script), dgmgrl.sh and rman.sh. It works in those
# programs and needs nothing in the shell, see rlwrap/README.md.

_zk_env_load() {
  local dir olr file

  # the completions use associative arrays and declare -g: bash 4.2 or newer
  [ -n "${BASH_VERSION:-}" ] || return 0
  if [ "${BASH_VERSINFO[0]}" -lt 4 ] || { [ "${BASH_VERSINFO[0]}" -eq 4 ] && [ "${BASH_VERSINFO[1]}" -lt 2 ]; }; then
    return 0
  fi
  # interactive shells only
  case $- in
    *i*) ;;
    *) return 0 ;;
  esac

  dir=$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")

  # srvctl, crsctl and asmcmd: only with Grid Infrastructure or Oracle Restart, see above
  olr=${ZK_OLR_LOC:-/etc/oracle/olr.loc}
  if [ -r "${olr}" ]; then
    for file in srvctl-completion/srvctl_completion.bash crsctl-completion/crsctl_completion.bash \
      asmcmd-completion/asmcmd_completion.bash; do
      if [ -r "${dir}/${file}" ]; then
        # shellcheck source=/dev/null
        . "${dir}/${file}"
      fi
    done
  fi
}

_zk_env_load
unset -f _zk_env_load
