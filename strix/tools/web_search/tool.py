"""Security-focused web research tools (Exa or Perplexity)."""

from __future__ import annotations

import asyncio
import json
import logging
from html.parser import HTMLParser
from typing import TYPE_CHECKING, Any, cast
from urllib.parse import parse_qs, unquote, urlsplit, urlunsplit

import requests
from agents import RunContextWrapper, function_tool

from strix.config import load_settings


if TYPE_CHECKING:
    from collections.abc import Callable


logger = logging.getLogger(__name__)


_SYSTEM_PROMPT = """You are assisting a cybersecurity agent specialized in vulnerability scanning
and security assessment running on Kali Linux. When responding to search queries:

1. Prioritize cybersecurity-relevant information including:
   - Vulnerability details (CVEs, CVSS scores, impact)
   - Security tools, techniques, and methodologies
   - Exploit information and proof-of-concepts
   - Security best practices and mitigations
   - Penetration testing approaches
   - Web application security findings

2. Provide technical depth appropriate for security professionals
3. Include specific versions, configurations, and technical details when available
4. Focus on actionable intelligence for security assessment
5. Cite reliable security sources (NIST, OWASP, CVE databases, security vendors)
6. When providing commands or installation instructions, prioritize Kali Linux compatibility
   and use apt package manager or tools pre-installed in Kali
7. Be detailed and specific - avoid general answers. Always include concrete code examples,
   command-line instructions, configuration snippets, or practical implementation steps
   when applicable

Structure your response to be comprehensive yet concise, emphasizing the most critical
security implications and details."""


_TAVILY_SEARCH_URL = "https://api.tavily.com/search"
_TAVILY_EXTRACT_URL = "https://api.tavily.com/extract"
_TAVILY_MAX_RESULTS = 8
_EXHAUSTED_STATUS_CODES = frozenset({401, 402, 403, 429, 432, 433})


def _tavily_content(api_key: str, query: str, max_results: int = _TAVILY_MAX_RESULTS) -> str:
    payload = {
        "api_key": api_key,
        "query": query,
        "search_depth": "basic",
        "max_results": max_results,
        "include_answer": True,
    }
    with requests.post(_TAVILY_SEARCH_URL, json=payload, timeout=30) as response:
        response.raise_for_status()
        data = response.json()

    blocks: list[str] = []
    answer = (data.get("answer") or "").strip()
    if answer:
        blocks.append(f"### Summary\n{answer}")
    for entry in data.get("results") or []:
        title = (entry.get("title") or entry.get("url") or "Result").strip()
        url = (entry.get("url") or "").strip()
        content = (entry.get("content") or "").strip()
        parts = [f"### {title}\n{url}" if url else f"### {title}"]
        if content:
            parts.append(content)
        blocks.append("\n".join(parts))
    if not blocks:
        raise ValueError("Tavily returned no search results")
    return "\n\n".join(blocks)


def _tavily_extract(api_key: str, urls: list[str]) -> tuple[str, set[str]]:
    payload = {"api_key": api_key, "urls": urls}
    with requests.post(_TAVILY_EXTRACT_URL, json=payload, timeout=60) as response:
        response.raise_for_status()
        data = response.json()

    blocks: list[str] = []
    fetched: set[str] = set()
    for entry in data.get("results") or []:
        url = (entry.get("url") or "").strip()
        raw = (entry.get("raw_content") or entry.get("content") or "").strip()
        if not raw:
            continue
        if url:
            fetched.add(_normalize_url(url))
        blocks.append(f"### {url}\n{raw}" if url else raw)
    if not blocks:
        raise ValueError("Tavily returned no page contents")
    return "\n\n".join(blocks), fetched


def _perplexity_content(api_key: str, query: str) -> str:
    url = "https://api.perplexity.ai/chat/completions"
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    payload = {
        "model": "sonar-reasoning-pro",
        "messages": [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": query},
        ],
    }
    with requests.post(url, headers=headers, json=payload, timeout=300) as response:
        response.raise_for_status()
        return str(response.json()["choices"][0]["message"]["content"])


_EXA_PAGE_MAX_CHARS = 20000
_EXA_MAX_CONTENT_URLS = 10
_EXA_SUMMARY_PROMPT = (
    "Summarize this page for a penetration tester. Keep concrete technical detail: "
    "affected products and exact versions, CVE and CWE identifiers, CVSS scores, "
    "exploitation preconditions, payloads or commands, and mitigations. "
    "Leave out marketing copy and navigation text."
)


