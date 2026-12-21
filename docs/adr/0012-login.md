# 0012. Usernames, passwords and sessions in our own database

- Status: Accepted
- Date: 2026-12-21

## Context

Only a reviewer may approve, and we must be able to prove who did. There are a few users, and later a demo account that anyone can use to look around.

## Decision

- **Accounts** are made with `draftline user add`. There is no registration page. A user is a `reviewer`, who can decide, or a `viewer`, who can only read.
- **Passwords** are hashed with Argon2id, using a well-known library. The minimum is 12 characters.
- **Sessions** are a random code in a cookie that scripts cannot read and that other sites cannot send. The database only stores a hash of it. A session ends after 12 hours, or right away after signing out, a new password or blocking the user.
- **The backend decides** what someone may do. The dashboard passes requests on and hides buttons, but that is only for convenience.
- **The database checks it again.** A trigger refuses a decision that does not come from an active reviewer.

## Alternatives

- **Sign in with GitHub or Google.** No passwords to protect, but a demo account becomes difficult, and it adds a dependency on another company.
- **A signed token (JWT).** No database lookup needed, but then a session cannot be ended early. With a few users that lookup costs nothing.
- **Sessions in Nuxt only.** Less code in the backend. But the backend would then have to trust every request from the dashboard.

## Consequences

Users are blocked, never deleted, because decisions refer to their name. Forgotten passwords are reset by whoever runs the server. There is no second factor; for a real company with more users, sign-in through its own identity provider would be better.
