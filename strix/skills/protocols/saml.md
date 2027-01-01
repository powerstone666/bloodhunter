---
name: saml
description: SAML 2.0 SSO security testing for XML parser differentials, signature wrapping (XSW), comment injection, and assertion forgery
---

# SAML 2.0 & XML Parser Differentials

SAML Single Sign-On relies on signed XML assertions between an Identity Provider (IdP) and Service Provider (SP). Modern critical ATOs target **parser differentials** between the XML library that verifies the signature and the library/code that extracts the identity.

## High-Value Attack Surface

- SSO endpoints (`/saml/acs`, `/saml/login`, `/saml/metadata`, `/auth/saml/callback`, `/sso/saml`)
- Libraries with historic split-view CVEs: **`ruby-saml` / `omniauth-saml`** (REXML vs. Nokogiri — CVE-2024-45409, CVE-2025-25291, CVE-2025-25292, CVE-2025-66567/66568), PHP **`xmlseclibs`**, and custom Java/Python XML canonicalizers.

## Core Checks

1. **XML Signature Wrapping (XSW):** duplicate `<Assertion>` / `<Response>` elements where the validator checks the signed copy while the SP reads the unsigned attacker-modified copy (keep original `ID`/`Reference`, alter `NameID`).
2. **Parser Differentials (Split-View):**
   - **Attribute pollution / duplicate attributes** (first-wins vs. last-wins between validator and consumer).
   - **Namespace prefix confusion** and **default-namespace shadowing**.
   - **Void canonicalization / empty `Reference URI`** or missing `Transforms` validation.
   - **XPath / XSLT selector mismatch** using a valid signature from a low-privilege account on the same IdP.
3. **Comment Injection in `NameID`:** `victim@company.com<!---->.attacker.com` (check whether XML text concatenation truncates at the comment node).
4. **Replay & Audience/Destination Binding:** replay an assertion across tenants/SPs, or omit/alter `AudienceRestriction`, `Recipient`, `Destination`, and `NotOnOrAfter`.
5. **XXE / DTD Processing:** check whether external entities or DTDs are disabled during metadata/assertion parsing (`xxe` skill).
6. **SAML ↔ Local Account Linking:** verify unverified local accounts cannot hijack an incoming corporate SAML `NameID` (`oauth` skill).

## Validation Discipline

- Only test with your **own authorized test IdP/account assertions** — prove unauthorized impersonation of a second test user (`NameID`) on the target SP before filing.
- Check library versions via error messages, headers, or lockfiles (`dependency_cve_scanning` skill) and look up exact CVEs with `web_search`.
