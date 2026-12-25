# Security policy

## Which versions get fixes

Only the newest release. Fixes come as a new version, listed in the [changelog](CHANGELOG.md).

## Report a problem

Please don't open a public issue. [Report it privately on GitHub](https://github.com/rgoshen/tankobox/security/advisories/new) instead, with:

- the version, from the foot of the home page,
- what someone could do with it, and what they need first,
- the steps to show it.

Leave out passwords, and names of files from your own collection. One person looks after Tankobox in their spare time, so there is no promised time for an answer.

## What Tankobox protects

[ARCHITECTURE.md](ARCHITECTURE.md#security) lists it. Two things are up to whoever runs it: HTTPS, through a [reverse proxy](docs/user-guide.md#use-it-from-other-devices), and trusting only that proxy's address.
