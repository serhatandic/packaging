---
name: Citus release checklist template
about: Run the Citus Release workflow to open the tracking issue automatically.
title: Release vX.Y.Z
labels: release_checklist

---

Do not open this issue manually.

Run the [Citus Release workflow][release-workflow] with the Citus release tag
(`vX.Y.Z`). It opens or updates the `all-citus` and `pgxn-citus` pull requests
and creates this tracking issue with the checklist and pull request links
filled in.

After open-source Citus is released, open the Enterprise release checklist
separately.

[release-workflow]: https://github.com/citusdata/packaging/actions/workflows/citus-release.yml
