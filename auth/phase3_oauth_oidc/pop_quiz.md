# Pop Quiz — Auth, Phase 3: OAuth 2.0 & OpenID Connect

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a technology's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech openid connect`

<!-- FORMAT: `## Technology — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Technology` + number. -->

## OAuth 2.0 Fundamentals — `day_08_oauth2_fundamentals.py`
1. Define OAuth 2.0 in one sentence, and say what insecure practice it replaces.
2. Name the four OAuth roles and who mints tokens vs who honors them.
3. What is the difference between an authorization grant (the code) and an access token, and why is the exchange two steps instead of one?
4. What is a scope, and how does OAuth use it to express least privilege?
5. Confidential vs public client — what's the distinction, and what must a public client use?
6. What is a bearer token, and what secure defaults does its nature force on you?
7. In the delegation flow, where does the user's password get typed, and what does the client end up holding instead?

## OAuth 2.0 Grant Types & PKCE — `day_09_oauth2_grant_types.py`
1. What is a "grant type," and name the three current ones with their use case.
2. Why are the implicit and resource-owner-password-credentials grants deprecated?
3. What is PKCE, and how do the verifier and challenge relate?
4. Why exactly does PKCE make a stolen authorization code useless?
5. What is the `state` parameter for, and what attack does it prevent?
6. Why must the authorization server exact-match the `redirect_uri`?
7. When do you use the client-credentials grant, and who is the resource owner there?
8. When and how does the device-code grant work?

## OpenID Connect — `day_10_openid_connect.py`
1. OAuth 2.0 vs OIDC — state the one distinction that trips people up.
2. id_token vs access_token — who is each FOR, and who consumes it?
3. Why is using a raw OAuth access token as proof of login a real vulnerability?
4. Name the standard id_token claims, and say which one you key the user on and why.
5. What is the `nonce`, and what attack does checking it defeat?
6. List the id_token validation checks and the attack each one prevents.
7. What do OIDC Discovery (`.well-known`) and JWKS give the client?

## SSO & SAML — `day_11_sso_saml.py`
1. What is SSO, and what single thing makes "one login, many apps" actually work?
2. Name the three parties in SAML SSO and each one's job.
3. A SAML assertion vs an OIDC id_token — what's the same, and what differs?
4. SP-initiated vs IdP-initiated SSO — and why is SP-initiated preferred?
5. What does the Service Provider verify on an incoming assertion before creating a local session?
6. What is Single Logout (SLO), and why is it notoriously hard — what do many deployments do instead?
7. SAML vs OIDC — when do you reach for each?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## OAuth 2.0 Fundamentals
1. OAuth 2.0 is a DELEGATED AUTHORIZATION framework: it lets a user grant a
   third-party app LIMITED access to their data on another service WITHOUT handing
   that app their password. It replaces the disaster of typing your password into
   the third-party app (which then has full, unrevocable credentials), swapping it
   for a scoped, revocable, expiring access token.
2. RESOURCE OWNER (the human who owns the data), CLIENT (the third-party app that
   wants access), AUTHORIZATION SERVER / AS (authenticates the owner and issues
   tokens), RESOURCE SERVER / RS (the API holding the data). Mnemonic: Owner,
   Client, AS, RS. The AS mints tokens; the RS honors them.
3. The GRANT (an authorization CODE) is a short-lived, single-use "proof of
   consent" — it is NOT an API credential, you can't call the RS with it; its only
   job is to be EXCHANGED at the AS. The ACCESS TOKEN is the actual bearer
   credential you send to the RS. Two steps (code→token) so the powerful token
   travels server-to-server over TLS instead of through the browser URL/redirect,
   where URLs leak.
4. A scope is a space-delimited permission string (e.g. `photos.read`). The owner
   sees the requested scopes on the consent screen and the RS enforces them on
   every call. Scopes are how OAuth encodes LEAST PRIVILEGE: the token can do
   exactly what was consented to, no more.
5. CONFIDENTIAL clients can keep a secret (a server-side web app / backend) and
   authenticate to the AS with a `client_secret` at the code exchange. PUBLIC
   clients cannot keep a secret (a browser SPA, a mobile app — anyone can crack
   the JS/binary), so they have no usable secret and MUST use PKCE to protect the
   code exchange.
