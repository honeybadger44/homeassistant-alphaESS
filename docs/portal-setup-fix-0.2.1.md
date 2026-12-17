# Portal setup compatibility correction — 0.2.1

The 0.2.0 reconfigure form collapsed region lookup, login, response validation,
site listing and pair matching into one generic error. The owner's report does
not establish which stage failed, and does not establish invalid credentials.

Comparison with the earlier client at alphaess-personal-ha commit 1165bdf found
two introduced restrictions: the regional base URL was required to end in /api,
and every response was required to be HTTP 200. The earlier client accepted both
host-root and /api bases and successful 2xx responses. The public portal reference
also accepts successful non-200 responses and does not require the /api suffix.

Offline regressions reproduced rejection of a trusted host-root regional base
and a valid HTTP 201 login response. Version 0.2.1 restores compatibility while
retaining HTTPS, vendor-domain, port, userinfo, path and redirect validation.
Requests append paths to the actual returned base rather than guessing a prefix.
Password encoding matches the earlier client and is unchanged.

Setup now reports its exact safe stage and sanitized reason, including HTTP
status when applicable. No email, password, bearer token or response body is
included. This distinguishes an authentication rejection from a later site error.

These are confirmed compatibility defects, but neither is confirmed as the
owner's actual failing response. No real-account login was attempted. Install
0.2.1, restart HA and retry Reconfigure once. If it fails, the new displayed
stage/reason is the next evidence needed; no raw configuration is required.
