"""Probe the Rabbit preview without creating accounts, projects or charges."""
import argparse
import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ORIGINS = (
    "https://app.rabbitdesign.com.br",
    "https://rabbit-design-cloud-production.up.railway.app",
)


def read(origin, path):
    request = Request(origin + path, headers={"User-Agent": "RabbitReleaseSmoke/1.0"})
    try:
        with urlopen(request, timeout=12) as reply:
            if not reply.url.startswith(origin + "/"):
                raise ValueError("Redirecionamento para outro domínio")
            kind = reply.headers.get_content_type()
            raw = reply.read(32768)
            return reply.status, json.loads(raw) if kind == "application/json" else {}
    except HTTPError as failure:
        if not failure.url.startswith(origin + "/"):
            raise ValueError("Erro retornado em outro domínio") from None
        return failure.code, {}


def run(origin, require_worker=False):
    if origin not in ORIGINS:
        raise ValueError("Domínio de prévia não autorizado")
    status, data = read(origin, "/api/health")
    yield "api", status == 200 and data.get("status") == "ok"
    status, data = read(origin, "/api/config")
    yield "vendas_desligadas", status == 200 and data.get("sales_enabled") is False
    for path in ("/auth/callback", "/auth/reset"):
        status, _ = read(origin, path)
        yield path, status == 200
    for path in ("/api/me", "/api/projects", "/api/jobs", "/api/outputs"):
        status, _ = read(origin, path)
        yield path + " exige login", status == 401
    if require_worker:
        status, data = read(origin, "/api/health/editor")
        yield "editor_pronto", status == 200 and data.get("worker_online") is True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", choices=ORIGINS, default=ORIGINS[0])
    parser.add_argument("--require-worker", action="store_true")
    opts = parser.parse_args()
    try:
        checks = list(run(opts.origin, opts.require_worker))
    except (URLError, TimeoutError, ValueError) as exc:
        print("Verificação interrompida:", type(exc).__name__)
        return 2
    for name, ok in checks:
        print("OK" if ok else "FALHOU", name)
    return 0 if all(ok for _, ok in checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
