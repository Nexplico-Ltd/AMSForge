# Security Policy

## Reporting a vulnerability

Report a suspected vulnerability privately through GitHub:
[open a private report](https://github.com/Nexplico-Ltd/AMSForge/security/advisories/new), or choose
**Report a vulnerability** on the repository's
[Security page](https://github.com/Nexplico-Ltd/AMSForge/security). Submitting a report requires a
GitHub account. Do not report an unpatched vulnerability in a public issue, pull request or discussion.

Include the AMSForge version or commit, the environment, the steps or input files that reproduce the
problem, and the effect you observed. Remove confidential design data from the files you attach.

## Supported versions

Security fixes are made for the latest 1.x version only. Earlier 0.x development versions are not
supported. No response time or remediation is guaranteed.

## Scope

AMSForge compiles and runs models and testbenches with external tools. Treat models, testbenches and
project configurations from others as untrusted code, and run them in an isolated environment.
Report problems in ngspice, OpenVAF or other dependencies to those projects, unless an AMSForge
patch or its use of the tool causes them.
