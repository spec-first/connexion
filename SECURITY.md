# Security Policy

## Reporting a vulnerability

Please do not report security vulnerabilities through public GitHub issues.

Instead, report them privately through
[GitHub's private vulnerability reporting](https://github.com/spec-first/connexion/security/advisories/new).
Include a description of the issue, the affected versions, and steps to reproduce it.

## Supported versions

Security fixes are released for the latest 3.x version of Connexion.

## Scope

Connexion treats your OpenAPI specification, and everything it references, as trusted application
code. The specification names the Python functions that Connexion calls, so anyone who can change it
can run code in your application. Issues that require control over the specification are therefore
not considered vulnerabilities in Connexion. See
[Trusting your specification](https://connexion.readthedocs.io/en/latest/security.html#trusting-your-specification)
in the documentation for details.