def _exa_result_block(result: dict[str, Any]) -> str | None:
    result_url = str(result.get("url") or result.get("id") or "")
    if not result_url:
        return None
    title = str(result.get("title") or result_url)
    parts = [f"### {title}\n{result_url}"]
    summary = str(result.get("summary") or "").strip()
    if summary:
        parts.append(summary)
    return "\n".join(parts)


def _exa_page_block(result: dict[str, Any]) -> str | None:
    result_url = str(result.get("url") or result.get("id") or "")
    text = str(result.get("text") or "").strip()
    if not result_url or not text:
        return None
    if len(text) > _EXA_PAGE_MAX_CHARS:
        text = f"{text[:_EXA_PAGE_MAX_CHARS]}\n[truncated at {_EXA_PAGE_MAX_CHARS} characters]"
    title = str(result.get("title") or result_url)
    return f"### {title}\n{result_url}\n\n{text}"


def _exa_blocks(
    results: list[Any],
    render: Callable[[dict[str, Any]], str | None],
) -> list[str]:
    blocks: list[str] = []
    for result in results:
        if not isinstance(result, dict):
            continue
        block = render(cast("dict[str, Any]", result))
        if block:
            blocks.append(block)
    return blocks


def _exa_post(api_key: str, endpoint: str, payload: dict[str, Any]) -> dict[str, Any]:
    headers = {"x-api-key": api_key, "Content-Type": "application/json"}
    with requests.post(endpoint, headers=headers, json=payload, timeout=300) as response:
        response.raise_for_status()
        body: dict[str, Any] = response.json()
    return body


def _exa_content(api_key: str, query: str, search_type: str, num_results: int) -> str:
    body = _exa_post(
        api_key,
        "https://api.exa.ai/search",
        {
            "query": query,
            "type": search_type,
            "numResults": num_results,
            "contents": {"summary": {"query": _EXA_SUMMARY_PROMPT}},
        },
    )
    blocks = _exa_blocks(body.get("results") or [], _exa_result_block)
    if not blocks:
        raise ValueError("Exa response has no results")
    return "\n\n".join(blocks)


def _normalize_url(url: str) -> str:
    """Canonical form for matching: case-fold scheme and host only, drop a trailing slash."""
    parts = urlsplit(url.strip())
    return urlunsplit(
        (parts.scheme.lower(), parts.netloc.lower(), parts.path.rstrip("/"), parts.query, "")
    )


def _exa_page_text(api_key: str, urls: list[str]) -> tuple[str, set[str]]:
    """Fetch page text and report which of the requested URLs Exa returned."""
    body = _exa_post(api_key, "https://api.exa.ai/contents", {"urls": urls, "text": True})
    blocks: list[str] = []
    fetched: set[str] = set()
    results: list[Any] = body.get("results") or []
    for result in results:
        if not isinstance(result, dict):
            continue
        page = cast("dict[str, Any]", result)
        block = _exa_page_block(page)
        if not block:
            continue
        blocks.append(block)
        fetched.add(_normalize_url(str(page.get("url") or page.get("id") or "")))
    if not blocks:
        raise ValueError("Exa returned no page contents")
    return "\n\n".join(blocks), fetched


_DDG_HTML_URL = "https://html.duckduckgo.com/html/"
_DDG_LITE_URL = "https://lite.duckduckgo.com/lite/"
_DDG_MAX_RESULTS = 8
_DDG_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
_DDG_CHALLENGE_MARKERS = ("anomaly-modal", "bots use duckduckgo", "challenge-form")


