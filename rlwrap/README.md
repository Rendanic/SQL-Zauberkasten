# rlwrap in the SQL-Zauberkasten

`sq.sh` (and `sqzk.sh`) start sqlplus, `rman.sh` rman and `dgmgrl.sh` dgmgrl below [rlwrap](https://github.com/hanslub42/rlwrap),
for a command history and line editing. This directory holds the rest that belongs to it: a filter for the **tab completion of
`@script`** in sqlplus, a filter for the **tab completion in dgmgrl**, one for the **tab completion in rman** and the choice of the rlwrap binary.

## Tab completion of `@script`

Tab behind `@`, `@@` or `start` walks through the directory tree of the scripts, one level at a time, without `.sql`:

```
SQL> @sess<TAB>            ->  @session/
SQL> @session/swu<TAB>     ->  @session/swuser
SQL> @session/sw<TAB><TAB>     lists swall  swuser ...
```

- The scripts are searched where sqlplus finds them: in the working directory and in the directories of `SQLPATH`
  (`sqzk.sh` sets `SQLPATH` to the `sql` directory of the Zauberkasten). Several directories are merged.
- Directories end with `/` and no space is added, scripts get a space (the parameters follow).
- Upper and lower case of the name are not distinguished (`@tbs/TBSINF<TAB>` gives `@tbs/tbsinfo`). Names that start with `_` or `.`
  (for example `_scriptinfo.txt`) only show up when you type the first character.
- Directories of the `SQLPATH` directories are all offered. In the working directory only the directories that contain `.sql` files
  (up to three levels down) are, so a `$HOME` full of other directories does not clutter the list.
- Everywhere else Tab completes **file names**: `spool /tm<TAB>`, `host ls /u0<TAB>`, `prompt ...`. rlwrap asks the filter for completions
  only in its file name mode, so `sq.sh` starts it with `-c` (and with `-e ''`, so nothing is added behind a completion; the filter adds the
  space behind a script name). Before there was no completion at all. Words of SQL statements are not completed.
- `startup` does not start a script.

### Description and parameters: Alt-h

Alt-h shows what the script on the line is about, in the line below the prompt:

```
SQL> @session/swuser 5      (press Alt-h)
session/swuser: Sessions for a connected user | 1: DB_USERNAME | 2: SQL_ID
```

The description is the one in the `_scriptinfo.txt` of the directory of the script. The parameters are the `-- Parameter N:` lines in the
header of the script (next section). A longer text is cut to the width of the terminal.

The key is bound in `zk_inputrc`. rlwrap reads it instead of your `~/.inputrc`, which is included first (`/etc/inputrc` as well),
so your own settings stay. If you set `INPUTRC` yourself it is kept and there is no Alt-h: add this line to your file to get it:

```
"\eh": rlwrap-hotkey-without-history
```

### Layout of the parameters in a script

One line per parameter in the header of the script. Only this layout is read, spelled exactly like this:

```
-- Parameter 1: DB_USERNAME
-- Parameter 2: SQL_ID
```

Two dashes, one blank, `Parameter`, the number, a colon. The text behind the colon is free. Other spellings (`prompt Parameter 1:`, `-- Parameter 1.`,
`-- parameter 1:` ...) are ignored for now: scripts that use them are shown without parameters. The completion of the names works for all scripts.

`tools/check_script_params.py` shows which scripts still have to be adapted. It changes nothing:

```bash
python3 tools/check_script_params.py          # with the names of the scripts
python3 tools/check_script_params.py --quiet  # only the numbers
```

It lists the scripts that use `&1`, `&2` ... without `-- Parameter N:` lines, whose numbering is not 1, 2, 3 ..., that use a higher `&N`
than there are lines, and that are missing in the `_scriptinfo.txt` of their directory.

### Requirements

The completion is switched on by `sq.sh`, `dgmgrl.sh` and `rman.sh` when everything is there. If something is missing, rlwrap starts as before and says nothing:

- `python3` (3.6 or newer, only the standard library is used)
- an rlwrap that comes with its Python filter library `rlwrapfilter.py`. It is looked for next to the rlwrap that is used
  (`<prefix>/share/rlwrap/filters`, usually `/usr/share/rlwrap/filters`), because the library has to fit the version of rlwrap.
  rlwrap 0.47 and 0.48 have it.

## Tab completion in dgmgrl

`sql/dgmgrl.sh` starts dgmgrl below rlwrap (`dgmgrl /` without parameters, otherwise everything is passed on) and completes what dgmgrl allows at
this place:

```
DGMGRL> sw<TAB>                                                  ->  switchover
DGMGRL> switchover to <TAB><TAB>                                     lists the standby databases (not the primary)
DGMGRL> edit database DB1_SITE2 set property LogX<TAB>           ->  LogXpt (LogXptMode, LogXptStatus)
DGMGRL> edit database DB1_SITE2 set property LogXptMode <TAB>    ->  =
DGMGRL> edit database DB1_SITE2 set property LogXptMode = <TAB><TAB>   lists ASYNC  FASTSYNC  SYNC
DGMGRL> show database verbose <TAB><TAB>                             lists the databases of the configuration
```

- **Commands and keywords** come from the help of the dgmgrl that is used (`help` and `help <command>`), so the completion follows its version
  (26ai: 29 commands with 102 forms). Keywords are offered in the case you typed them (`SHOW ` gives `DATABASE`, `show ` gives `database`).
  The help is read once, at the first Tab (a fraction of a second).
- **Names** are asked from your open session with `show configuration` and `show database verbose <database>`, without a second connection:
  the databases (members), the instances, the name of the configuration and the property names of the database or the configuration you typed.
  So they belong to the login you use (`/` or `sys@service`). They are kept for 15 seconds (members) and 60 seconds (properties). A command that
  changes the configuration (`add`, `remove`, `edit`, `switchover` ...) makes the filter ask again. When you are not logged on there are no names,
  only keywords, and no waiting.
- `switchover`, `failover`, `reinstate` and `convert` offer the standby databases only.
- **Values** of a few properties: `LogXptMode`, `Binding`, `LogShipping`. `DGConnectIdentifier` offers the TNS aliases.
- **TNS aliases** behind `connect user/password@` and `CONNECT IDENTIFIER IS`, from the `tnsnames.ora` (`TNS_ADMIN`, otherwise the base home and the
  home, `IFILE=` is followed).
- **File names** (from rlwrap) where dgmgrl expects a file: `@script`, `spool`, `export configuration to`, `import configuration from`, `host` ...
- **Not completed**: initialization parameters (`SET PARAMETER`), tags, pluggable database names, observer names, the values of `SET STATE`, and the
  values of the other properties.

The same variables as for `sq.sh` apply (`ZK_NOCOMPLETE=1`, `ZK_RLWRAP_OPT`, `ZK_FILTER_DEBUG`).

## Tab completion in rman

`sql/rman.sh` starts rman below rlwrap and completes what the RMAN parser accepts at the cursor:

```
RMAN> sh<TAB>                                  ->  show  shutdown
RMAN> backup <TAB><TAB>                            lists what may follow backup
RMAN> backup tablespace <TAB><TAB>                 lists the tablespaces (root, SYSTEM, PDB$SEED:SYSTEM, ORCLPDB:USERS ...)
RMAN> backup datafile <TAB><TAB>                   lists the file numbers
RMAN> list backup of pluggable database <TAB>      lists the pluggable databases
RMAN> list backup tag <TAB>                        lists the tags of the backups
RMAN> configure device type <TAB>                  disk  sbt  sbt_tape
```

- **Keywords** are not described anywhere in RMAN, so the filter asks the parser: it starts `rman` (no connection needed) with the text typed so
  far and a bad word (`backup tablespace );`). The syntax error names the words that would have been accepted (`RMAN-01009 ... expecting one of`).
  So the completion fits the RMAN that is used. The answers are kept in memory and in a file (`$XDG_CACHE_HOME/zk-rman/`, one per rman binary).
  The failed statements leave trace files in the ADR of the client, the filter deletes them again.
- At the start of a line the parser cuts its list off. A list of known commands is checked one by one against the parser instead.
- **Names** (tablespaces, file numbers, pluggable databases, tags, backup keys) are asked from the open session with `report schema` and
  `list backup summary` and kept for 30 seconds; a command that changes things (`backup`, `delete`, `configure` ...) makes the filter ask again.
  This is only done at the `RMAN> ` prompt, never in the middle of a statement (`2> `), and not when you are not connected to a target
  (then only keywords are offered).
- A statement over several lines and the inside of a `run { }` block are completed like a single line.
- **File names** (from rlwrap) behind `format`, `to`, `from`, `like`, `backuppiece`, `spfile` ... where a quoted string is expected.
  `host`, `sql`, `spool` and `@script` are passed on to rlwrap.
- **Not completed**: a name where the kind is not known from the word in front of it, dates and numbers, the SQL statements of `sql '...'`, and
  part of `alter` (the parser does not list all of it).

The same variables as for `sq.sh` apply (`ZK_NOCOMPLETE=1`, `ZK_RLWRAP_OPT`, `ZK_FILTER_DEBUG`).

## Which rlwrap is used

`zk_find_rlwrap` in `sql/zk_lib.sh` takes the first one it finds:

1. `ZK_RLWRAP`, if you set it (full path of an rlwrap binary)
2. **`rlwrap` from your `PATH`.** An installed rlwrap always wins (`dnf install rlwrap`).
3. A bundled static rlwrap in `rlwrap/static/<uname -m>/rlwrap`, only if there is none installed, and only if it is executable and
   `--version` works. There is no such binary in the repository at the moment, so this step does nothing yet.
4. None: `sq.sh` starts without rlwrap and tells you so.

The old prebuilt rlwrap 0.32 binaries that used to be in this directory are removed (they crashed on current systems). They are still in the Git history.

## Variables

| Variable | Meaning |
|---|---|
| `ZK_RLWRAP` | full path of the rlwrap binary to use |
| `ZK_NORLWRAP=1` | no rlwrap at all (no history, no completion) |
| `ZK_NOCOMPLETE=1` | rlwrap, but without the filter (no completion of `@script`, no Alt-h, no completion in dgmgrl and rman) |
| `ZK_RLWRAP_OPT` | options for rlwrap, default `-w 200 -i` (the options of the filter, `-c -z zk_filter.py -e ''`, are added to them) |
| `ZK_FILTER_DEBUG=<file>` | the filter writes every completion and hotkey call (what it got and what it answered) to this file, to see why something does not work |
| `INPUTRC` | your own readline file; if set it is used as it is (see Alt-h) |

`sq.sh` also sets `ZK_COMPLETE_SQL=1`, `dgmgrl.sh` sets `ZK_COMPLETE_DG=1`, `rman.sh` sets `ZK_COMPLETE_RMAN=1`, and the filter setup sets `RLWRAP_FILTERDIR` (our directory, rlwrap looks for the filter there) and
`ZK_FILTERLIB` (the library of the installed rlwrap) for the programs it starts. You do not need to set these.

## Files

| File | Purpose |
|---|---|
| `zk_filter.py` | the rlwrap filter of `sq.sh`: completion of `@script` and Alt-h |
| `zk_dg_filter.py` | the rlwrap filter of `dgmgrl.sh`: asks the open session for names, picks the values for the placeholders |
| `zk_dg.py` | the grammar of the dgmgrl commands (from its help) and the readers of its answers, no rlwrap needed |
| `zk_rman_filter.py` | the rlwrap filter of `rman.sh`: asks the open session for names, adds file names where they belong |
| `zk_rman.py` | asks the RMAN parser what may follow, the readers of `report schema` and `list backup summary`, no rlwrap needed |
| `zk_scriptdoc.py` | reads the parameters and the description of a script (also used by `tools/check_script_params.py`) |
| `zk_inputrc` | binds Alt-h to the filter and includes your own readline files |
| `zk_completion.sh` | sourced by `sql/zk_lib.sh`: finds the filter library and sets up the options |
| `test_zk_filter.py` | unit tests of the `@script` filter and the parser: `python3 -m unittest rlwrap/test_zk_filter.py` |
| `test_zk_dg.py` | unit tests of the dgmgrl grammar and filter: `python3 -m unittest rlwrap/test_zk_dg.py` |
| `test_zk_rman.py` | unit tests of the rman completion: `python3 -m unittest rlwrap/test_zk_rman.py` |
| `testdata/` | the help and some answers of dgmgrl 26ai and of the rman parser, recorded for the unit tests |
| `test_zk_lib.sh` | tests of the choice of the rlwrap binary and of the filter setup, with stand-ins for rlwrap: `bash rlwrap/test_zk_lib.sh` |

## Limits

- Only `.sql` files are offered. A name with a dot in it (`a.b.sql`) is completed up to the dot and after it.
- The description of Alt-h is one line. Many or long parameters are cut at the width of the terminal.
- The completion is for the SQL client of `sq.sh` (sqlplus and SQLcl). It does not know what a script does with its parameters.
- Names of directories have to be typed in the right case (the file system is case sensitive and so is sqlplus), only the last
  part of the name is matched without regard to case.
- The names of the parameter values (users, owners ...) are not completed, only described.

## Tested

- **sqlplus 19.33 with rlwrap 0.47** (Oracle Linux 9, python 3.9) through `sq.sh`: `@`, `@@` and `start`, one level at a time, no space behind a
  directory and one behind a script, a completed script is really started, Alt-h shows description and parameters, a script without parameters shows only
  the description, SQL text is not touched, file names behind `prompt`.
- **rlwrap 0.48** (nix) with `cat` as client: the same completions and Alt-h.
- `ZK_NOCOMPLETE=1`, and a `PATH` without `python3`: rlwrap runs without the filter.
- **dgmgrl 26ai (23.26.4) with rlwrap 0.47** (Oracle Linux 10, the Data Guard configuration of the molecule scenario `dataguard`) through `dgmgrl.sh`:
  commands, `switchover to` (standby only), property names of a database, `=` and the values of `LogXptMode`, a completed line that dgmgrl accepts,
  the session undisturbed by the questions, not logged on (`dgmgrl.sh -silent`), TNS aliases from the `tnsnames.ora` of a read-only home, `ZK_NOCOMPLETE=1`.
- **rlwrap 0.48** (nix) with a stand-in for dgmgrl that answers with the recorded outputs: the same questions to the session.
- **rman 26ai (23.26.4) with rlwrap 0.47** (same container) through `rman.sh`: commands, tablespaces (with `PDB:` names), file numbers, pluggable
  databases, tags, `configure device type`, a completed line that rman executes, a statement over two lines, the inside of a `run { }` block,
  `rman.sh nocatalog` (not connected: keywords only), `ZK_NOCOMPLETE=1`; no trace files left in the ADR of the client.
- The unit tests (`test_zk_filter.py`, `test_zk_dg.py`, `test_zk_rman.py`) and `test_zk_lib.sh`; `shellcheck -x` and `shfmt -i 2 -ci` are clean.
- **Not tested**: rlwrap older than 0.47, Python 3.6 (the code uses nothing newer, but it was run with 3.9 and 3.12), SQLcl, a static rlwrap
  (there is none in the repository yet, step 3 of the choice is only tested with a stand-in), the rman of 19c, the dgmgrl of 19c (its grammar is read from its own
  help, but that help was not compared with the one of 26ai), configurations with far sync, observers or more than two members.
