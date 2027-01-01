---
name: homoglyph
description: "Deterministic Unicode homoglyph and normalization test-vector guidance for authorized testing of input validation, WAF/proxy rules, and identifier/auth consistency."
---

# Unicode Homoglyph & Normalization Testing

Test whether input validation, WAF/proxy filters, and backend services normalize Unicode strings consistently on **authorized, in-scope targets**.

## Guardrails

- Only use on in-scope, authorized targets for normalization consistency testing.
- Do not use to impersonate users or disguise malicious content on systems without explicit authorization.

## Test Strategy

1. **Identify normalization boundaries**:
   - Where an edge proxy/WAF, frontend validator, and backend parser/database process the same identifier (usernames, emails, domains, filenames, SQL/XSS filter inputs, OAuth/JWT claims).
2. **Generate bounded, auditable variants** in Python using `unicodedata` and confusable codepoints (Cyrillic, Greek, Fullwidth, compatibility decompositions):

```python
import json, unicodedata

CYRILLIC = {"a": "\u0430", "c": "\u0441", "e": "\u0435", "o": "\u043e", "p": "\u0440", "x": "\u0445"}
FULLWIDTH = {chr(c): chr(c + 0xFEE0) for c in range(0x21, 0x7F)}

def variants(text: str, mapping: dict[str, str], limit: int = 10):
    out = []
    for i, ch in enumerate(text):
        rep = mapping.get(ch.lower())
        if rep:
            v = text[:i] + rep + text[i + 1 :]
            out.append({
                "value": v,
                "nfkc": unicodedata.normalize("NFKC", v),
                "codepoints": [f"U+{ord(c):04X}" for c in v],
            })
        if len(out) >= limit:
            break
    return out

print(json.dumps(variants("admin", CYRILLIC), ensure_ascii=False, indent=2))
```

3. **Check for real security impact**:
   - **Fullwidth / compatibility (`NFKC`)**: e.g. `\uff1cscript\uff1e` (`<script>`), `\uff21\uff44\uff4d\uff49\uff4e` (`Admin`), or `\u212a` (Kelvin sign `K`) bypassing a literal filter before backend NFKC normalization.
   - **Confusable spoofing**: Cyrillic/Greek lookalikes accepted as equivalent to ASCII accounts during registration, password reset, or lookup.
   - Report only when a security boundary actually breaks (filter bypass, account collision/takeover, or authz bypass).