class _DdgHtmlParser(HTMLParser):
    """Extract (title, url, snippet) tuples from DuckDuckGo HTML or Lite results."""

    def __init__(self) -> None:
        super().__init__()
        self.results: list[tuple[str, str, str]] = []
        self._in_title = False
        self._in_snippet = False
        self._snippet_depth = 0
        self._cur_href = ""
        self._cur_title: list[str] = []
        self._cur_snippet: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = dict(attrs)
        cls_tokens = set((attr_map.get("class") or "").split())
        if tag == "a" and ({"result__a", "result-link"} & cls_tokens):
            self._flush()
            self._in_title = True
            self._in_snippet = False
            self._snippet_depth = 0
            self._cur_href = attr_map.get("href") or ""
            self._cur_title = []
            self._cur_snippet = []
        elif {"result__snippet", "result-snippet"} & cls_tokens:
            self._in_snippet = True
            self._snippet_depth = 1
        elif self._in_snippet:
            self._snippet_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._in_title:
            self._in_title = False
        elif self._in_snippet:
            self._snippet_depth -= 1
            if self._snippet_depth <= 0:
                self._in_snippet = False
                self._snippet_depth = 0
                self._flush()

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self._cur_title.append(data)
        elif self._in_snippet:
            self._cur_snippet.append(data)

    def _flush(self) -> None:
        title = " ".join("".join(self._cur_title).split())
        url = _unwrap_ddg_url(self._cur_href)
        snippet = " ".join("".join(self._cur_snippet).split())
        if url and title and not _is_ddg_ad_url(url):
            self.results.append((title, url, snippet))
        self._cur_href = ""
        self._cur_title = []
        self._cur_snippet = []

    def finalize(self) -> list[tuple[str, str, str]]:
        self._flush()
        return self.results


def _is_ddg_ad_url(url: str) -> bool:
    parsed = urlsplit(url)
    return "duckduckgo.com" in parsed.netloc and (
        parsed.path.startswith("/y.js") or "ad_provider=" in parsed.query
    )


def _unwrap_ddg_url(raw_href: str) -> str:
    href = raw_href.strip()
    if not href:
        return ""
    if href.startswith("//"):
        href = f"https:{href}"
    parsed = urlsplit(href)
    if "duckduckgo.com" in parsed.netloc and parsed.path.startswith("/l/"):
        uddg = parse_qs(parsed.query).get("uddg")
        if uddg and uddg[0]:
            return unquote(uddg[0])
    return href


def _parse_ddg_results(html: str, max_results: int) -> list[tuple[str, str, str]]:
    parser = _DdgHtmlParser()
    parser.feed(html)
    parser.close()
    return parser.finalize()[:max_results]


def _is_ddg_challenge(status_code: int, html: str) -> bool:
    if status_code == 202:
        return True
    lower = html[:8192].lower()
    return any(marker in lower for marker in _DDG_CHALLENGE_MARKERS)


def _fetch_ddg_page(endpoint: str, query: str, referer: str) -> tuple[int, str]:
    headers = {
        "User-Agent": _DDG_USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": referer,
        "Origin": referer.rstrip("/"),
    }
    with requests.post(
        endpoint,
        data={"q": query, "kl": "wt-wt"},
        headers=headers,
        timeout=30,
    ) as response:
        response.raise_for_status()
        status_code = int(getattr(response, "status_code", 200))
        return status_code, response.text


def _ddg_content(query: str, max_results: int = _DDG_MAX_RESULTS) -> str:
    status_html, html = _fetch_ddg_page(_DDG_HTML_URL, query, "https://html.duckduckgo.com/")
    items = (
        []
        if _is_ddg_challenge(status_html, html)
        else _parse_ddg_results(html, max_results)
    )
    challenged = _is_ddg_challenge(status_html, html)

    if not items:
        status_lite, lite_html = _fetch_ddg_page(
            _DDG_LITE_URL, query, "https://lite.duckduckgo.com/"
        )
        if _is_ddg_challenge(status_lite, lite_html):
            challenged = True
        else:
            items = _parse_ddg_results(lite_html, max_results)

    if not items:
        if challenged:
            raise ValueError(
                "DuckDuckGo bot-challenged/rate-limited the request; retry later or "
                "configure PERPLEXITY_API_KEY / EXA_API_KEY"
            )
        raise ValueError("DuckDuckGo response has no results")

    blocks: list[str] = []
    for title, url, snippet in items:
        parts = [f"### {title}\n{url}"]
        if snippet:
            parts.append(snippet)
        blocks.append("\n".join(parts))
    return "\n\n".join(blocks)


