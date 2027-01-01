---
name: password_reset
description: "Comprehensive password & email reset security testing: host header poisoning, array/HPP/email injection, token leakage & predictability, non-expiring/reusable tokens, and cross-account IDOR."
---

# Password & Email Reset Testing

Test every stage of the password/email reset flow (`forgot-password` request, token generation/delivery, and reset confirmation) using your own `mail.tm` test accounts (`user_a`, `user_b`) so you can inspect real generated tokens and emails safely.

## 1. Host & Header Poisoning (Reset Link Hijacking)

Backends often build the reset URL from request headers instead of a fixed server-side origin:
- Run `replay_tamper_suite(request_id=..., presets=["password_reset"])` or `repeat_request` with:
  - `Host: <oob-host>` / `X-Forwarded-Host: <oob-host>` / `X-Host: <oob-host>` / `X-Forwarded-Server: <oob-host>` / `Forwarded: host=<oob-host>`
  - `Origin: https://<oob-host>` / `Referer: https://<oob-host>/`
  - Port/userinfo tricks: `Host: target.com:@<oob-host>` or `X-Forwarded-Host: target.com.<oob-host>`
- Check the email received in `mail.tm` (and `poll_oob_interactions` if using an OOB probe) to see if the reset link domain or path changed.
- Also check body parameters that override the link target: `"redirect_url"`, `"callback_url"`, `"next"`, `"continue"`, `"reset_url"`.

## 2. Array, HPP, Multi-Recipient & Email Header Injection

Test how the parser vs. mailer handles multiple or malformed recipients:
- **JSON array:** `{"email": ["user_b@mail.tm", "user_a@mail.tm"]}`
- **Delimiter-separated string:** `"user_b@mail.tm,user_a@mail.tm"`, `"user_b@mail.tm;user_a@mail.tm"`, `"user_b@mail.tm user_a@mail.tm"`
- **HTTP Parameter Pollution (form/query):** `email=user_b@mail.tm&email=user_a@mail.tm` (validator checks first, mailer sends to last or all)
- **Extra recipient fields:** `{"email": "user_b@mail.tm", "cc": "user_a@mail.tm", "bcc": "user_a@mail.tm"}`
- **SMTP / newline injection:** `"user_b@mail.tm%0d%0aCc:user_a@mail.tm"` or `"user_b@mail.tm\r\nBcc:user_a@mail.tm"`

## 3. Token Leakage & Predictability

- **Response / header leakage:** Inspect the full HTTP response of the reset-request endpoint (`view_request` / `repeat_request`) for leaked `token`, `reset_url`, `otp`, or `code` in JSON, HTML hidden inputs, `Location`, or debug headers.
- **`Referer` leakage:** Check if the reset landing page loads external assets/analytics while `?token=...` is in the URL.
- **Predictability & entropy:** Trigger 2–3 reset requests for your own `mail.tm` account and inspect the tokens:
  - Is it a short numeric/alphanumeric code, sequential integer, `base64(email|timestamp)`, `md5(timestamp)`, or time-based UUIDv1?
  - If it's a JWT, inspect it with `inspect_auth_token`.
  - **OTP safeguard:** Never brute-force codes longer than 4 digits.

## 4. Non-Expiring, Reusable & Cross-Account (IDOR) Tokens

- **Token reuse (non-expirable / single-use bypass):**
  1. Complete a password reset for `user_a` using `token_1`.
  2. Replay the exact same `token_1` again—does it allow a second password reset?
  3. Request `token_2` without using `token_1`—does `token_1` still work? Does `token_1` survive normal login or password change?
- **Cross-account token / IDOR:**
  1. Generate a valid reset token `token_a` for `user_a`.
  2. In the confirm-reset request, keep `token: token_a` and swap `email`, `user_id`, `username`, or `account_id` to `user_b`.
  3. Also test omitting `token`, sending `token: ""`, `token: null`, `token: []`, or `token: true`.
- **Session invalidation:** After resetting `user_a`'s password, verify whether `user_a`'s previously saved session (`get_auth_session("user_a")`) still works on authenticated endpoints.

## 5. Normalization & Account Enumeration

- **Email normalization collisions:** Test `+alias` (`user_a+1@mail.tm`), case differences (`User_A@mail.tm`), trailing dots/spaces, and Unicode homoglyphs (see `homoglyph` skill).
- **Enumeration:** Compare status codes, error messages, and response times between valid and non-existent emails.