6. A bearer token means "whoever bears it may use it," like cash — there's no
   built-in proof the sender is the rightful holder. So the secure defaults are
   forced: bearer tokens must travel ONLY over TLS, be short-lived, be scoped to
   least privilege, and never be logged or put in a URL.
7. The password is typed ONLY into the Authorization Server (Google's login +
   consent screen) — the client never sees it. The client ends up holding a
   scoped, time-limited, revocable ACCESS TOKEN, not the user's credentials.

## OAuth 2.0 Grant Types & PKCE
1. A grant type is the METHOD a client uses to obtain an access token.
   AUTHORIZATION CODE (+ PKCE): the default for any app with a user — web, SPA,
   mobile. CLIENT CREDENTIALS: service-to-service, no user or browser. DEVICE
   CODE: input-constrained devices (TVs, CLIs, IoT) where you approve on a phone.
2. IMPLICIT returned the access token directly in the URL fragment, and URLs leak
   (browser history, Referer, logs, shoulder-surfing); it also couldn't
   authenticate the client and had no refresh tokens — superseded by Auth Code +
   PKCE, which keeps the token out of the browser. ROPC has the third-party app
   COLLECT the user's real password and send it to the AS — exactly the
   credential-sharing OAuth exists to eliminate; no consent, breaks
   federation/MFA/SSO. Treat "use the password grant" as a design red flag.
3. PKCE = "Proof Key for Code Exchange" (RFC 7636). The client generates a random
   `code_verifier` (43+ chars) and derives `code_challenge = BASE64URL(SHA256(
   verifier))`, sending only the challenge on the `/authorize` request. At the
   token exchange it sends the verifier, and the AS recomputes SHA256 and checks
   it equals the stored challenge. It binds the code to the client that started
   the flow.
4. Because redeeming the code now ALSO requires the `code_verifier`, which never
   left the legitimate client (only the SHA-256 challenge did, and you can't
   invert it). On mobile a malicious app can register the same custom redirect URI
   and intercept the code, but without the verifier it can't complete the token
   exchange — the stolen code is useless. This defeats AUTHORIZATION CODE
   INTERCEPTION.
5. `state` is a random nonce the client generates before the redirect and verifies
   when the callback returns (returned `state` must equal the one sent). It
   prevents CSRF ON THE CALLBACK (login CSRF): an attacker who tricks your browser
   into hitting the callback with THEIR code would otherwise link your session to
   their account; matching `state` proves the callback answers a request YOU
   started.
6. If the AS accepted any `redirect_uri`, an attacker could set it to their own
   server and have the code (or token) delivered straight to them — an OPEN
   REDIRECT / code exfiltration. Exact-matching the pre-registered `redirect_uri`
   guarantees the response can only go to a URI the legitimate client controls.
7. Client credentials is for SERVICE-TO-SERVICE calls with no user and no browser
   — a backend calling another backend. There the CLIENT itself is the resource
   owner; it authenticates with `client_id` + `client_secret` and gets a token
   directly, no consent screen.
8. Device code is for input-constrained devices (smart TVs, CLIs, IoT) that can't
   show a browser/keyboard well. The device displays a short user code + a URL;
   you open that URL on your phone/laptop and approve; meanwhile the device POLLS
   the token endpoint until the approval lands, then receives its token.

## OpenID Connect
1. OAuth 2.0 is AUTHORIZATION (delegation) — it answers "may this app access this
   resource?" and says nothing trustworthy about WHO the user is. OIDC is
   AUTHENTICATION built on top of OAuth — it answers "WHO logged in?" by adding an
   ID TOKEN, a signed JWT about the user. "Log in with Google" is OIDC, not raw
   OAuth.
2. The id_token is a JWT FOR THE CLIENT — it proves who authenticated and when
   (`aud` = the client); the client VALIDATES it and reads claims, and it is NOT
   sent to resource servers. The access_token is a credential FOR THE RESOURCE
   SERVER (the API, `aud` = the API); the client treats it as opaque and just
   forwards it. Don't cross the streams.