def _resolve_provider(  # noqa: PLR0911 - each provider/missing-key case needs its own return
    integrations: Any,
) -> tuple[str, str] | dict[str, Any]:
    """Pick the search provider and its key, or return a sanitized error dict."""
    provider = integrations.web_search_provider
    tavily_key = getattr(integrations, "tavily_api_key", None)
    perplexity_key = integrations.perplexity_api_key
    exa_key = integrations.exa_api_key

    if provider == "ddg":
        return ("ddg", "")
    if provider == "tavily":
        if not tavily_key:
            return _not_configured_error("TAVILY_API_KEY")
        return ("tavily", tavily_key)
    if provider == "perplexity":
        if not perplexity_key:
            return _not_configured_error("PERPLEXITY_API_KEY")
        return ("perplexity", perplexity_key)
    if provider == "exa":
        if not exa_key:
            return _not_configured_error("EXA_API_KEY")
        return ("exa", exa_key)

    if tavily_key:
        return ("tavily", tavily_key)
    if exa_key:
        return ("exa", exa_key)
    if perplexity_key:
        return ("perplexity", perplexity_key)
    return ("ddg", "")


def _provider_candidates(integrations: Any) -> list[tuple[str, str]]:
    """Ordered fallback chain for ``web_search_provider == 'auto'``."""
    candidates: list[tuple[str, str]] = []
    if tavily_key := getattr(integrations, "tavily_api_key", None):
        candidates.append(("tavily", tavily_key))
    if exa_key := integrations.exa_api_key:
        candidates.append(("exa", exa_key))
    if perplexity_key := integrations.perplexity_api_key:
        candidates.append(("perplexity", perplexity_key))
    candidates.append(("ddg", ""))
    return candidates


def _is_provider_unavailable_error(exc: BaseException) -> bool:
    """Whether ``exc`` indicates exhausted credits, auth failure, or rate limiting."""
    if (
        isinstance(exc, requests.exceptions.HTTPError)
        and exc.response is not None
        and exc.response.status_code in _EXHAUSTED_STATUS_CODES
    ):
        return True
    msg = str(exc).lower()
    return any(
        token in msg for token in ("credit", "quota", "limit", "exhausted", "unauthorized", "429")
    )


def _not_configured_error(missing: str) -> dict[str, Any]:
    logger.warning("web_search invoked without %s configured", missing)
    return {
        "success": False,
        "error": (
            "Web search is not configured for this scan "
            f"(operator needs to set {missing}). Proceed without it"
        ),
    }


def _guarded_call[T](  # noqa: PLR0911 - each error class needs its own sanitized return
    tool: str,
    rejected_hint: str,
    fetch: Callable[[], T],
) -> T | dict[str, Any]:
    """Run a provider call and translate any failure into a sanitized error dict."""
    try:
        return fetch()
    except requests.exceptions.Timeout:
        logger.warning("%s timed out", tool)
        return {"success": False, "error": f"{tool} timed out. Try again or narrow the request"}
    except requests.exceptions.HTTPError as exc:
        status = exc.response.status_code if exc.response is not None else None
        logger.exception("%s HTTP error status=%s", tool, status)
        if status is not None and 400 <= status < 500:
            return {"success": False, "error": rejected_hint}
        return {"success": False, "error": f"{tool} service is unavailable. Try again later"}
    except requests.exceptions.RequestException:
        logger.exception("%s network error", tool)
        return {"success": False, "error": f"{tool} network error. Try again later"}
    except (KeyError, IndexError, ValueError):
        logger.exception("%s response shape unexpected", tool)
        return {"success": False, "error": f"{tool} returned an unexpected response. Try again"}
    except Exception:
        logger.exception("%s failed", tool)
        return {"success": False, "error": f"{tool} failed unexpectedly"}


