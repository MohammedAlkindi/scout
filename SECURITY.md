# Security policy

## Reporting a vulnerability

Please report security problems privately through GitHub:
[Report a vulnerability](https://github.com/MohammedAlkindi/scout/security/advisories/new).
Do not open a public issue for them.

Include what you found, how to reproduce it, and the impact you expect.
Scout is maintained by one person in their spare time, so there is no fixed
response time; you will get a reply when the report has been read.

## Supported versions

Only the current `main` branch and the live site at
<https://scoutphotography.vercel.app> are supported.

## Scope notes

Scout has no accounts and stores scouts, notes and settings only in the
visitor's browser. The server receives the search point, activity and radius
for each scout and calls public providers (OpenStreetMap through Photon or
Overpass, Nominatim, Wikidata, Wikimedia Commons and Open-Meteo). It holds no credentials in the default setup.
