# Rebuild the tender workbench offline

Use Linux x86_64 with glibc, Node 24.22.3 and npm 11.19.1. The workbench release uses revision `c188d5b3eb3ac58703379090db95da0cfd6768ed` and a package-lock SHA-256 of `e8e29e5aa6d95161ee37e16025934eef85aab0588710f4bbbd5bdbe01fd44e77`. The gateway signed archive and the separately versioned workbench are verified independently.

The shared `workbench-c188d5b/` delivery contains a Git source archive, the cache of public npm tarballs, matching SHA-512 digests from the lockfile, a rebuild script, and observed network and test results. It omits packages for optional components absent on the selected host. Run these commands inside a copy on the offline host. Use empty output directories.

```sh
sha256sum --strict -c SHA256SUMS
mkdir workbench cache
tar -xf workbench-source.tar -C workbench
tar -xf npm-cache.tar -C cache
sha256sum workbench/package-lock.json
bash rebuild.sh "$PWD/workbench" "$PWD/cache"
```

The rebuild ran npm in offline mode, installed the locked modules, typechecked the source, completed the production Next.js build and passed 33 tests in nine files. The Linux namespace allowed only loopback. The socket trace of 522 processes and threads found zero non-loopback attempts and zero unresolved destinations. `observed.log` and `egress.json` record the run. The portable source archive and cache can be kept private at the installation site.

To stage a cache on another approved connected machine, use a new empty directory dedicated to the workbench and run `npm ci --cache /path/to/workbench-cache --no-audit --no-fund` from the pinned source. Transfer the source and its verified dependency cache to the matching offline platform. From the gateway checkout with its signed environment installed, call `python -m evaluation.demo --workbench /path/to/built/workbench --capture /path/to/tender.json`. [Gateway archive installation](offline-operator.md) · [Officer receipt](../tender-8412.md)