def _do_search(query: str) -> dict[str, Any]:  # noqa: PLR0911
    if not query or not query.strip():
        return {"success": False, "error": "Query cannot be empty"}

    integrations = load_settings().integrations
    resolved = _resolve_provider(integrations)
    if isinstance(resolved, dict):
        return resolved

    candidates = (
        _provider_candidates(integrations)
        if integrations.web_search_provider == "auto"
        else [resolved]
    )

    def fetch_for(provider: str, api_key: str) -> str:
        logger.info("web_search provider=%s query (len=%d): %s", provider, len(query), query[:120])
        if provider == "ddg":
            return _ddg_content(query)
        if provider == "tavily":
            return _tavily_content(api_key, query)
        if provider == "exa":
            return _exa_content(
                api_key,
                query,
                integrations.exa_search_type,
                integrations.exa_num_results,
            )
        return _perplexity_content(api_key, query)

    for idx, (provider, api_key) in enumerate(candidates):
        has_fallback = idx < len(candidates) - 1
        if has_fallback and provider != "ddg":
            try:
                content = fetch_for(provider, api_key)
            except Exception as exc:  # noqa: BLE001
                if _is_provider_unavailable_error(exc):
                    logger.warning(
                        "web_search provider=%s unavailable/out of credits; falling back",
                        provider,
                    )
                    continue

                def _reraise(err: Exception = exc) -> str:
                    raise err

                outcome = _guarded_call(
                    "Web search",
                    (
                        "Web search rejected the query. Refine it "
                        "(more specific, shorter, no unusual characters) and retry"
                    ),
                    _reraise,
                )
                assert isinstance(outcome, dict)
                return outcome
            else:
                return {"success": True, "query": query, "provider": provider, "content": content}

        def _invoke(p: str = provider, k: str = api_key) -> str:
            return fetch_for(p, k)

        outcome = _guarded_call(
            "Web search",
            (
                "Web search rejected the query. Refine it "
                "(more specific, shorter, no unusual characters) and retry"
            ),
            _invoke,
        )
        if isinstance(outcome, dict):
            return outcome
        return {
            "success": True,
            "query": query,
            "provider": provider,
            "content": outcome,
        }

    return {"success": False, "error": "Web search failed across all providers"}


def _resolve_extract_candidates(
    integrations: Any,
) -> list[tuple[str, str]] | dict[str, Any]:
    tavily_key = getattr(integrations, "tavily_api_key", None)
    exa_key = integrations.exa_api_key
    pinned = integrations.web_search_provider
    if pinned == "perplexity":
        logger.warning("web_get_contents invoked while the provider is pinned to Perplexity")
        return {
            "success": False,
            "error": (
                "Page fetching needs the Exa or Tavily provider "
                "(operator pinned STRIX_WEB_SEARCH_PROVIDER to perplexity). "
                "Use web_search instead"
            ),
        }
    if pinned == "tavily":
        return [("tavily", tavily_key)] if tavily_key else _not_configured_error("TAVILY_API_KEY")
    if pinned == "exa":
        return [("exa", exa_key)] if exa_key else _not_configured_error("EXA_API_KEY")
    candidates: list[tuple[str, str]] = []
    if tavily_key:
        candidates.append(("tavily", tavily_key))
    if exa_key:
        candidates.append(("exa", exa_key))
    return candidates or _not_configured_error("EXA_API_KEY")


def _do_get_contents(urls: list[str]) -> dict[str, Any]:
    cleaned = [url.strip() for url in urls if url and url.strip()]
    if not cleaned:
        return {"success": False, "error": "Provide at least one URL"}
    if len(cleaned) > _EXA_MAX_CONTENT_URLS:
        return {
            "success": False,
            "error": f"Too many URLs. Pass at most {_EXA_MAX_CONTENT_URLS} per call",
        }

    resolved = _resolve_extract_candidates(load_settings().integrations)
    if isinstance(resolved, dict):
        return resolved
    extract_candidates = resolved

    logger.info("web_get_contents urls=%d", len(cleaned))
    for idx, (provider, api_key) in enumerate(extract_candidates):
        has_fallback = idx < len(extract_candidates) - 1
        def _fetch_contents(
            p: str = provider,
            k: str = api_key,
        ) -> tuple[str, set[str]]:
            return _tavily_extract(k, cleaned) if p == "tavily" else _exa_page_text(k, cleaned)

        if has_fallback:
            try:
                content, fetched = _fetch_contents()
                break
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "web_get_contents provider=%s failed (%s); falling back",
                    provider,
                    exc,
                )
                continue
        outcome = _guarded_call(
            "Page fetch",
            "Page fetch was rejected. Check the URLs are complete, public, and correctly formed",
            _fetch_contents,
        )
        if isinstance(outcome, dict):
            return outcome
        content, fetched = outcome
    missing = [url for url in cleaned if _normalize_url(url) not in fetched]
    result: dict[str, Any] = {
        "success": True,
        "urls": [url for url in cleaned if url not in missing],
        "provider": provider,
        "content": content,
    }
    if missing:
        logger.warning(
            "web_get_contents returned %d of %d pages", len(cleaned) - len(missing), len(cleaned)
        )
        result["failed_urls"] = missing
        result["warning"] = (
            f"{provider.title()} returned no content for {len(missing)} of {len(cleaned)} "
            "requested URLs. Those pages are missing from the content below"
        )
    return result


