import base64
import hashlib
import json
import re
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

import yaml

from .text import clean_text


URI_RE = re.compile(r"(ssr://[A-Za-z0-9_=\-]+|ss://[^\s<>\"]+|vmess://[A-Za-z0-9_=\-]+|trojan://[^\s<>\"]+)")


def parse_subscription(text: str) -> list[dict[str, Any]]:
    text = clean_text(text)
    candidates = [text]
    decoded = _try_b64decode(text.strip())
    if decoded:
        candidates.append(decoded)

    nodes: list[dict[str, Any]] = []
    for body in candidates:
        nodes.extend(_parse_clash_yaml(body))
        for uri in URI_RE.findall(body):
            parsed = parse_uri(uri)
            if parsed:
                nodes.append(parsed)
    return _dedupe(nodes)


def parse_uri(uri: str) -> dict[str, Any] | None:
    uri = uri.strip()
    try:
        if uri.startswith("vmess://"):
            return _parse_vmess(uri)
        if uri.startswith("trojan://"):
            return _parse_trojan(uri)
        if uri.startswith("ss://"):
            return _parse_ss(uri)
        if uri.startswith("ssr://"):
            return _parse_ssr(uri)
    except Exception:
        return None
    return None


def _parse_vmess(uri: str) -> dict[str, Any] | None:
    payload = _try_b64decode(uri.removeprefix("vmess://"))
    if not payload:
        return None
    data = json.loads(payload)
    server = data.get("add")
    port = int(data.get("port", 0))
    if not server or not port:
        return None
    return _node("vmess", data.get("ps") or server, server, port, uri)


def _parse_trojan(uri: str) -> dict[str, Any] | None:
    parsed = urlparse(uri)
    server = parsed.hostname
    port = parsed.port
    if not server or not port:
        return None
    name = unquote(parsed.fragment) if parsed.fragment else server
    return _node("trojan", name, server, port, uri)


def _parse_ss(uri: str) -> dict[str, Any] | None:
    without_scheme = uri.removeprefix("ss://")
    name = unquote(without_scheme.split("#", 1)[1]) if "#" in without_scheme else None
    body = without_scheme.split("#", 1)[0]
    if "@" not in body:
        decoded = _try_b64decode(body)
        if decoded:
            body = decoded
    parsed = urlparse("ss://" + body)
    server = parsed.hostname
    port = parsed.port
    if not server or not port:
        return None
    return _node("ss", name or server, server, port, uri)


def _parse_ssr(uri: str) -> dict[str, Any] | None:
    payload = _try_b64decode(uri.removeprefix("ssr://"))
    if not payload:
        return None
    parts = payload.split("/?", 1)[0].split(":")
    if len(parts) < 6:
        return None
    server, port = parts[0], int(parts[1])
    params = parse_qs(payload.split("/?", 1)[1]) if "/?" in payload else {}
    remarks = params.get("remarks", [None])[0]
    name = _try_b64decode(remarks) if remarks else server
    return _node("ssr", name or server, server, port, uri)


def _parse_clash_yaml(text: str) -> list[dict[str, Any]]:
    if "proxies:" not in text:
        return []
    try:
        data = yaml.safe_load(text)
    except Exception:
        return []
    proxies = data.get("proxies", []) if isinstance(data, dict) else []
    nodes = []
    for item in proxies:
        if not isinstance(item, dict):
            continue
        protocol = item.get("type")
        server = item.get("server")
        port = item.get("port")
        if protocol in {"ss", "ssr", "vmess", "trojan"} and server and port:
            raw = yaml.safe_dump({"proxies": [item]}, allow_unicode=True, sort_keys=False)
            nodes.append(_node(protocol, item.get("name") or server, server, int(port), raw))
    return nodes


def _node(protocol: str, name: str, server: str, port: int, raw: str) -> dict[str, Any]:
    name = clean_text(name, server)
    server = clean_text(server)
    raw = clean_text(raw)
    key_src = f"{protocol}|{server}|{port}|{raw[:120]}"
    return {
        "node_key": hashlib.sha256(key_src.encode()).hexdigest(),
        "protocol": protocol,
        "name": name,
        "server": server,
        "port": port,
        "raw": raw,
        "country": guess_country(name),
    }


def _dedupe(nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen = set()
    out = []
    for node in nodes:
        if node["node_key"] in seen:
            continue
        seen.add(node["node_key"])
        out.append(node)
    return out


def _try_b64decode(value: str | None) -> str | None:
    if not value:
        return None
    value = re.sub(r"\s+", "", value.strip()).replace("-", "+").replace("_", "/")
    value += "=" * (-len(value) % 4)
    try:
        return base64.b64decode(value, validate=True).decode("utf-8")
    except Exception:
        return None


def guess_country(name: str | None) -> str | None:
    if not name:
        return None
    mapping = {
        "香港": "HK",
        "hk": "HK",
        "日本": "JP",
        "jp": "JP",
        "美国": "US",
        "us": "US",
        "新加坡": "SG",
        "sg": "SG",
        "台湾": "TW",
        "tw": "TW",
        "韩国": "KR",
        "kr": "KR",
    }
    low = name.lower()
    for token, country in mapping.items():
        if token in low:
            return country
    return None
