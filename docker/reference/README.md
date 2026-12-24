# Historical IIC-OSIC Reference

The Dockerfiles here retain the previous immutable IIC-OSIC base for migration
comparison. They are not build inputs of the new required profiles. To replay
an accepted historical result, export its recorded source revision and use
that revision's original Dockerfiles, locks, entrypoint and environment probe.
For example, use `git archive <recorded-commit>` to produce the source context;
follow the commands recorded in the corresponding `docs/acceptance/` record.
Do not substitute current source files or relabel old evidence with new native
binary hashes. The archived base identity remains
`docker.io/hpretl/iic-osic-tools:2025.01@sha256:cae99f40aa3c60354db4898950301dbc2b6f88aad439eaedb141c3ca67886d50`.

The retained Dockerfiles can also build current application source on that
reference base for migration investigation. Such a build is new evidence,
not a replay of the historical acceptance revision. Its native build continues
to use the recorded ngspice source and patches under `docker/ngspice/`.
