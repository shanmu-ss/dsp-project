#!/usr/bin/env python3
"""
promote_model.py — manage the @champion alias of the GoalScorerModel registry.

The training DAG promotes automatically when a candidate beats the current
champion. This CLI is the manual escape hatch for the demo / operations:

    python airflow/scripts/promote_model.py --list          # show every version
    python airflow/scripts/promote_model.py --promote 3     # force v3 to @champion
    python airflow/scripts/promote_model.py --rollback      # revert to previous champion

After a promotion or rollback, tell the API to hot-swap the in-memory model:

    curl -X POST http://localhost:8000/reload-model

Connection:
  Tracking URI defaults to $MLFLOW_TRACKING_URI, then http://localhost:5001.
  Override with --tracking-uri. If MLflow runs behind basic-auth (prod), export
  MLFLOW_TRACKING_USERNAME / MLFLOW_TRACKING_PASSWORD — the client reads them.
"""
import argparse
import os
import sys

from mlflow.tracking import MlflowClient

REGISTERED_MODEL = "GoalScorerModel"
CHAMPION_ALIAS = "champion"
PREVIOUS_ALIAS = "previous_champion"
DEFAULT_TRACKING_URI = "http://localhost:5001"


def _client(tracking_uri: str) -> MlflowClient:
    return MlflowClient(tracking_uri=tracking_uri)


def _alias_version(client: MlflowClient, alias: str):
    """Return the version string an alias points at, or None if unset."""
    try:
        mv = client.get_model_version_by_alias(REGISTERED_MODEL, alias)
        return mv.version
    except Exception:
        return None


def _run_accuracy(client: MlflowClient, run_id: str):
    """Best-effort fetch of test_accuracy logged by the training run."""
    try:
        return client.get_run(run_id).data.metrics.get("test_accuracy")
    except Exception:
        return None


def cmd_list(client: MlflowClient) -> int:
    versions = client.search_model_versions("name='%s'" % REGISTERED_MODEL)
    if not versions:
        print("No versions registered for '%s' yet." % REGISTERED_MODEL)
        print("Train a model first (trigger training_dag) so a version exists.")
        return 1

    champion = _alias_version(client, CHAMPION_ALIAS)
    previous = _alias_version(client, PREVIOUS_ALIAS)

    versions = sorted(versions, key=lambda v: int(v.version))
    print("Registered model: %s" % REGISTERED_MODEL)
    print("%-4s %-10s %-10s %-20s %s" % ("ver", "alias", "test_acc", "created", "run_id"))
    print("-" * 78)
    for v in versions:
        marks = []
        if v.version == champion:
            marks.append("@champion")
        if v.version == previous:
            marks.append("@previous")
        alias = ",".join(marks) if marks else "-"
        acc = _run_accuracy(client, v.run_id)
        acc_s = "%.4f" % acc if isinstance(acc, (int, float)) else "-"
        created = ""
        if getattr(v, "creation_timestamp", None):
            from datetime import datetime
            created = datetime.fromtimestamp(v.creation_timestamp / 1000).strftime("%Y-%m-%d %H:%M")
        print("%-4s %-10s %-10s %-20s %s" % (v.version, alias, acc_s, created, v.run_id[:12]))

    print("-" * 78)
    print("Current @champion: %s" % (champion or "NONE — nothing is serving"))
    return 0


def cmd_promote(client: MlflowClient, version: str) -> int:
    available = {v.version for v in client.search_model_versions("name='%s'" % REGISTERED_MODEL)}
    if version not in available:
        print("Version %s does not exist. Available: %s" % (version, ", ".join(sorted(available, key=int)) or "none"))
        return 1

    current = _alias_version(client, CHAMPION_ALIAS)
    if current == version:
        print("v%s is already @champion — nothing to do." % version)
        return 0

    # Remember who we are replacing so --rollback can undo this.
    if current is not None:
        client.set_registered_model_alias(REGISTERED_MODEL, PREVIOUS_ALIAS, current)

    client.set_registered_model_alias(REGISTERED_MODEL, CHAMPION_ALIAS, version)
    print("Promoted %s v%s to @%s (was %s)." % (
        REGISTERED_MODEL, version, CHAMPION_ALIAS, ("v%s" % current) if current else "none"))
    print("Now run:  curl -X POST http://localhost:8000/reload-model")
    return 0


def cmd_rollback(client: MlflowClient) -> int:
    current = _alias_version(client, CHAMPION_ALIAS)
    target = _alias_version(client, PREVIOUS_ALIAS)

    if target is None:
        # No recorded previous champion — fall back to the next-lower version number.
        versions = sorted(
            (int(v.version) for v in client.search_model_versions("name='%s'" % REGISTERED_MODEL))
        )
        below = [v for v in versions if current is None or v < int(current)]
        if not below:
            print("No previous champion recorded and no earlier version to roll back to.")
            return 1
        target = str(below[-1])
        print("No %s alias recorded; falling back to previous version number v%s." % (PREVIOUS_ALIAS, target))

    if target == current:
        print("Previous champion is the same as current (v%s) — nothing to roll back." % current)
        return 0

    # Swap so a second --rollback toggles back to where we were.
    if current is not None:
        client.set_registered_model_alias(REGISTERED_MODEL, PREVIOUS_ALIAS, current)
    client.set_registered_model_alias(REGISTERED_MODEL, CHAMPION_ALIAS, target)
    print("Rolled back @%s to v%s (was %s)." % (
        CHAMPION_ALIAS, target, ("v%s" % current) if current else "none"))
    print("Now run:  curl -X POST http://localhost:8000/reload-model")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Promote / roll back the @champion alias of %s." % REGISTERED_MODEL,
    )
    parser.add_argument(
        "--tracking-uri",
        default=os.getenv("MLFLOW_TRACKING_URI", DEFAULT_TRACKING_URI),
        help="MLflow tracking server URI (default: $MLFLOW_TRACKING_URI or %s)" % DEFAULT_TRACKING_URI,
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--list", action="store_true", help="list all versions and the current champion")
    group.add_argument("--promote", metavar="VERSION", help="set @champion to this version number")
    group.add_argument("--rollback", action="store_true", help="revert @champion to the previous champion")

    args = parser.parse_args(argv)
    client = _client(args.tracking_uri)

    try:
        if args.list:
            return cmd_list(client)
        if args.promote:
            return cmd_promote(client, str(args.promote))
        if args.rollback:
            return cmd_rollback(client)
    except Exception as exc:
        print("ERROR: %s" % exc, file=sys.stderr)
        print("Is MLflow reachable at %s ? Check the tracking URI / credentials." % args.tracking_uri, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
