# Workflow maintenance

For workflow inputs and everyday use, see the [README](../README.md).

## Organization fork sync

[Sync organization forks](../.github/workflows/sync_org_forks.yml) runs hourly at minute 23. A manual run defaults to dry-run. Turn off `dry_run` to apply fast-forwards. Every run records the result and available SHAs for each fork in its Actions summary. If the fork has commits of its own or the default branches differ, reconcile the histories or settings before retrying.

- Create the `fork-sync` environment in `hugegraph/actions`. Under **Deployment branches and tags**, choose **Selected branches and tags** and add `master` as the only branch rule. Store `FORK_SYNC_TOKEN` as an environment secret and remove any previous repository or organization secret of the same name accessible to `hugegraph/actions`.
- Have a maintainer create a dedicated fine-grained PAT with `hugegraph` as **Resource owner** and only the repositories under `FORKS` selected. Grant **Contents: read and write** and **Workflows: read and write**. GitHub grants **Metadata: read** automatically. Obtain organization approval if required. The token holder must already qualify for direct ref updates under every applicable ruleset on the target branch. GitHub rejects updates that the token holder cannot make. Check the existing rulesets for HugeGraph, Toolchain, Computer, and Doc before rollout.
- Set a 90-day expiration or follow the organization's shorter limit. Set a maintainer reminder seven days before expiration. Rotate the secret, run dry-run with the replacement, verify the next fast-forward, and revoke the previous token.
- To add a fork, grant it access on the existing PAT and add one line under `FORKS`. Run a manual dry-run and check the new row, then verify the next write run. To remove a fork, delete its line, check the next manual dry-run, and remove its PAT access. Secret visibility stays scoped to `hugegraph/actions` in both cases.
- Before merging a change that first enables the schedule, test the same API calls with the dedicated PAT. Cover both a fast-forward that updates a workflow file and a fast-forward on a ruleset-protected default branch. Verify the resulting SHAs and repeat the check to confirm it skips an equal SHA. If a protected fork is already current, wait for an upstream commit to test a real update.
- After that test, disable **Upstream Sync** (`sync.yml`) in the `hugegraph/hugegraph-ai` fork's Actions settings. Cancel its queued and in-progress runs and confirm they have stopped before merging the scheduled workflow. An existing run can still restore old workflow files and add a commit to the fork. The upstream copy remains available to other forks.

## Registry access

### Docker Hub and GHCR

- Configure `DOCKERHUB_USERNAME` and `DOCKERHUB_PASSWORD` with write access to the destination Docker Hub repositories. The Helm repository is `hugegraph/hugegraph-helm` and must be public.
- GHCR publication uses `GITHUB_TOKEN` with `packages: write`. An existing package must grant `hugegraph/actions` write access and allow anonymous pulls.
- Latest image workflows can update their `LAST_*_HASH` repository variable after publication. Validation-only runs leave these variables unchanged.
- Daily Helm runs use the same `PERSONAL_ACCESS_TOKEN` secret as latest image publishers to create or update `LAST_HELM_HASH`. Its value is the last commit affecting Apache's `helm/hugegraph` directory at the tested source revision. It advances only after both registries are published, signed and verified. No initial variable value is required; a missing value triggers the first publication. Manual runs and release runs leave it unchanged.

### Python indexes

Create GitHub environments `testpypi` and `pypi`, each with a `PYPI_API_TOKEN` that can upload every selected package. A token scoped only to `hugegraph-python` cannot publish `hugegraph-mcp`.

Restrict the `pypi` environment to this repository's `master` branch, require maintainer approval, and disable administrator bypass. This restriction applies to the workflow branch, not the selected source ref. Allow branch testing in `testpypi`.

Validation-only runs do not request approval or receive an upload token. Publishing both packages requests one approval; the token is available only to the upload steps.

## Helm and Python publication recovery

Use **Re-run failed jobs** to resume publication with the retained artifacts. Do not repackage an existing version: the bytes may change, and conflicting registry contents are rejected.

The Helm publication bundle is retained for 30 days and Python artifacts for 14 days, subject to repository policy. If those artifacts have expired or been deleted, recovery fails; publish a new version instead. The two Helm registries have no shared transaction, so one copy may already exist when the other fails.

## Artifact Hub metadata

[Publish Helm repository metadata](../.github/workflows/publish_helm_metadata.yml) updates the repository identity from [artifacthub-repo.yml](../.github/helm-ci/artifacthub-repo.yml). Run it when that identity changes. It uses the separate `artifacthub.io` OCI tag and does not modify Chart versions.

## Build and test notes

Image entry workflows define the source, Dockerfiles, platforms and component settings. Use `FROM --platform=$BUILDPLATFORM` for portable Maven/Node build stages so packaging runs natively; runtime stages use the target platform. Native libraries and architecture-specific downloads still need appropriate builds and runtime tests. See [Docker's build strategies](https://docs.docker.com/build/building/multi-platform/).

The Helm smoke test uses 1 PD + 1 Store + 1 Server with memory limits of 1/2/2 GiB, persistent volumes, and Hubble disabled. These limits are for CI, not production sizing. Tools are checksum-pinned and test images are resolved to digests; published Chart image values stay as defined in source.

Python builds test wheel and source distributions in isolated environments. With `both`, MCP uses the client artifact from the same run before publication and the published client afterward. For TestPyPI publication, it selects the matching TestPyPI client wheel; other dependencies come from public PyPI.

Local checks require no Docker or publication:

```bash
python3 -m unittest discover -s tests -p 'test_helm*.py' -v
bash tests/test_publish_prepare.sh
actionlint .github/workflows/publish_helm.yml .github/workflows/publish_latest_*.yml

uv run --no-project --python 3.11 python -m unittest discover -s tests -p 'test_python_release.py' -v
actionlint .github/workflows/publish_python.yml .github/workflows/_build_python_reusable.yml
```