3. An access token is a bearer credential for an API, NOT an assertion of identity
   to your app, and it may have been minted for a DIFFERENT client. Trusting "the
   user handed me a valid access token" as proof of login is the confused-deputy /
   token-substitution class of bug — an attacker can present a token obtained for
   another app and be logged in as that user. Use the id_token (validated) for
   identity.
4. `iss` (issuer — must equal the expected IdP), `sub` (subject — stable unique
   user id at the issuer), `aud` (audience — your client_id), `exp` (expiry),
   `iat` (issued-at), `nonce`. Key the user on `sub`, NOT email — emails change
   and get reused, while `sub` is the stable per-issuer identifier.
5. The `nonce` is a random value the client sends on the auth request; the IdP
   echoes it into the id_token, and the client checks it matches. It defeats
   ID-TOKEN REPLAY — it binds the token to THIS specific login request, so a
   captured older id_token can't be replayed into a new session.
6. Validate the SIGNATURE (via JWKS) — stops FORGED IDENTITY / `alg=none`. Check
   `aud` == your client_id — stops TOKEN SUBSTITUTION (a token minted for another
   app logging a user into yours). Check `iss` == expected issuer — stops a rogue
   IdP / mix-up attack. Check `exp` with small skew — stops REPLAY of an expired
   token. Check `nonce` == the one you sent — stops id-token replay.
7. Discovery: `GET https://issuer/.well-known/openid-configuration` returns the
   provider's endpoints (authorization, token, userinfo, jwks_uri, …) so the
   client configures itself instead of hard-coding URLs. JWKS: the `jwks_uri`
   serves the provider's PUBLIC signing keys, so for RS256 the client fetches the
   key by `kid` and verifies the id_token signature with only the public key.

## SSO & SAML
1. SSO (Single Sign-On) is logging in ONCE at a central Identity Provider and then
   accessing many apps without re-entering credentials, because the apps trust the
   IdP to vouch for you. What makes it work is the IdP SESSION: the first app
   triggers a real login that establishes an IdP-scoped session cookie, and every
   later app redirect finds that session and gets an assertion with no new prompt.
2. PRINCIPAL / USER (the human logging in), IDENTITY PROVIDER / IdP (authenticates
   the user, holds the SSO session, issues signed assertions — Okta, Azure AD),
   SERVICE PROVIDER / SP (the app the user wants — Salesforce, Jira — which trusts
   assertions from a configured IdP).
3. Both are a signed, audience-restricted, time-bounded assertion of identity from
   an IdP, and the SP's security checklist rhymes (verify signature, audience,
   expiry, replay). The difference is format and era: SAML sends a signed XML
   ASSERTION (older, browser-POST-based, heavy, ubiquitous in enterprise); OIDC
   sends a signed JWT id_token (modern, JSON, lighter, PKCE-friendly).
4. SP-initiated: the user starts at the app, the SP bounces them to the IdP with
   an AuthnRequest, then receives the assertion back at its ACS URL.
   IdP-initiated: the user starts at the IdP portal and clicks an app tile; the
   IdP posts an UNSOLICITED assertion to the SP. Prefer SP-initiated because the
   SP controls the request and can bind it to its own state; IdP-initiated has no
   SP-side request to correlate, which historically enabled
   assertion-injection/CSRF-style abuse.
5. The SP verifies the assertion's SIGNATURE against the configured IdP
   certificate (tamper detection), that the AUDIENCE is this SP (not another),
   that it's within its validity window (NotOnOrAfter — not expired), and that it
   hasn't been replayed. Only then does it create a LOCAL SP session.
6. SLO (Single Logout) means logging out of one app ends the session everywhere:
   the IdP notifies every SP that shared the session to kill their local sessions,
   then clears the IdP session. It's notoriously hard — an SP may be offline,
   browsers block the needed third-party requests — so many deployments instead
   rely on SHORT SP session lifetimes rather than perfect SLO.
7. Use SAML when integrating with established ENTERPRISE apps/IdPs that speak it
   (much of B2B SaaS, legacy internal apps) — it's XML, browser-POST-based, and
   heavier, but it's what many corporate IdPs expose. Use OIDC for new apps,
   mobile/SPA/native clients, or when you want JSON/JWT, PKCE, and a lighter
   footprint. OIDC is the modern default; SAML is the incumbent you must
   interoperate with.
