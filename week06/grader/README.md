# Week 06: test your own plugin

Use these tests to check the plugin you claimed in your group's DESIGN.md.
You can test your work before every teammate has finished: the grader loads
your file together with reference implementations of the other plugins.

**Grader on Bitbucket:** [week06/grader](https://bitbucket.org/ccny_kbrown6/csc36000_fall2026/src/main/week06/grader/).
The [assignment](../README.md) describes the full requirements.

## 1. Get the instructor repository

Sign in to Bitbucket with the account that has access to the course repository.
Keep the instructor repository and your group repository in separate folders.

If you have not cloned the instructor repository, run this from a folder where
you keep your projects:

```sh
git clone https://bitbucket.org/ccny_kbrown6/csc36000_fall2026.git instructor-csc36000
cd instructor-csc36000
```

You can also use the clone command shown by Bitbucket's **Clone** button if you
already use SSH. The instructor repository supplies the test runner and starter;
your implementation stays in your group repository.

If you already have an unchanged instructor clone, open its folder and update it:

```sh
git switch main
git pull --ff-only
```

If Git reports local edits, keep those edits and ask for help before replacing
anything. Check that `week06/grader/grade_week06.py` exists after the update.
If the folder is not available on Bitbucket yet, check with the instructor about
when the grader will be published.

## 2. Set up Python once

Use Python 3.12 in a normal Linux or macOS terminal. On Windows, use a WSL
terminal. The tests start local node processes that communicate over local TCP
ports; you do not need to start the nodes yourself.

Run the following from the **root of the instructor repository**, the folder
containing `week06/`. Stay in that folder for the remaining commands.

```sh
python3.12 --version
python3.12 -m venv .venv-week06
.venv-week06/bin/python -m pip install -r week06/grader/requirements.txt
```

The environment is outside `week06/` so the grader does not copy installed
packages into each temporary test application. These commands do not require
activating the environment: each command names its Python executable directly.

Use the supplied dependencies. The generated protobuf code requires protobuf
7.35.1; do not edit or regenerate the provided stubs to use an older version.

## 3. Check that the starter works

```sh
.venv-week06/bin/python week06/grader/grade_week06.py --starter
```

This runs three checks: a two-node cluster, a five-node cluster, and the pause
control. All three should pass. This checks the provided starter and your test
environment; it does not test your implementation yet.

If these checks fail, save the output and resolve the setup issue before
interpreting a failure as a problem with your plugin.

## 4. Choose your role

Use the role matching the file you claimed. The role name has **no .py suffix**.

| Your claimed file | Value for --role | Applicable checks |
| --- | --- | ---: |
| `partitioning.py` | `partitioning` | 4 |
| `replication.py` | `replication` | 2 |
| `write_completion.py` | `write_completion` | 4 |
| `leader_replication.py` | `leader_replication` | 2 |
| `conflicts.py` | `conflicts` | 3 |
| `processing_guarantees.py` | `processing_guarantees` | 3 |
| `request_routing.py` | `request_routing` | 3 |
| `leader_election.py` | `leader_election` | 1 |
| `session_models.py` | `session_models` | 2 |
| `atomic_commit.py` | `atomic_commit` | 3 |

First run the reference implementation for your role to check that its tests
work in your environment. For example, for partitioning:

```sh
.venv-week06/bin/python week06/grader/grade_week06.py \
  --role partitioning \
  --plugin week06/grader/reference/partitioning.py
```

Replace both occurrences of `partitioning` with your role. Its applicable checks
should pass before you compare your own results.

## 5. Run the tests against your file

In your **group repository**, select the branch containing your implementation
and save the file in your editor. The grader reads the file currently on disk,
including saved edits that you have not committed. It does not switch branches
or select an older commit for you.

Back at the root of the **instructor repository**, run the command for your role.
This example tests a partitioning submission:

```sh
.venv-week06/bin/python week06/grader/grade_week06.py \
  --role partitioning \
  --plugin "/absolute/path/to/your-group/week06/platform/plugins/partitioning.py" \
  --json week06/grader/partitioning.results.json
```

Replace the quoted path with the full path to **your** file. Keep the quotes if
your folders contain spaces. Also change the role and result filename to match
your plugin. For example, a write-completion submission uses:

```sh
.venv-week06/bin/python week06/grader/grade_week06.py \
  --role write_completion \
  --plugin "/absolute/path/to/your-group/week06/platform/plugins/write_completion.py" \
  --json week06/grader/write_completion.results.json
```

On Linux/macOS, you can open a terminal in your group repository and run `pwd`
to find its full path, then append `/week06/platform/plugins/YOUR_FILE.py`.

- `--role` chooses which checks apply.
- `--plugin` chooses your submitted file. Do not leave it pointing to
  `grader/reference/` when checking your own work.
- `--json` saves the counts and failure/error details. Running the same command
  again replaces that result file.
- `--week06` is optional. It overrides the **instructor starter** location;
  it is not how you select your group repository. Normally leave it out.

The grader copies the instructor starter into a temporary folder and replaces
only your claimed plugin. It does not edit your group file. Other roles use the
reference plugins so a teammate's unfinished file does not determine your result.

## 6. Read your results

There are 27 role tests in the file, but only the checks for your selected role
run. For partitioning, this output means you passed every applicable check:

```text
4 passed, 0 failed, 0 errors, 23 skipped / 27 tests
```

The 23 skipped checks belong to other roles and do not count against you.

| Result | Meaning | What to do |
| --- | --- | --- |
| Passed / ok | The check observed its expected result | Keep checking the remaining assignment requirements |
| Failed / FAIL | A result did not match the test's expectation | Read the named test and compare expected and actual values |
| Error / ERROR | The check could not finish normally | Read the exception; it may be a setup problem, application error, or timeout |
| Skipped | The check belongs to another role | Exclude it from your pass count |

For example, `b'seed' != b'later'` means the node returned an older value instead
of the update the test expected. Check how your plugin repairs a node that
already has an old value, not just a node missing the key completely.

The JSON file records the counts and failure/error details. The terminal output
lists the individual checks. Keep both when asking for help.

## 7. Make a change and rerun

Edit your claimed plugin in the group repository, save it, and rerun the same
command. The new run uses the saved file. Start with the first reported problem,
then check whether the change also fixes the other failures.

To keep the temporary application and node logs for debugging, add `--keep-tmp`:

```sh
.venv-week06/bin/python week06/grader/grade_week06.py \
  --role partitioning \
  --plugin "/absolute/path/to/your-group/week06/platform/plugins/partitioning.py" \
  --keep-tmp
```

The grader prints the temporary application's path. Its `.test_logs/` folder
contains node output; the harness reuses log filenames, so these files generally
describe the last cluster run. Without `--keep-tmp`, the grader normally removes
the temporary application after finishing.

## How these checks relate to your grade

Your implementation grade is out of 50: **30 points for applicable automated
checks and 20 points for code review**. Test points are:

```text
30 × applicable checks passed ÷ applicable checks run
```

For example, passing 3 of 4 checks earns 22.5/30 test points. If code review
earns 14/20, the implementation total is 36.5/50. Your design document receives
a separate grade out of 20.

The runner reports test results; it does not assign code-review or design points.
It also does not change a recorded grade when you rerun it. Follow the
instructor's directions for submitting corrections.

Passing all supplied checks does not demonstrate every requirement. Read the
assignment and your feedback for cases such as directory refresh, monotonic
reads, multileader copying, snapshot catch-up, and exactly-once processing with
resume. These also require review and demonstrations.

**Quorum timeout note:** when only two of five nodes can acknowledge,
`test_ack_quorum_is_majority_of_membership` expects an unsuccessful response
within eight seconds. The assignment also permits a timeout. If your result is
`DEADLINE_EXCEEDED` at that step, retain the output and ask the instructor to
review it. Do not assume that this result alone means your majority calculation
is wrong.

## Common setup problems

| Problem | Check |
| --- | --- |
| Bitbucket asks you to sign in or denies access | Use the account that has access to the course repository |
| `No module named grpc` or a missing protobuf module | Install the grader requirements and use `.venv-week06/bin/python` |
| Protobuf version error | Reinstall the supplied requirements; leave the generated stubs unchanged |
| Plugin file not found | Check the full `--plugin` path, filename, and quotes |
| `node.py missing` | Leave `--week06` out or point it to the instructor's `week06/` folder |
| Permission error opening local sockets | Use a terminal/environment that permits localhost connections; share the error with the instructor if it is restricted |

The harness normally stops its nodes after each check. If a run is interrupted,
or cluster startup fails, some test processes can remain. Keep the printed
temporary path and output when asking for help identifying those processes.

## Where to look in the grader

- [Starter checks](tests/test_boot.py).
- [Role checks](tests/test_roles.py).
- [Runner](grade_week06.py).
- [Cluster harness](harness.py).
- [Reference plugins](reference/): instructor implementations used to supply the
  other roles during an individual test. Your `--plugin` argument must select
  your own implementation when testing your submission.