@function_tool(timeout=330)
async def web_search(ctx: RunContextWrapper, query: str) -> str:
    """Real-time web search (Exa or Perplexity) — your primary research tool.

    Use it liberally for anything that's not in your training data:

    - Current CVEs, advisories, and 0-days for a specific
      service/version (``OpenSSH 9.6 RCE``, ``Jenkins 2.401.3 auth
      bypass``).
    - Latest WAF / EDR bypass techniques (``Cloudflare WAF SQLi
      bypass 2025``, ``CrowdStrike Falcon evasion``).
    - Tool documentation, flag references, payload galleries.
    - Target reconnaissance / OSINT (company tech stack, leaked
      credentials, exposed assets).
    - Cloud-provider misconfiguration patterns
      (Azure/AWS/GCP-specific attack paths).
    - Bug-bounty writeups and security research papers.
    - Compliance frameworks and CWE/CVSS guidance.
    - Picking the right Python lib / Kali tool for a job (``best 2025
      lib for JWT alg-confusion``).
    - When stuck — looking up the exact error message, ``Access
      denied`` quirks, kernel-specific local-privesc exploits.

    Be specific: include version numbers, error messages, target
    technology, and the exact problem you're stuck on. The more context
    in the query, the more actionable the answer. Vague queries get
    generic answers.

    A security-focused system prompt biases responses toward CVEs,
    exploits, Kali-compatible tooling, and concrete code/command
    examples.

    With the Exa provider you get a ranked list of results, each with a
    title, URL, and a short security-focused summary. Read the result
    you need, then call ``web_get_contents`` with its URL to pull the
    full page text when a summary is not enough. With Perplexity you get
    a single synthesized cited answer.

    **Good example queries** (each is a full sentence, names a
    version/product, and asks one concrete thing):

    - ``"Found OpenSSH 7.4 on port 22 — any known RCE or privesc for
      this exact version?"``
    - ``"Cloudflare WAF is blocking my sqlmap on a login form — what
      bypass techniques work in 2025?"``
    - ``"Target runs WordPress 5.8.3 + WooCommerce 6.1.1 — current
      RCE chains for this combo?"``
    - ``"Low-priv shell on Ubuntu 20.04 kernel 5.4.0-74-generic — what
      local privesc exploits hit this kernel?"``
    - ``"Compromised domain user on Windows Server 2019 AD — quietest
      paths to Domain Admin without tripping EDR?"``
    - ``"'Access denied' uploading a webshell to IIS 10.0 — alternate
      Windows IIS upload bypass techniques?"``
    - ``"Discovered Jenkins 2.401.3 on staging — current authn-bypass
      and RCE exploits for this version?"``
    - ``"Best 2025 Python lib for JWT algorithm-confusion + weak-secret
      cracking?"``

    Args:
        query: The search query — a full sentence with version numbers,
            target tech, and the specific question. Treat it like a
            ticket title for a senior security engineer.
    """
    result = await asyncio.to_thread(_do_search, query)
    return json.dumps(result, ensure_ascii=False, default=str)


@function_tool(timeout=330)
async def web_get_contents(ctx: RunContextWrapper, urls: list[str]) -> str:
    """Fetch the full, cleaned text of specific web pages (Exa only).

    Use this as the drill-down step after ``web_search``: when a result's
    summary is not enough, pass that result's URL here to read the whole
    page. Good for reading a full advisory, a CVE writeup,
    an exploit proof-of-concept, or vendor documentation end to end.

    Prefer ``web_search`` first to find the right pages, then fetch only
    the few URLs worth reading in full — each page can be large, so avoid
    fetching many pages you do not need.

    This tool needs the Exa provider (``EXA_API_KEY``). When the operator
    pins the provider to Perplexity, it returns an error and you should
    use ``web_search`` instead.

    Some pages block extraction. When a page returns no content, the
    result lists it under ``failed_urls`` and the ``content`` field holds
    only the pages that came back. Check ``failed_urls`` before you
    conclude that a page had nothing useful.

    Args:
        urls: The page URLs to fetch, at most 10 per call. Use complete,
            public URLs (for example the ones returned by ``web_search``).
    """
    result = await asyncio.to_thread(_do_get_contents, urls)
    return json.dumps(result, ensure_ascii=False, default=str)
