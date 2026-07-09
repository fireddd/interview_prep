# Recall — Phase 3: OAuth 2.0 & OpenID Connect

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track auth/phase3_oauth_oidc`.

## Day 08 — OAuth 2.0 Fundamentals
- Q: One-sentence definition of OAuth 2.0 and what it replaces.
  A: A DELEGATED AUTHORIZATION framework: it lets a user grant a third-party app
     LIMITED access to their data on another service WITHOUT sharing their
     password. Replaces typing your password into the app (full, unrevocable
     creds) with a scoped, revocable, expiring access token.
- Q: The four OAuth roles.
  A: Resource Owner (the human), Client (the third-party app), Authorization
     Server / AS (authenticates the owner, issues tokens), Resource Server / RS
     (the API holding the data). The AS mints tokens; the RS honors them.
- Q: Authorization grant (code) vs access token — and why two steps?
  A: The code is a single-use "proof of consent," NOT an API credential — its only
     job is to be exchanged at the AS. The access token is the bearer credential
     for the RS. Two steps so the powerful token travels server-to-server over TLS,
     never through the browser URL where it would leak.
- Q: What is a scope and how does it encode least privilege?
  A: A space-delimited permission string (e.g. photos.read). The owner sees it on
     the consent screen; the RS enforces it on every call. The token can do exactly
     what was consented to, no more.
- Q: Confidential vs public client, and what a public client must use.
  A: Confidential can keep a secret (server-side app) and uses client_secret at the
     exchange. Public can't (SPA/mobile — the code is crackable), so it has no
     usable secret and MUST use PKCE to protect the code exchange.

## Day 09 — OAuth 2.0 Grant Types & PKCE
- Q: Name the three current grant types and their use case.
  A: Authorization Code + PKCE — default for any app with a user (web/SPA/mobile).
     Client Credentials — service-to-service, no user/browser. Device Code —
     input-constrained devices (TV/CLI/IoT), approve on your phone.
- Q: Why are implicit and ROPC deprecated?
  A: Implicit returned the token in the URL fragment (URLs leak: history, Referer,
     logs), no client auth, no refresh — superseded by Auth Code + PKCE. ROPC makes
     the app handle the user's real password — the exact credential-sharing OAuth
     exists to kill; breaks consent/federation/MFA. Red flag.
- Q: What is PKCE and how do verifier and challenge relate?
  A: Proof Key for Code Exchange (RFC 7636). Client picks a random code_verifier,
     sends code_challenge = BASE64URL(SHA256(verifier)) on /authorize, then sends
     the verifier at the token exchange; the AS recomputes SHA256 and checks it
     matches the stored challenge. Binds the code to the client that started it.
- Q: Why does PKCE make a stolen code useless?
  A: Redeeming the code also needs the verifier, which never left the legit client
     (only the non-invertible SHA-256 challenge did). A malicious app that grabs
     the code via a duplicate redirect URI can't finish the exchange. Defeats
     authorization-code interception.
- Q: What is `state` and what does it prevent?
  A: A random nonce the client sends and re-checks on the callback (returned state
     == sent state). Prevents CSRF on the callback (login CSRF) — an attacker
     injecting THEIR code to link your session to their account; state proves the
     callback answers a request you started.

## Day 10 — OpenID Connect
- Q: OAuth vs OIDC — the one distinction.
  A: OAuth = AUTHORIZATION (may this app access this resource?), says nothing
     trustworthy about who you are. OIDC = AUTHENTICATION on top of OAuth (who
     logged in?) via an ID TOKEN, a signed JWT about the user. "Log in with Google"
     is OIDC.
- Q: id_token vs access_token — who is each for?
  A: id_token is a JWT FOR THE CLIENT (aud=client): proves who authenticated; the
     client validates and reads it, never sends it to an API. access_token is FOR
     THE RESOURCE SERVER (aud=API): the client forwards it opaquely. Don't cross
     the streams.
- Q: Why is using an access token as proof of login a vulnerability?
  A: An access token is a bearer credential for an API, not an identity assertion
     to your app, and may have been minted for a DIFFERENT client. Trusting it as
     login is the confused-deputy / token-substitution bug — an attacker presents a
     token minted elsewhere and logs in as that user. Use the validated id_token.
- Q: Which id_token claim keys the user, and why not email?
  A: sub — the STABLE unique user id at the issuer. Not email: emails change and
     get reused. Also validate iss (expected IdP), aud (your client_id), exp, and
     nonce.
- Q: What is the nonce and what does it defeat?
  A: A random value the client sends on the auth request; the IdP echoes it into
     the id_token and the client checks it matches. Defeats ID-TOKEN REPLAY — it
     binds the token to this specific login request so an old captured id_token
     can't be replayed.

## Day 11 — SSO & SAML
- Q: What makes "one login, many apps" actually work?
  A: The IdP SESSION: the first app triggers a real login that establishes an
     IdP-scoped session cookie; every later app redirect finds that session and
     gets an assertion with no new password prompt. SP sessions are local and
     independent; the IdP session is the shared root of trust.
- Q: The three SAML parties.
  A: Principal/User (the human), Identity Provider/IdP (authenticates, holds the
     SSO session, issues signed assertions — Okta, Azure AD), Service Provider/SP
     (the app — Salesforce, Jira — that trusts assertions from a configured IdP).
- Q: SAML assertion vs OIDC id_token — same and different?
  A: Same: a signed, audience-restricted, time-bounded identity assertion from an
     IdP; the SP checklist rhymes (signature, audience, expiry, replay).
     Different: SAML is a signed XML assertion (older, browser-POST, heavy,
     enterprise); OIDC is a signed JWT id_token (modern, JSON, lighter, PKCE).
- Q: SP-initiated vs IdP-initiated — why prefer SP-init?
  A: SP-init: user starts at the app, SP sends an AuthnRequest to the IdP, gets the
     assertion back. IdP-init: user starts at the IdP portal, IdP posts an
     UNSOLICITED assertion. Prefer SP-init: the SP controls the request and binds
     it to its state; IdP-init has no request to correlate (assertion-injection
     risk).
- Q: What is SLO and why is it hard?
  A: Single Logout: logging out of one app ends the session everywhere — the IdP
     tells every shared SP to kill local sessions, then clears the IdP session.
     Hard because an SP may be offline and browsers block the third-party requests,
     so many deployments use SHORT SP session lifetimes instead of perfect SLO.
