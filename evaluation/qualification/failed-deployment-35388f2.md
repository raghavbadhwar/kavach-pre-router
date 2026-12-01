# Balanced deployment startup egress finding

Frozen candidate `35388f264e6d3cc18e357acfeac472131dd196f9` used the original gateway application with a pinned HAProxy front end and four workers. Its signed offline archive SHA-256 was `15ec380379861997ad2d152d9a86ec2410e97e1421798a34f4fefbee8c37e6fe`, and its signed deployment description SHA-256 was `e9bad1e76f8969a190c0c76c361dc8c7468b0170b32256434a280c20fa3eeef3`. Installation and component extraction recorded zero non-loopback and unresolved attempts.

Two independent startup traces, including the actual signed fixture, each recorded one attempted UDP connection to the configured non-loopback DNS resolver on port 53. The network namespace rejected it with `ENETUNREACH`. The four workers and front end became ready and served the fixture successfully. The attempted connection fails the frozen sovereignty gate.

The per-process trace identified the pinned HAProxy executable, its read of `/etc/resolv.conf`, and the subsequent connection. Its SHA-256 is `beb8cb9` (abbreviated). HAProxy 3.0 initializes an implicit resolver for its internal HTTP client unless disabled in global configuration. All configured Kavach front and backend addresses were already numeric loopback addresses. The isolated test therefore exposed a startup behavior that fixture request counts and a successful readiness check could miss.

No blind fifth-corpus request was sent on this build. Qualification stopped before the formal timing run. The unchanged sealed fifth corpus is available for its first independent trial once a new frozen, signed build passes startup and fixture socket-attempt checks.
