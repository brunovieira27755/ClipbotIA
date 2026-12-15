# Public agent discovery

The current canonical landing is https://app.rabbitdesign.com.br/. The apex
redirects the homepage on Hostinger; the FastAPI service cannot control requests
that never leave the apex. Keep the existing Hostinger rules and add this narrow
rule before them, under the existing RewriteEngine On, once the API deploy is live:

```apache
RewriteRule ^(robots\.txt|sitemap\.xml|llms\.txt|home\.md|agent-info\.json|sobre|contato|termos|\.well-known/mcp/server-card\.json)$ https://app.rabbitdesign.com.br/$1 [R=302,L,NE]
```

Do not redirect MCP POSTs through the apex: the server card advertises the
absolute, canonical endpoint https://app.rabbitdesign.com.br/mcp. This keeps
the private app, payment, account, DNS and mail records unchanged. Verify apex
and canonical redirects with an anonymous GET plus Accept: text/markdown.

- robots.txt declares search and retrieval allowed and AI training disallowed;
  signals express preferences, not technical access controls.
- Sitemap lists only four public, canonical HTML URLs. Help retains its existing
  noindex and private app routes are not included.
- Website, page, organization and application JSON-LD contain only public brand
  facts and the verified Find my SaaS brand listing.
- HTML is the default representation. Explicit Markdown can be requested via
  Accept or by opening /home.md. Vary: Accept keeps caches separate.
- Browser WebMCP supports the document and older navigator surfaces, with
  feature detection. No unsupported browser is required to expose the API.
- The Server Card is a discovery document shaped after SEP-1649, not registry
  enrollment. Its working stateless Streamable HTTP endpoint exposes one
  public, read-only tool. No sessions, OAuth, account lookups or writes.
- Update public prices and limits in both the landing and public information
  representation when offers change. The customer checkout remains authoritative.

Local verification:
`python -m unittest tests.test_public_discovery -v`
and `node --test tests/public_webmcp.test.cjs`.
